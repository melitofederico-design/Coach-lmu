"""SQLite database: sessions and laps (Phase 1). Later phases add tables via migrations."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from coach_lmu.core.session_summary import SessionSummary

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
]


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
        version = self.schema_version
        for i, script in enumerate(MIGRATIONS[version:], start=version + 1):
            with self.conn:
                self.conn.executescript(script)
                self.conn.execute(f"PRAGMA user_version = {i}")

    def add_session(self, recording_path: Path, summary: SessionSummary, truncated: bool = False) -> int:
        if not summary.sessions:
            raise ValueError("recording contains no session info")
        info = summary.sessions[0]
        with self.conn:
            cur = self.conn.execute(
                """INSERT INTO sessions (recording_path, source, track_name, track_length,
                   vehicle_name, vehicle_class, session_type, compound, game_version,
                   telemetry_hz, truncated) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (str(recording_path), info.source, info.track_name, info.track_length,
                 info.vehicle_name, info.vehicle_class, info.session, info.front_compound,
                 info.game_version, summary.telemetry_hz, int(truncated)),
            )
            session_id = cur.lastrowid
            self.conn.executemany(
                """INSERT INTO laps (session_id, game_session, lap_number, lap_time, sector1,
                   sector2, invalidated) VALUES (?,?,?,?,?,?,?)""",
                [(session_id, lap.session, lap.lap_number, lap.lap_time, lap.sector1,
                  lap.sector2, int(lap.invalidated)) for lap in summary.laps],
            )
        return session_id

    def sessions(self) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM sessions ORDER BY id").fetchall()

    def session(self, session_id: int) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()

    def laps(self, session_id: int) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM laps WHERE session_id = ? ORDER BY game_session, lap_number", (session_id,)
        ).fetchall()

    def close(self) -> None:
        self.conn.close()
