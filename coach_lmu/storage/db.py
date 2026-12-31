"""SQLite database: sessions, laps, valid-lap traces per reference key, corner maps."""

from __future__ import annotations

import io
import json
import sqlite3
from pathlib import Path

import numpy as np

from coach_lmu.core.corners import CornerDef
from coach_lmu.core.laps import LapTrace
from coach_lmu.core.rain import WaterLap
from coach_lmu.core.rivals import RIVAL_LABEL, fuel_band
from coach_lmu.core.session_summary import SessionSummary

TRACE_CHANNELS = ("d", "t", "speed", "throttle", "brake", "clutch", "steering", "gear", "rpm",
                  "x", "y", "z", "yaw_rate")

MIGRATIONS: list[str] = [
    # v1
    """
    CREATE TABLE sessions (
        id INTEGER PRIMARY KEY,
        recording_path TEXT NOT NULL UNIQUE,
        source TEXT NOT NULL,
        track_name TEXT NOT NULL,
        track_length REAL NOT NULL,
        vehicle_name TEXT NOT NULL,
        vehicle_class TEXT NOT NULL,
        session_type INTEGER NOT NULL,
        compound TEXT NOT NULL DEFAULT '',
        game_version INTEGER NOT NULL DEFAULT 0,
        telemetry_hz REAL NOT NULL DEFAULT 0,
        truncated INTEGER NOT NULL DEFAULT 0,
        recorded_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE TABLE laps (
        id INTEGER PRIMARY KEY,
        session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
        game_session INTEGER NOT NULL,
        lap_number INTEGER NOT NULL,
        lap_time REAL NOT NULL,
        sector1 REAL NOT NULL,
        sector2 REAL NOT NULL,
        invalidated INTEGER NOT NULL,
        UNIQUE (session_id, game_session, lap_number)
    );
    """,
    # v2 (Phase 3): resampled valid laps per reference key, corner maps per track
    """
    CREATE TABLE lap_traces (
        id INTEGER PRIMARY KEY,
        session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
        key_id TEXT NOT NULL,
        game_session INTEGER NOT NULL,
        lap_number INTEGER NOT NULL,
        lap_time REAL NOT NULL,
        data BLOB NOT NULL,
        UNIQUE (session_id, game_session, lap_number)
    );
    CREATE INDEX lap_traces_key ON lap_traces (key_id, session_id);
    CREATE TABLE corner_maps (
        track_id TEXT NOT NULL,
        number INTEGER NOT NULL,
        name TEXT NOT NULL,
        apex_d REAL NOT NULL,
        start_d REAL NOT NULL,
        end_d REAL NOT NULL,
        direction INTEGER NOT NULL,
        PRIMARY KEY (track_id, number)
    );
    """,
    # v3 (Phase 4): advice given per session, for positive reinforcement next time
    """
    CREATE TABLE advice_history (
        session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
        key_id TEXT NOT NULL,
        corner INTEGER NOT NULL,
        kind TEXT NOT NULL,
        metric TEXT NOT NULL,
        baseline REAL NOT NULL,
        direction INTEGER NOT NULL,
        text TEXT NOT NULL,
        PRIMARY KEY (session_id, key_id, corner)
    );
    """,
    # v4 (Phase 5): what the live coach needs to say and check
    """
    ALTER TABLE advice_history ADD COLUMN short TEXT NOT NULL DEFAULT '';
    ALTER TABLE advice_history ADD COLUMN target REAL;
    ALTER TABLE advice_history ADD COLUMN priority REAL NOT NULL DEFAULT 0;
    """,
    # v5: the fastest lap of another car of the same model, per session and reference key (ADR-0013)
    """
    CREATE TABLE rival_laps (
        session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
        key_id TEXT NOT NULL,
        lap_time REAL NOT NULL,
        data BLOB NOT NULL,
        PRIMARY KEY (session_id, key_id)
    );
    """,
    # v6: one lap per fuel band (tenths of the tank, -1 unknown), so a light car cannot hide a comparable one
    """
    ALTER TABLE rival_laps RENAME TO rival_laps_v5;
    CREATE TABLE rival_laps (
        session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
        key_id TEXT NOT NULL,
        fuel_band INTEGER NOT NULL,
        fuel REAL,
        lap_time REAL NOT NULL,
        data BLOB NOT NULL,
        PRIMARY KEY (session_id, key_id, fuel_band)
    );
    INSERT INTO rival_laps SELECT session_id, key_id, -1, NULL, lap_time, data FROM rival_laps_v5;
    DROP TABLE rival_laps_v5;
    """,
    # v7: fuel (share of the tank) at the start of the driver's own laps
    "ALTER TABLE lap_traces ADD COLUMN fuel REAL;",
    # v8: setup changes tried by the driver; after_session = the last session before the change
    """
    CREATE TABLE setup_changes (
        id INTEGER PRIMARY KEY,
        key_id TEXT NOT NULL,
        after_session INTEGER NOT NULL,
        behaviour TEXT NOT NULL,
        phase TEXT NOT NULL,
        change_id TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    """,
    # v9: the setup driven in a session, as it was then (replaces setup_changes, unused since 0.9.0)
    """
    CREATE TABLE session_setups (
        session_id INTEGER NOT NULL REFERENCES sessions(id),
        key_id TEXT NOT NULL,
        ref TEXT NOT NULL,
        data TEXT NOT NULL,
        taken_at REAL NOT NULL,
        PRIMARY KEY (session_id, key_id)
    );
    """,
    # v10: grip, temperatures and water of each lap (JSON); NULL for the laps saved before
    "ALTER TABLE lap_traces ADD COLUMN track TEXT;",
    # v11: the setup file itself, byte for byte; NULL when only its values were kept
    "ALTER TABLE session_setups ADD COLUMN raw BLOB;",
    # v12: the engineer's diary: what was tried, why, what should happen and what happened (ADR-0022)
    """
    CREATE TABLE trials (
        id INTEGER PRIMARY KEY,
        key_id TEXT NOT NULL,
        session_id INTEGER NOT NULL,
        corner INTEGER NOT NULL,
        name TEXT NOT NULL,
        kind TEXT NOT NULL,
        metric TEXT NOT NULL,
        direction INTEGER NOT NULL,
        step REAL NOT NULL,
        current REAL NOT NULL,
        chained INTEGER NOT NULL,
        phase TEXT NOT NULL,
        title TEXT NOT NULL,
        reason TEXT NOT NULL,
        action TEXT NOT NULL,
        prediction TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'open',
        result TEXT NOT NULL DEFAULT '',
        decision TEXT NOT NULL DEFAULT '',
        closed_session INTEGER,
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    """,
    # v13: 1 = warm-up lap, only its time counts; NULL for the laps saved before (see _WARM)
    "ALTER TABLE lap_traces ADD COLUMN warm INTEGER;",
    # v14: the RULES a session was last analysed with; NULL before 0.21.0
    "ALTER TABLE sessions ADD COLUMN rules INTEGER;",
    # v15: passages through the pit lane (JSON, core/pitstop.py); NULL: the recording was not read for them yet
    "ALTER TABLE sessions ADD COLUMN stops TEXT;",
    # v16: carcass temperature of the longest stint (JSON, core/heat.py); NULL: the recording was not read for it yet
    "ALTER TABLE sessions ADD COLUMN heat TEXT;",
    # v17: the optimal temperature the game gives each compound, learned from the recordings (core/fitted.py)
    """
    CREATE TABLE compounds (
        vehicle TEXT NOT NULL,
        name TEXT NOT NULL,
        optimal_c INTEGER NOT NULL,
        PRIMARY KEY (vehicle, name)
    );
    """,
]

RULES = 2                # raise it when other laps count as valid: the saved sessions are analysed again (refresh.py)


def trace_to_blob(trace: LapTrace) -> bytes:
    buf = io.BytesIO()
    arrays = {name: getattr(trace, name).astype(np.float64 if name in ("d", "t") else np.float32)
              for name in TRACE_CHANNELS}
    np.savez_compressed(buf, **arrays)
    return buf.getvalue()


def blob_to_trace(blob: bytes, lap_time: float, label: str, meta: dict) -> LapTrace:
    with np.load(io.BytesIO(blob)) as data:
        arrays = {name: data[name].astype(np.float64) for name in TRACE_CHANNELS}
    return LapTrace(**arrays, lap_time=lap_time, label=label, meta=meta)


# Laps saved before v13 are not touched: the first four after the lap out are recognised by their number. The laps table
# numbers a lap one higher than the traces do, so its first row is the lap out.
_WARM = """COALESCE(t.warm, t.lap_number < 4 + (SELECT MIN(l.lap_number) FROM laps l
           WHERE l.session_id = t.session_id AND l.game_session = t.game_session), 0)"""


def _statements(script: str) -> list[str]:
    """``executescript`` would commit after every one of them."""
    out, text = [], ""
    for line in script.splitlines(keepends=True):
        text += line
        if sqlite3.complete_statement(text):
            out.append(text)
            text = ""
    return out + ([text] if text.strip() else [])


class Database:
    def __init__(self, path: Path | str) -> None:
        self.path = path
        if isinstance(path, Path):
            path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.migrate()

    @property
    def schema_version(self) -> int:
        return self.conn.execute("PRAGMA user_version").fetchone()[0]

    def migrate(self) -> None:
        """Every step with its version number, or not at all: also if the PC goes off or two threads open it at once."""
        if self.schema_version >= len(MIGRATIONS):
            return
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            version = self.schema_version                    # read again: another one may have just done it
            for i, script in enumerate(MIGRATIONS[version:], start=version + 1):
                for statement in _statements(script):
                    self.conn.execute(statement)
                self.conn.execute(f"PRAGMA user_version = {i}")
            self.conn.execute("COMMIT")
        except BaseException:
            self.conn.rollback()
            raise

    def add_session(self, recording_path: Path, summary: SessionSummary, truncated: bool = False,
                    recorded_at: str | None = None) -> int:
        if not summary.sessions:
            raise ValueError("recording contains no session info")
        info = summary.sessions[0]
        with self.conn:
            cur = self.conn.execute(
                """INSERT INTO sessions (recording_path, source, track_name, track_length,
                   vehicle_name, vehicle_class, session_type, compound, game_version,
                   telemetry_hz, truncated, recorded_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,COALESCE(?, datetime('now')))""",
                (str(recording_path), info.source, info.track_name, info.track_length,
                 info.vehicle_name, info.vehicle_class, info.session, info.front_compound,
                 info.game_version, summary.telemetry_hz, int(truncated), recorded_at),
            )
            session_id = cur.lastrowid
            self._insert_laps(session_id, summary.laps)
        return session_id

    def sessions(self) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM sessions ORDER BY recorded_at, id").fetchall()

    def session(self, session_id: int) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()

    def laps(self, session_id: int) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM laps WHERE session_id = ? ORDER BY game_session, lap_number", (session_id,)
        ).fetchall()

    def session_by_path(self, recording_path: Path) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM sessions WHERE recording_path = ?",
                                 (str(recording_path),)).fetchone()

    # -- lap traces (reference / ideal across sessions) ----------------------
    def save_traces(self, session_id: int, key_id: str, traces: list[LapTrace], warm: list[LapTrace] = ()) -> None:
        new = {(tr.meta["game_session"], tr.meta["lap_number"]): tr.lap_time for tr in (*traces, *warm)}
        with self.conn:
            for r in self.conn.execute("SELECT id, game_session, lap_number, lap_time FROM lap_traces WHERE session_id = ? AND key_id = ?",
                                       (session_id, key_id)).fetchall():
                if (r["game_session"], r["lap_number"]) not in new and r["lap_time"] in new.values():
                    self.conn.execute("DELETE FROM lap_traces WHERE id = ?", (r["id"],))     # the same lap, numbered anew
            self.conn.executemany(
                """INSERT OR REPLACE INTO lap_traces (session_id, key_id, game_session, lap_number,
                   lap_time, data, fuel, track, warm) VALUES (?,?,?,?,?,?,?,?,?)""",
                [(session_id, key_id, tr.meta["game_session"], tr.meta["lap_number"], tr.lap_time,
                  trace_to_blob(tr), tr.meta.get("fuel"), json.dumps(tr.meta.get("track")), w)
                 for w, group in ((0, traces), (1, warm)) for tr in group],
            )

    def keep_only(self, session_id: int, laps: set[tuple[str, int, int]]) -> None:
        """Drop the traces of this session that its latest analysis (key, game session, lap) no longer has."""
        with self.conn:
            for r in self.conn.execute("SELECT id, key_id, game_session, lap_number FROM lap_traces WHERE session_id = ?",
                                       (session_id,)).fetchall() if laps else ():      # no laps at all: something is wrong
                if (r["key_id"], r["game_session"], r["lap_number"]) not in laps:
                    self.conn.execute("DELETE FROM lap_traces WHERE id = ?", (r["id"],))
            self.conn.execute("UPDATE sessions SET rules = ? WHERE id = ?", (RULES, session_id))

    def save_stops(self, session_id: int, stops: list[dict]) -> None:
        with self.conn:
            self.conn.execute("UPDATE sessions SET stops = ? WHERE id = ?", (json.dumps(stops), session_id))

    def outdated_sessions(self) -> list[sqlite3.Row]:
        """The first session analysed with older rules and all those after it, which were compared with it."""
        rows = self.conn.execute("SELECT * FROM sessions ORDER BY recorded_at, id").fetchall()
        first = next((i for i, r in enumerate(rows) if (r["rules"] or 0) < RULES and Path(r["recording_path"]).exists()),
                     len(rows))
        return rows[first:]

    def valid_laps(self, session_id: int) -> set[float]:
        """The times of the laps that count, warm-up ones left out."""
        return {round(r[0], 3) for r in self.conn.execute(
            f"SELECT t.lap_time FROM lap_traces t WHERE t.session_id = ? AND {_WARM} = 0", (session_id,))}

    def replace_laps(self, session_id: int, laps: list) -> None:
        """What «Sessioni» lists."""
        if not laps:
            return
        with self.conn:
            self.conn.execute("DELETE FROM laps WHERE session_id = ?", (session_id,))
            self._insert_laps(session_id, laps)

    def _insert_laps(self, session_id: int, laps: list) -> None:
        self.conn.executemany(
            """INSERT INTO laps (session_id, game_session, lap_number, lap_time, sector1,
               sector2, invalidated) VALUES (?,?,?,?,?,?,?)""",
            [(session_id, lap.session, lap.lap_number, lap.lap_time, lap.sector1,
              lap.sector2, int(lap.invalidated)) for lap in laps],
        )

    def _before(self, session_id: int, column: str = "s.id") -> tuple[str, tuple]:
        """SQL for the sessions ``s`` driven before this one: by date, an old recording can be added at any time."""
        row = self.session(session_id)
        if row is None:                                      # not saved yet, so the latest one
            return f"{column} < ?", (session_id,)
        return "(s.recorded_at, s.id) < (?, ?)", (row["recorded_at"], session_id)

    def prior_traces(self, key_id: str, before_session_id: int) -> list[LapTrace]:
        """Valid laps of this key recorded in earlier sessions, without the warm-up ones (deterministic order)."""
        before, args = self._before(before_session_id, "t.session_id")
        rows = self.conn.execute(
            f"""SELECT t.*, 0 AS is_warm FROM lap_traces t LEFT JOIN sessions s ON s.id = t.session_id
               WHERE t.key_id = ? AND {before} AND NOT {_WARM}
               ORDER BY s.recorded_at, t.session_id, t.game_session, t.lap_number""", (key_id, *args)).fetchall()
        return [self._own_trace(r) for r in rows]

    @staticmethod
    def _own_trace(r: sqlite3.Row) -> LapTrace:
        return blob_to_trace(r["data"], r["lap_time"], f"#{r['session_id']} S{r['game_session']} giro {r['lap_number']}",
                             {"session_id": r["session_id"], "game_session": r["game_session"],
                              "lap_number": r["lap_number"], "fuel": r["fuel"],
                              "track": json.loads(r["track"]) if r["track"] else None, "warm": bool(r["is_warm"])})

    def sessions_without_traces(self) -> list[sqlite3.Row]:
        """Sessions with timed laps, none of them usable for trends and references."""
        return self.conn.execute(
            """SELECT * FROM sessions s WHERE EXISTS (SELECT 1 FROM laps l WHERE l.session_id = s.id AND l.lap_time > 0)
               AND NOT EXISTS (SELECT 1 FROM lap_traces t WHERE t.session_id = s.id)""").fetchall()

    def laps_with_water(self, vehicle: str, track: str, length_m: int, since: str = "") -> list[WaterLap]:
        """Valid laps with any tyres in any weather, without reading the traces."""
        out = []
        for r in self.conn.execute(
                f"""SELECT t.key_id, t.lap_time, t.track FROM lap_traces t JOIN sessions s ON s.id = t.session_id
                    WHERE t.track IS NOT NULL AND s.recorded_at >= ? AND NOT {_WARM} ORDER BY t.id""", (since,)):
            v, tr, length, _, compound = r["key_id"].split("|")
            water = json.loads(r["track"]).get("wet")
            if (v, tr, int(length)) == (vehicle, track, length_m) and water is not None:
                out.append(WaterLap(water, r["lap_time"], compound))
        return out

    def progress_keys(self) -> list[str]:
        """Keys with saved valid laps, the one driven last first."""
        return [r[0] for r in self.conn.execute(
            """SELECT t.key_id, MAX(s.recorded_at) AS last, MAX(s.id) AS id FROM lap_traces t JOIN sessions s
               ON s.id = t.session_id GROUP BY t.key_id ORDER BY last DESC, id DESC, t.key_id""")]

    def traces_by_session(self, key_id: str, warm: bool = False) -> list[tuple[int, str, list[LapTrace]]]:
        """(session id, UTC date, its valid laps) for this key, oldest first; ``warm``: the warm-up laps too."""
        out: dict[int, tuple[int, str, list[LapTrace]]] = {}
        for r in self.conn.execute(
                f"""SELECT t.*, s.recorded_at, {_WARM} AS is_warm FROM lap_traces t JOIN sessions s ON s.id = t.session_id
                   WHERE t.key_id = ? ORDER BY s.recorded_at, t.session_id, t.game_session, t.lap_number""", (key_id,)):
            if r["is_warm"] and not warm:
                continue
            out.setdefault(r["session_id"], (r["session_id"], r["recorded_at"], []))[2].append(self._own_trace(r))
        return list(out.values())

    # -- laps of other cars ----------------------------------------------------
    def save_rival(self, session_id: int, key_id: str, trace: LapTrace) -> None:
        with self.conn:
            fuel = trace.meta.get("fuel")
            self.conn.execute("INSERT OR REPLACE INTO rival_laps (session_id, key_id, fuel_band, fuel, lap_time, data) "
                              "VALUES (?,?,?,?,?,?)", (session_id, key_id, fuel_band(fuel), fuel, trace.lap_time,
                                                       trace_to_blob(trace)))

    def prior_rivals(self, key_id: str, before_session_id: int) -> list[LapTrace]:
        """The fastest lap of another car seen in earlier sessions for this key, per fuel band."""
        before, args = self._before(before_session_id, "r.session_id")
        rows = self.conn.execute(f"SELECT r.* FROM rival_laps r LEFT JOIN sessions s ON s.id = r.session_id WHERE r.key_id = ? AND {before} "
                                 "ORDER BY r.lap_time, r.session_id", (key_id, *args))
        best: dict[int, LapTrace] = {}
        for row in rows:
            if row["fuel_band"] not in best:
                best[row["fuel_band"]] = blob_to_trace(row["data"], row["lap_time"], RIVAL_LABEL, {"fuel": row["fuel"]})
        return list(best.values())

    def trace_keys(self, before_session_id: int) -> list[str]:
        return [r[0] for r in self.conn.execute(
            "SELECT DISTINCT key_id FROM lap_traces WHERE session_id < ? ORDER BY key_id", (before_session_id,))]

    # -- setups used --------------------------------------------------------------
    def save_setup(self, session_id: int, key_id: str, ref: str, data: str, taken_at: float,
                   raw: bytes = b"") -> None:
        with self.conn:
            self.conn.execute("INSERT OR REPLACE INTO session_setups (session_id, key_id, ref, data, taken_at, raw) "
                              "VALUES (?,?,?,?,?,?)", (session_id, key_id, ref, data, taken_at, raw or None))

    def keep_setup_file(self, session_id: int, key_id: str, raw: bytes) -> None:
        with self.conn:
            self.conn.execute("UPDATE session_setups SET raw = ? WHERE session_id = ? AND key_id = ? AND raw IS NULL",
                              (raw, session_id, key_id))

    def compounds(self) -> dict[tuple[str, str], int]:
        return {(r["vehicle"], r["name"]): r["optimal_c"] for r in self.conn.execute("SELECT * FROM compounds")}

    def save_compounds(self, known: dict[tuple[str, str], int]) -> None:
        with self.conn:
            self.conn.executemany("INSERT OR REPLACE INTO compounds (vehicle, name, optimal_c) VALUES (?,?,?)",
                                  [(*k, v) for k, v in known.items()])

    def rename_compound(self, session_id: int, keys: set[str], name: str) -> None:
        """After an analysis that found other tyres: the setup, the diary and the advice of this session follow its laps."""
        base = lambda key: key.rpartition("|")[0]
        with self.conn:
            self.conn.execute("UPDATE sessions SET compound = ? WHERE id = ?", (name, session_id))
            for table in ("session_setups", "trials", "advice_history"):
                for (old,) in self.conn.execute(f"SELECT DISTINCT key_id FROM {table} WHERE session_id = ?", (session_id,)).fetchall():
                    new = [k for k in keys if base(k) == base(old)]
                    if old in keys or len(new) != 1:
                        continue
                    if table != "trials" and self.conn.execute(
                            f"SELECT 1 FROM {table} WHERE session_id = ? AND key_id = ?", (session_id, new[0])).fetchone():
                        self.conn.execute(f"DELETE FROM {table} WHERE session_id = ? AND key_id = ?", (session_id, old))
                    else:
                        self.conn.execute(f"UPDATE {table} SET key_id = ? WHERE session_id = ? AND key_id = ?", (new[0], session_id, old))

    def save_heat(self, session_id: int, stint) -> None:
        with self.conn:
            self.conn.execute("UPDATE sessions SET heat = ? WHERE id = ?",
                              (json.dumps([[round(t, 2) for t in lap] for lap in stint]), session_id))

    def heat(self, session_id: int) -> tuple[tuple[float, ...], ...] | None:
        """None: not read yet. (): read, nothing usable in it."""
        r = self.conn.execute("SELECT heat FROM sessions WHERE id = ?", (session_id,)).fetchone()
        return None if r is None or r["heat"] is None else tuple(tuple(lap) for lap in json.loads(r["heat"]))

    def setups_used(self, key_id: str) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT u.* FROM session_setups u LEFT JOIN sessions s ON s.id = u.session_id WHERE u.key_id = ? ORDER BY s.recorded_at, u.session_id", (key_id,)).fetchall()

    # -- the engineer's diary -------------------------------------------------------
    def add_trial(self, key_id: str, session_id: int, **values) -> None:
        cols = {"key_id": key_id, "session_id": session_id, **values}
        with self.conn:
            self.conn.execute(f"INSERT INTO trials ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", tuple(cols.values()))

    def trial(self, trial_id: int) -> dict:
        return dict(self.conn.execute("SELECT * FROM trials WHERE id = ?", (trial_id,)).fetchone())

    def trials(self, key_id: str) -> list[dict]:
        """Newest first. ``session_at``: when the session it started from was driven."""
        return [dict(r) for r in self.conn.execute(
            "SELECT t.*, COALESCE(s.recorded_at, '') AS session_at FROM trials t LEFT JOIN sessions s ON s.id = t.session_id "
            "WHERE t.key_id = ? ORDER BY t.id DESC", (key_id,))]

    def open_trial(self, key_id: str) -> dict | None:
        return next((r for r in self.trials(key_id) if r["status"] == "open"), None)

    def close_trial(self, trial_id: int, session_id: int, status: str, result: str, decision: str) -> None:
        with self.conn:
            self.conn.execute("UPDATE trials SET status = ?, result = ?, decision = ?, closed_session = ? WHERE id = ? AND status = 'open'",
                              (status, result, decision, session_id, trial_id))

    # -- corner maps (stable numbering, user names) ---------------------------
    def corner_map(self, track_id: str) -> list[CornerDef]:
        rows = self.conn.execute("SELECT * FROM corner_maps WHERE track_id = ? ORDER BY apex_d",
                                 (track_id,)).fetchall()
        return [CornerDef(r["number"], r["name"], r["apex_d"], r["start_d"], r["end_d"], r["direction"])
                for r in rows]

    def save_corner_map(self, track_id: str, corners: list[CornerDef]) -> None:
        """Add corners not yet in the map; existing entries (and names) are kept."""
        with self.conn:
            self.conn.executemany(
                """INSERT OR IGNORE INTO corner_maps (track_id, number, name, apex_d, start_d, end_d,
                   direction) VALUES (?,?,?,?,?,?,?)""",
                [(track_id, c.number, c.name, c.apex_d, c.start_d, c.end_d, c.direction) for c in corners],
            )

    def rename_corner(self, track_id: str, number: int, name: str) -> bool:
        with self.conn:
            cur = self.conn.execute("UPDATE corner_maps SET name = ? WHERE track_id = ? AND number = ?",
                                    (name, track_id, number))
        return cur.rowcount > 0

    def corner_tracks(self) -> list[str]:
        return [r[0] for r in self.conn.execute("SELECT DISTINCT track_id FROM corner_maps ORDER BY track_id")]

    # -- advice history (positive reinforcement) -------------------------------
    def save_advice(self, session_id: int, key_id: str, advice: list[dict]) -> None:
        """Replace the advice stored for this session and key."""
        with self.conn:
            self.conn.execute("DELETE FROM advice_history WHERE session_id = ? AND key_id = ?", (session_id, key_id))
            self.conn.executemany(
                """INSERT INTO advice_history (session_id, key_id, corner, kind, metric, baseline, direction, text,
                   short, target, priority) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                [(session_id, key_id, a["corner"], a["kind"], a["metric"], a["baseline"], a["direction"],
                  a.get("text", ""), a.get("short", ""), a.get("target"), a.get("priority", 0.0)) for a in advice],
            )

    def previous_advice(self, key_id: str, before_session_id: int) -> list[dict]:
        """Advice of the latest earlier session that has any for this key."""
        before, args = self._before(before_session_id)
        row = self.conn.execute(
            f"SELECT s.id FROM advice_history a JOIN sessions s ON s.id = a.session_id WHERE a.key_id = ? AND {before} "
            "ORDER BY s.recorded_at DESC, s.id DESC LIMIT 1", (key_id, *args)).fetchone()
        if row is None:
            return []
        rows = self.conn.execute(
            "SELECT * FROM advice_history WHERE key_id = ? AND session_id = ? ORDER BY corner",
            (key_id, row[0])).fetchall()
        return [{k: r[k] for k in ("corner", "kind", "metric", "baseline", "direction", "text", "short", "target",
                                   "priority")} for r in rows]

    def close(self) -> None:
        self.conn.close()
