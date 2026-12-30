"""What the engineer page shows: the debrief of the last session, the trial under way and the diary (ADR-0022)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

from coach_lmu.coaching import engineer_it as T
from coach_lmu.coaching import setup_advice as A
from coach_lmu.core import balance as B
from coach_lmu.core import lico, track
from coach_lmu.core.analysis import _common, track_id
from coach_lmu.core.carsetup import NAMES, CarSetup, differences
from coach_lmu.core.corners import detect_corners, match_corners
from coach_lmu.core.engineer import Debrief, Outcome, Topic, debrief, judge
from coach_lmu.core.reference import RefKey
from coach_lmu.core.rivals import choose_rival, is_lighter
from coach_lmu.core.setup import verdict
from coach_lmu.setup_history import effect

SETUP = "setup"


@dataclass
class EngineerView:
    keys: list[str]
    key_id: str = ""
    session_id: int = 0
    when: str = ""
    rival: bool = False                                  # the reference is another driver's lap
    report: Debrief | None = None
    trial: dict | None = None                            # under way
    outcome: Outcome | None = None                       # of the trial under way
    just_closed: dict | None = None                      # closed by the last session
    diary: list[dict] = field(default_factory=list)      # newest first
    setup_ref: str = ""
    finding: B.Finding | None = None                     # the car got worse in most corners
    change: A.Change | None = None                       # what to try for it
    measured: bool = False


def _reference(sessions, rivals, cfg):
    """The driver's best lap with comparable fuel, or a faster car of the same model when that is what is followed."""
    laps = [t for _, _, ls in sessions for t in ls]
    fuels = sorted(t.meta["fuel"] for t in sessions[-1][2] if t.meta.get("fuel") is not None)
    own, most = fuels[len(fuels) // 2] if fuels else None, cfg["rivals"]["max_lighter_fuel"]
    alike = track.alike(laps, track.typical(sessions[-1][2]), cfg["setup"]) or laps      # a drier track is not a target
    best = min([t for t in alike if not is_lighter(t, own, most)] or alike, key=lambda t: t.lap_time)
    other = choose_rival(rivals, best.lap_time, own, most).trace if rivals else None
    return (other, True) if other is not None else (best, False)


def after_trial(when: str, sid: int, row: dict) -> bool:
    """Was this session driven after the one the trial started from? An old recording can be added at any time."""
    at = row.get("session_at")
    return (when, sid) > (at, row["session_id"]) if at else sid > row["session_id"]


def _outing(sessions, sid: int, setups: dict[int, CarSetup], trials: list[dict], cfg) -> list:
    """The laps of session ``sid`` and of the ones just before it: stopping the coach does not end the outing.

    A trial started in between, or another setup, does.
    """
    i = next((i for i, s in enumerate(sessions) if s[0] == sid), None)
    if i is None:
        return []
    start = max(((r.get("session_at") or "", r["session_id"]) for r in trials if after_trial(sessions[i][1], sid, r)), default=("", 0))
    laps, mine = list(sessions[i][2]), setups.get(sid)
    for (s, when, ls), (_, after, _) in zip(reversed(sessions[:i]), reversed(sessions[1:i + 1])):
        gap = datetime.fromisoformat(after) - datetime.fromisoformat(when)
        other = setups.get(s)
        if (when, s) <= start or gap.total_seconds() > cfg["engineer"]["join_hours"] * 3600 or \
                (mine and other and differences(other, mine)):
            break
        laps, mine = ls + laps, mine or other
    return laps


def earlier_today(db, key_id: str, cfg) -> list:
    """The laps the engineer will add to the ones being driven now."""
    sessions = db.traces_by_session(key_id)
    if not sessions:
        return []
    sid, when, _ = sessions[-1]
    trials = db.trials(key_id)
    gap = datetime.now(timezone.utc).replace(tzinfo=None) - datetime.fromisoformat(when)
    if gap.total_seconds() > cfg["engineer"]["join_hours"] * 3600 or any(not after_trial(when, sid, r) for r in trials):
        return []
    setups = {r["session_id"]: CarSetup.from_json(r["data"]) for r in db.setups_used(key_id)}
    return _outing(sessions, sid, setups, trials, cfg)


def _judge_setup(row: dict, sessions, setups: dict[int, CarSetup], corners, cfg, before, trials=()) -> Outcome:
    """The setup file must show that change, and only that."""
    later = [(sid, ls) for sid, when, ls in sessions if after_trial(when, sid, row)]
    base = setups.get(row["session_id"])
    if not later:
        return Outcome("waiting")
    sid = later[-1][0]
    after = _outing(sessions, sid, setups, trials, cfg)
    if base is None or sid not in setups:
        return Outcome("no_setup", laps=len(after))
    diffs = differences(base, setups[sid])
    if not any(d.field == row["metric"] for d in diffs):
        return Outcome("not_done", laps=len(after))
    if len(diffs) > 1:
        return Outcome("mixed", laps=len(after))
    if len(after) < cfg["engineer"]["min_laps"]:
        return Outcome("waiting", laps=len(after))
    v = verdict(before, after, cfg["setup"])
    moved = next(((a, b) for p, a, b in effect(before, after, corners, cfg["balance"]) if p == row["phase"]), (None, None))
    kind = {"better": "confirmed", "worse": "refuted", "no_base": "unclear"}.get(v.kind, v.kind)
    small = cfg["balance"]["small_effect"]
    if kind == "unclear" and moved[0] is not None and moved[0] - moved[1] >= small:
        kind = "confirmed"                               # the car does what was asked and is not slower
    return Outcome(kind, *moved, v.change_s, v.noise_s, v.laps, v.before, v.after, v.unsure)


def load(db, cfg: dict, key_id: str = "", follow_fastest: bool = False) -> EngineerView:
    """Reads the database and the setup files, closes a trial that has its answer. Not for the GUI thread."""
    from coach_lmu.ui.setup_page import load_view
    keys = db.progress_keys()
    if not keys:
        return EngineerView([])
    key_id = key_id if key_id in keys else keys[0]
    sessions = db.traces_by_session(key_id)
    if not sessions:                                     # only warm-up laps
        return EngineerView(keys, key_id)
    sid, when, _ = sessions[-1]
    rivals = db.prior_rivals(key_id, 1 << 62) if follow_fastest else []
    ref, rival = _reference(sessions, rivals, cfg)
    flat = _common([ref] + [t for _, _, ls in sessions for t in ls])
    ref, rest = flat[0], iter(flat[1:])
    sessions = [(s, w, [next(rest) for _ in ls]) for s, w, ls in sessions]
    if not rival:                                        # keep the reference one of the laps, to leave it out
        ref = next(t for _, _, ls in sessions for t in ls if t.label == ref.label)
    corners = match_corners(detect_corners(ref, cfg["corners"]), db.corner_map(track_id(RefKey.from_id(key_id))) or [],
                            cfg["corners"]["renumber_match_tolerance_m"], ref)
    saving = {id(t) for t in lico.split([t for _, _, ls in sessions for t in ls], corners, cfg["lico"])[1]}

    def pushing(laps: list) -> list:                         # lifting early to save fuel is not a mistake
        return [t for t in laps if id(t) not in saving] or laps
    view = EngineerView(keys, key_id, sid, when, rival)
    setup = load_view(db, cfg, key_id, with_tyres=False)
    setups = {r["session_id"]: CarSetup.from_json(r["data"]) for r in db.setups_used(key_id)}
    view.setup_ref = setup.used_ref

    row = db.open_trial(key_id)
    if row is not None:
        after = pushing([t for s, w, ls in sessions if after_trial(w, s, row) for t in ls])
        before = pushing(_outing(sessions, row["session_id"], setups, db.trials(key_id), cfg))
        if row["kind"] == SETUP:
            res = _judge_setup(row, sessions, setups, corners, cfg, before, db.trials(key_id))
        else:
            res = judge(row["kind"], row["metric"], row["direction"], row["step"], row["corner"], bool(row["chained"]), before, after, corners, cfg)
        if res.closed:
            db.close_trial(row["id"], sid, res.kind, T.outcome_text(row, res, cfg["setup"]), T.decision_text(row, res))
            view.just_closed = db.trial(row["id"])
        else:
            view.trial, view.outcome = row, res
    view.diary = db.trials(key_id)
    refuted = {(r["corner"], r["kind"]) for r in view.diary if r["status"] == "refuted" and r["kind"] != SETUP}
    view.report = debrief(pushing(_outing(sessions, sid, setups, view.diary, cfg)), ref, corners, cfg, refuted)

    view.measured = setup.measured
    view.finding = next((f for f in setup.seen if f.general and f.worse), None)
    if view.finding is not None and setup.used is not None and view.report.enough:
        tried = {(r["metric"], r["direction"]) for r in view.diary if r["kind"] == SETUP and r["status"] in ("refuted", "unclear")}
        view.change = A.suggest(setup.used, view.finding.behaviour, view.finding.phase, tried, None, setup.seen, A.CONFIRMED)
    return view


def start(db, view: EngineerView, what: Topic | A.Change) -> None:
    """Write down what is tried, why and what should happen, before driving."""
    if db.open_trial(view.key_id) is not None:
        return
    if isinstance(what, Topic):
        title, lines = T.topic_text(what, view.rival)
        db.add_trial(view.key_id, view.session_id, corner=what.corner, name=what.name, kind=what.kind, metric=what.metric,
                     direction=what.direction, step=what.step, current=what.current, chained=bool(what.next_name), phase="",
                     title=title, reason=lines[0], action=lines[2], prediction=lines[4])
    else:
        lines = T.change_text(view.finding, what)
        db.add_trial(view.key_id, view.session_id, corner=0, name=NAMES[what.field], kind=SETUP, metric=what.field,
                     direction=what.step, step=1.0, current=0.0, chained=False, phase=view.finding.phase, title=what.text,
                     reason=lines[0], action=lines[2], prediction=lines[4])
