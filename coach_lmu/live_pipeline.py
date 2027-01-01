"""Live pipeline without Qt (brief §6): acquisition -> tracker -> coach -> UI callback.

Threads:
- ``AcquisitionThread``: reads the source, fans out to a bounded live queue
  (lossy, the HUD wants the latest sample) and an unbounded recorder queue;
- ``RecorderThread``: raw .clmu recording of the whole session;
- ``LiveWorker`` (this module): LiveTracker + LiveCoach per sample, O(1),
  then ``on_update`` (the UI posts it to the Qt thread);
- ``AnalysisWorker`` (this module): at session start and after every lap
  it re-runs the full analysis on a snapshot and hands a new reference to
  the live worker, which swaps it between two samples. Never blocks the
  live loop.

Nothing here talks to the network; the database is opened only by the
analysis worker (its own connection) and at the end of the session.
"""

from __future__ import annotations

import queue
import threading
import time
from collections import deque
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable

from coach_lmu.coaching.live_coach import LiveAdvice, LiveCoach, Say, focus_history, live_advice
from coach_lmu.coaching.pitwall_it import WallCoach
from coach_lmu.coaching.race_coach import RaceCoach
from coach_lmu.coaching.radio import Radio, TrialStatus
from coach_lmu.core.live import Beep, CornerResult, HudState, LapDone, LiveReference, LiveTracker
from coach_lmu.core.pitwall import Call, PitWall
from coach_lmu.core.tyres_now import TyreNow, tyres_now
from coach_lmu.core.race import RaceInfo, RaceTracker
from coach_lmu.core.rivals import RivalLaps
from coach_lmu.core.rain import RainWatch, Tyres, WaterLap, compare
from coach_lmu.core.strategy import Race
from coach_lmu.sources.base import (CarState, Compound, Event, RaceFrame, RivalFrame, RivalLap, ScoringSample, SessionInfo, SourceState, SourceStatus,
                                    TelemetrySample, TelemetrySource)

_TERMINAL = (SourceState.ENDED, SourceState.ERROR)


@dataclass
class LiveUpdate:
    """Everything the UI needs after one sample. ``state`` is None for status-only updates."""
    state: HudState | None
    beeps: list[Beep] = field(default_factory=list)
    says: list[Say] = field(default_factory=list)
    results: list[CornerResult] = field(default_factory=list)
    status: SourceStatus | None = None
    reference: str | None = None        # human text when the reference changes
    live_ref: LiveReference | None = None   # the new reference itself (HUD map), with ``reference``
    processed_ns: int = 0               # time.perf_counter_ns() when the update was ready
    race: RaceInfo | None = None
    wall: Call | None = None            # what the pit wall says now; it comes with every ``race``
    tyres: tuple[TyreNow, ...] | None = None    # only when something in it changes
    progress: str | None = None         # what the engineer still needs, when it changes
    alert: str = ""                     # something stopped working: shown until the end of the run
    advice: tuple[LiveAdvice, ...] | None = None        # what the driver is working on now, with ``live_ref``
    born_ns: int = 0                    # when the sample behind it was read; 0: not known


@dataclass
class ReferenceBundle:
    ref: LiveReference | None
    advice: list[LiveAdvice]
    text: str
    keep: bool = False                  # only a message: the current reference stays
    trial: TrialStatus | None = None    # the engineer's trial under way for this car, track and conditions
    tyres: Tyres | None = None          # slicks and wets compared on the water, on every lap known
    progress: str = ""                  # "Riscaldamento: giro 2 di 4", "Giri validi: 3 di 5"


RECORDING_FAILED = "Registrazione ferma: i giri da qui in poi non vengono salvati. Controlla lo spazio sul disco."
LIVE_FAILED = "Un dato del gioco mi ha dato errore: continuo, ma HUD e beep possono sbagliare (dettagli in crash.log)."
ANALYSIS_FAILED = ("Analisi del giro non riuscita: il riferimento resta quello di prima "
                   "(dettagli in crash.log).")


AnalyzeFn = Callable[[list[Event]], ReferenceBundle | None]


class AnalysisWorker(threading.Thread):
    """Runs ``analyze_fn`` on the events since the last time; what piles up meanwhile goes in one run."""

    def __init__(self, analyze_fn: AnalyzeFn, deliver: Callable[[ReferenceBundle], None],
                 on_error: Callable[[str], None] | None = None) -> None:
        super().__init__(name="lap-analysis", daemon=True)
        self.analyze_fn, self.deliver, self.on_error = analyze_fn, deliver, on_error
        self._jobs: queue.Queue = queue.Queue()
        self._stop_event = threading.Event()
        self.runs = 0
        self.error: BaseException | None = None
        self.last_duration_s = 0.0

    def submit(self, events: list[Event]) -> None:
        self._jobs.put(events)

    @staticmethod
    def _join(jobs: list[list[Event]]) -> list[Event]:
        """All in one, without the driver's laps of a session that is over: a new one starts with its ``SessionInfo``."""
        first = max((i for i, job in enumerate(jobs) if job and isinstance(job[0], SessionInfo)), default=0)
        seen = [e for job in jobs[:first] for e in job if isinstance(e, RivalLap)]
        return [*jobs[first], *seen, *(e for job in jobs[first + 1:] for e in job)]

    def stop(self) -> None:
        self._stop_event.set()
        self._jobs.put(None)

    def run(self) -> None:
        while True:
            job = self._jobs.get()
            stop, jobs = job is None, [job]
            while True:
                try:
                    newer = self._jobs.get_nowait()
                except queue.Empty:
                    break
                if newer is None:
                    stop = True
                else:
                    jobs.append(newer)
            if stop or self._stop_event.is_set():
                break
            t0 = time.perf_counter()
            try:
                bundle = self.analyze_fn(self._join(jobs))
            except Exception as exc:                  # a bad lap must not kill the live session
                self.error = exc
                if self.on_error is not None:
                    import traceback
                    try:
                        self.on_error(traceback.format_exc())
                    except Exception:
                        pass
                bundle = ReferenceBundle(None, [], ANALYSIS_FAILED, keep=True)
            self.last_duration_s = time.perf_counter() - t0
            self.runs += 1
            if bundle is not None:
                self.deliver(bundle)


class RivalWorker(threading.Thread):
    """Builds the laps of the other cars and publishes the ones worth keeping. Never touches the live loop."""

    def __init__(self, cfg: dict, outputs: list[queue.Queue], log: Callable[[str], None] | None = None) -> None:
        super().__init__(name="rivals", daemon=True)
        self.frames: queue.Queue = queue.Queue(maxsize=20000)
        self.builder, self.outputs, self.log = RivalLaps(cfg), outputs, log
        self._stop_event = threading.Event()
        self.error: BaseException | None = None

    def stop(self) -> None:
        self._stop_event.set()

    def run(self) -> None:
        try:
            while True:
                try:
                    ev = self.frames.get(timeout=0.1)
                except queue.Empty:
                    if self._stop_event.is_set():
                        break
                    continue
                if isinstance(ev, RivalFrame):
                    lap = self.builder.on_frame(ev)
                    if lap is not None:
                        for q in self.outputs:
                            try:
                                q.put(lap, timeout=1.0)
                            except queue.Full:
                                pass
                else:
                    self.builder.on_session(ev)
        except Exception as exc:                      # the coach goes on with the driver's own laps
            self.error = exc
        text = f"errore: {type(self.error).__name__}: {self.error}" if self.error else self.builder.summary()
        if text and self.log is not None:
            try:
                self.log(text)
            except OSError:
                pass


class LiveWorker(threading.Thread):
    def __init__(self, events: queue.Queue, tracker: LiveTracker, coach: LiveCoach,
                 on_update: Callable[[LiveUpdate], None], analysis: AnalysisWorker | None = None,
                 first_analysis_after_s: float = 2.0, race: RaceTracker | None = None,
                 race_coach: RaceCoach | None = None, wall: PitWall | None = None, wall_coach: WallCoach | None = None,
                 rain: RainWatch | None = None, wall_log: Callable[[str], None] | None = None, on_error: Callable[[str], None] | None = None,
                 tyre_cfg: dict | None = None) -> None:
        super().__init__(name="live", daemon=True)
        self.on_error = on_error
        self.events, self.tracker, self.coach = events, tracker, coach
        self.on_update, self.analysis = on_update, analysis
        self.first_analysis_after_s = first_analysis_after_s
        self.race, self.race_coach = race, race_coach
        self.wall, self.wall_coach, self.wall_log = wall, wall_coach, wall_log
        self.rain, self._call = rain, None
        self.tyre_cfg, self._tyres = tyre_cfg, None
        self._state: HudState | None = None
        self._pending_ref: queue.Queue = queue.Queue()
        self._unsaid: queue.Queue = queue.Queue()
        self._stop_event = threading.Event()
        self.history: list[Event] = []               # since the last analysis
        self.wall_voice = True
        self.samples = 0
        self.latencies_ns: deque[int] = deque(maxlen=100_000)
        self.error: BaseException | None = None
        self._session_t0: float | None = None
        self._first_done = False
        self._new_ref: LiveReference | None = None
        self._new_advice: tuple[LiveAdvice, ...] | None = None
        self._progress: str | None = None

    def offer_reference(self, bundle: ReferenceBundle) -> None:
        self._pending_ref.put(bundle)                # swapped by the live thread, between samples

    def give_back(self, say: Say) -> None:
        """Called by the UI: it was too late to say it. What still matters is said at the next good moment."""
        if say.reason in ("wall", "race"):
            self._unsaid.put(say)

    def _take_back(self) -> None:
        while True:
            try:
                say = self._unsaid.get_nowait()
            except queue.Empty:
                return
            if say.reason == "wall":
                self.coach.wall = [say.text, *self.coach.wall]
            else:
                self.coach.pending.append(say)

    def stop(self) -> None:
        self._stop_event.set()

    def _swap_reference(self) -> str | None:
        text = None
        while True:
            try:
                b = self._pending_ref.get_nowait()
            except queue.Empty:
                return text
            if b.tyres is not None and self.rain is not None:
                self.rain.tyres = b.tyres
            if b.keep:
                text = b.text
                continue
            self.tracker.set_reference(b.ref)
            if self.coach.radio is not None:
                self.coach.radio.set_status(b.trial, b.ref)
            advice = [] if b.trial is not None else b.advice
            self.coach.set_reference(b.ref, advice)
            self._new_advice = tuple(advice)
            self._new_ref = b.ref
            self._progress = b.progress or None
            text = b.text

    def run(self) -> None:
        while True:
            try:
                ev = self.events.get(timeout=0.1)
            except queue.Empty:
                if self._stop_event.is_set():
                    break
                continue
            try:
                self._event(ev)
            except Exception as exc:                      # one bad value must not switch off the HUD and the beep
                self._failed(exc)
            if isinstance(ev, SourceStatus) and ev.state in _TERMINAL:
                break

    def _failed(self, exc: Exception) -> None:
        first, self.error = self.error is None, exc
        if not first:
            return
        import traceback
        try:
            self.on_update(LiveUpdate(None, alert=LIVE_FAILED))
            if self.on_error is not None:
                self.on_error("".join(traceback.format_exception(exc)))
        except Exception:
            pass

    def _event(self, ev: Event) -> None:
        ref_text = self._swap_reference()
        self._take_back()
        if isinstance(ev, TelemetrySample):
            self._sample(ev, ref_text)
            return
        if isinstance(ev, CarState):
            self._car(ev, ref_text)
            return
        if isinstance(ev, RaceFrame):
            self._race(ev, ref_text)
            return
        self.history.append(ev)
        if isinstance(ev, SessionInfo):
            self.tracker.on_session(ev)
            if self.rain is not None:
                self.rain.water, self.rain.compound = ev.avg_path_wetness, ev.front_compound
            self.history = [ev] + [e for e in self.history if isinstance(e, RivalLap)]
            self._session_t0 = None
            self._first_done = False
        elif isinstance(ev, ScoringSample):
            self.tracker.on_scoring(ev)
            if self.rain is not None:
                self.rain.water = ev.avg_path_wetness
        elif isinstance(ev, Compound):
            if self.rain is not None:
                self.rain.compound = ev.front
        elif isinstance(ev, RivalLap):
            if self.analysis is not None and self._first_done:
                self._submit()
        elif isinstance(ev, SourceStatus):
            self.on_update(LiveUpdate(None, status=ev, reference=ref_text, live_ref=self._take_ref(), advice=self._take_advice(),
                                      processed_ns=time.perf_counter_ns(), progress=self._take_progress()))

    def _car(self, ev: CarState, ref_text: str | None) -> None:
        now = tyres_now(ev, self.tyre_cfg) if self.tyre_cfg is not None else None
        changed, self._tyres = now != self._tyres, now
        if changed or ref_text is not None:
            self.on_update(LiveUpdate(None, reference=ref_text, live_ref=self._take_ref(), advice=self._take_advice(), tyres=now,
                                      processed_ns=time.perf_counter_ns(), progress=self._take_progress()))

    def _take_ref(self) -> LiveReference | None:
        ref, self._new_ref = self._new_ref, None
        return ref

    def _take_advice(self) -> tuple[LiveAdvice, ...] | None:
        advice, self._new_advice = self._new_advice, None
        return advice

    def _take_progress(self) -> str | None:
        text, self._progress = self._progress, None
        return text

    def _race(self, f: RaceFrame, ref_text: str | None) -> None:
        info = self.race.update(f) if self.race is not None else None
        if self.coach.radio is not None:
            self.coach.radio.on_race(f)
        call = None
        if self.wall is not None:
            if self.wall.update(f, info):
                self._wall_call(self.wall.call)
            call = self._call
        says = []
        if self.race_coach is not None and self._state is not None:
            st = self._state
            if info is not None and call is None:                            # the pit wall knows better when to stop
                text = self.race_coach.fuel_warning(info)
                if text:
                    self.coach.pending.append(Say(text, "race", 0))          # waits for a straight
            text = self.race_coach.traffic(f, st.game_t >= self.coach.busy_until, st.brake > 0.05)
            if text:
                self.coach.busy_until = st.game_t + len(text) / self.coach.hud["voice_chars_per_s"]
                says.append(Say(text, "traffic", 0))
        self.on_update(LiveUpdate(None, says=says, reference=ref_text, live_ref=self._take_ref(), advice=self._take_advice(), race=info, wall=call,
                                  processed_ns=time.perf_counter_ns(), progress=self._take_progress(),
                                  born_ns=self._state.host_ns if self._state is not None else 0))

    def _wall_call(self, call: Call | None) -> None:
        if self.rain is not None:
            call = self.rain.apply(call)
        self._call = call
        says = self.wall_coach.on_call(call, self.wall.stops) if self.wall_coach is not None else []
        self.coach.wall = says if self.wall_voice else []                # what was not said last lap is old
        if self.wall_log is not None and call is not None:
            try:
                self.wall_log(f"{call} {says}")
            except OSError:
                pass

    def _sample(self, s: TelemetrySample, ref_text: str | None) -> None:
        self.history.append(s)
        state, events = self.tracker.on_sample(s)
        self._state = state
        says = self.coach.update(state, events)
        beeps = [e for e in events if isinstance(e, Beep)]
        results = [e for e in events if isinstance(e, CornerResult)]
        now = time.perf_counter_ns()
        self.samples += 1
        if s.host_ns:
            self.latencies_ns.append(now - s.host_ns)
        self.on_update(LiveUpdate(state, beeps, says, results, None, ref_text, self._take_ref(), now,
                                  progress=self._take_progress(), born_ns=s.host_ns))
        if self.analysis is not None:
            if self._session_t0 is None:
                self._session_t0 = s.elapsed_time
            if not self._first_done and s.elapsed_time - self._session_t0 >= self.first_analysis_after_s:
                self._first_done = True
                self._submit()
            if any(isinstance(e, LapDone) for e in events):
                self._submit()

    def _submit(self) -> None:
        events, self.history = self.history, []      # handed over, not copied: a long race would not fit in memory
        self.analysis.submit(events)


# --------------------------------------------------------------------------- analysis -> reference


def make_analyze_fn(cfg: dict, db_path: Path | None, focus: Callable[[], str] = lambda: "auto",
                    follow: Callable[[], bool] = lambda: False, top_n: Callable[[], int] | None = None) -> AnalyzeFn:
    """Full analysis of the session so far + earlier sessions in the DB -> live reference and advice.

    The function takes the events since the last call and remembers the laps; a ``SessionInfo`` first starts over.

    ``focus()`` (see ``kinds.FOCUS_KINDS``) limits the live advice to what the driver wants to work on,
    ``top_n()`` to that many corners at a time.
    ``follow()``: use the fastest lap of another car of the same model as the reference.
    """
    from coach_lmu.coaching import messages_it as M
    from coach_lmu.coaching.session_plan import coach
    from coach_lmu.core.analysis import SessionLaps, analyze, track_id

    laps = SessionLaps(cfg)
    earlier: dict[str, list] = {}                      # per key: laps of the recordings just before this one
    before: dict[int, tuple[dict, int]] = {}           # per trial: the track it started from, laps of earlier sessions

    def run(events: list[Event]) -> ReferenceBundle | None:
        nonlocal laps
        if isinstance(next((e for e in events if isinstance(e, (SessionInfo, TelemetrySample))), None), SessionInfo):
            laps = SessionLaps(cfg, laps.seen)
        laps.feed(events)
        db = None
        if db_path is not None and db_path.exists():
            from coach_lmu.storage.db import Database
            db = Database(db_path)
        try:
            big = 1 << 62                                  # the live session is not in the DB yet
            prior = (lambda k: db.prior_traces(k, big)) if db else None
            stored = db.corner_map if db else None
            analysis = analyze(laps, cfg, prior=prior, stored_corners=stored, follow_fastest=follow(),
                               rivals=(lambda k: db.prior_rivals(k, big)) if db else None)
            if not analysis.keys:
                return None
            current = max((lap for ka in analysis.keys for lap in ka.laps), key=lambda lap: lap.raw.index)
            ka = next(k for k in analysis.keys if current in k.laps)
            status = trial_status(db, ka, cfg, before) if db else None
            progress = lap_progress(db, ka, cfg, status, earlier)
            tyres = compare_tyres(db, ka.key, analysis.keys, cfg["rain"])
            if ka.reference is None or not ka.corners:
                return ReferenceBundle(None, [], "Nessun riferimento: arriva con il primo giro valido dopo il riscaldamento "
                                                 f"(uscita dai box e {cfg['lap_filter']['warmup_laps']} giri).", progress=progress, tyres=tyres)
            ref_metrics = [s.ref for s in ka.corner_summaries]
            live_ref = LiveReference.build(ka.key.as_id(), ka.reference, ka.corners, ref_metrics,
                                           cfg["metrics"]["exit_speed_distance_m"], ka.targets, ka.gas_targets,
                                           [s.loss_vs_ref for s in ka.corner_summaries], track_id(ka.key))
            key_id = ka.key.as_id()
            co = coach(ka, cfg, db.previous_advice(key_id, big) if db else None)
            history = co.history() if co.enough_laps else (db.previous_advice(key_id, big) if db else [])
            names = {c.number: c.name for c in ka.corners}
            wanted = focus()
            history, found = focus_history(history, wanted)
            advice = live_advice(history, names, top_n() if top_n else cfg["coaching"]["session_plan_corners"])
            m, s = divmod(ka.reference.lap_time, 60)
            text = f"Riferimento {int(m)}:{s:06.3f} ({ka.reference_source})"
            if not found:
                text += " · " + M.FOCUS_EMPTY.format(focus=M.focus_text(wanted))
            return ReferenceBundle(live_ref, advice, text, trial=status, progress=progress, tyres=tyres)
        finally:
            if db is not None:
                db.close()

    return run


def compare_tyres(db, key, keys: list, cfg: dict) -> Tyres:
    """Every lap of this car here: the archive and the ones just driven, which is how the race itself teaches."""
    from coach_lmu.core import track
    laps = db.laps_with_water(key.vehicle, key.track, key.track_length_m, cfg["trusted_from"]) if db else []
    for ka in keys:
        for lap in ka.valid_laps:
            water = track.of(lap.trace).get("wet")
            if water is not None:
                laps.append(WaterLap(water, lap.trace.lap_time, ka.key.compound))
    return compare(laps, cfg)


def lap_progress(db, ka, cfg: dict, status: TrialStatus | None, earlier: dict[str, list]) -> str:
    """Where the outing stands for the engineer: warm-up or valid laps, and why the last one did not count."""
    from coach_lmu.core import lap_filter, track
    warm, need = cfg["lap_filter"]["warmup_laps"], cfg["engineer"]["min_laps"]
    closed = [lap for lap in ka.laps if lap.raw.closed]
    if not closed:
        out = any(lap_filter.OUT_LAP in lap.status.reasons for lap in ka.laps)
        return "Uscita dai box: non conta" if out else "Giro già iniziato: non conta"
    last = max(closed, key=lambda lap: lap.raw.index)
    left = _warm_left(last, ka.laps, warm)
    if left > warm:
        return "Uscita dai box: non conta"
    if left:
        return f"Riscaldamento: giro {warm - left + 1} di {warm}"
    if status is not None:
        n = status.laps
    else:
        key_id = ka.key.as_id()
        if key_id not in earlier:
            from coach_lmu.engineer import earlier_today
            earlier[key_id] = earlier_today(db, key_id, cfg) if db else []
        laps = earlier[key_id] + [lap.trace for lap in ka.valid_laps]
        n = len(track.alike(laps, track.typical(laps), cfg["setup"])) if laps else 0
    text = f"Giri validi: {n} di {need}" if n < need else f"Giri validi: {n}, bastano per l'ingegnere"
    why = [r for r in last.status.reasons if r != lap_filter.WARM_UP]
    return text + (f" · ultimo scartato: {why[0]}" if why else "")


def _warm_left(last, laps, warm: int) -> int:
    """Laps after ``last`` that will still be warm-up."""
    from coach_lmu.core.lap_filter import IN_LAP, INCOMPLETE, OUT_LAP, WARM_UP
    if IN_LAP in last.status.reasons:                      # the next one is a lap out
        return warm + 1 if warm else 0
    if OUT_LAP in last.status.reasons:
        return warm
    if last.raw.index == 0 and INCOMPLETE in last.status.reasons:
        return 0 if last.raw.lap_number > warm else warm     # as in lap_filter.mark_warm_up
    if WARM_UP not in last.status.reasons:
        return 0
    done = 0
    for lap in sorted(laps, key=lambda lap: -lap.raw.index):
        if lap.raw.index <= last.raw.index:
            if WARM_UP not in lap.status.reasons:
                break
            done += 1
    return max(0, warm - done)


def trial_status(db, ka, cfg: dict, before: dict) -> TrialStatus | None:
    """The trial under way for this car, track and conditions, and what the last lap is worth to it."""
    from coach_lmu.core import lap_filter, track
    from coach_lmu.engineer import after_trial
    row = db.open_trial(ka.key.as_id())
    if row is None:
        return None
    if row["id"] not in before:                            # the database does not change while driving
        sessions = db.traces_by_session(row["key_id"])
        usual = track.typical([t for sid, _, ls in sessions if sid == row["session_id"] for t in ls])
        later = [t for sid, when, ls in sessions if after_trial(when, sid, row) for t in ls]
        before[row["id"]] = usual, len(track.alike(later, usual, cfg["setup"]))
    usual, laps = before[row["id"]]
    good = [lap.trace for lap in ka.valid_laps]
    out = TrialStatus(row, laps + len(track.alike(good, usual, cfg["setup"])))
    warm = cfg["lap_filter"]["warmup_laps"]
    closed = [lap for lap in ka.laps if lap.raw.closed]
    if not closed:                                         # leaving the pits
        return replace(out, lap=min(lap.raw.lap_number for lap in ka.laps) - 1, warm_left=warm + 1) if warm else out
    last = max(closed, key=lambda lap: lap.raw.index)
    why = set(last.status.reasons)
    pits = {lap_filter.OUT_LAP, lap_filter.IN_LAP, lap_filter.PIT}
    return replace(out, lap=last.raw.lap_number, lost=bool(why & {lap_filter.INVALID, lap_filter.SPIN}) and not why & (pits | {lap_filter.WARM_UP}),
                   warm_left=_warm_left(last, ka.laps, warm),
                   track_changed=bool(track.differs(last.raw.track_meta() or {}, usual, cfg["setup"])))


# --------------------------------------------------------------------------- session wiring


class LiveSession:
    """Wires the threads. ``on_update`` is called on the live thread: the UI must hop to its own."""

    def __init__(self, source: TelemetrySource, cfg: dict, on_update: Callable[[LiveUpdate], None],
                 recording_path: Path | None, db_path: Path | None, audio_only: bool = False,
                 analyze_fn: AnalyzeFn | None = None, on_error: Callable[[str], None] | None = None,
                 focus: Callable[[], str] = lambda: "auto", top_n: Callable[[], int] | None = None, cues: bool = False, traffic: str = "classes", follow: Callable[[], bool] = lambda: False,
                 rival_log: Callable[[str], None] | None = None, plan: Race | None = None,
                 wall_log: Callable[[str], None] | None = None) -> None:
        from coach_lmu import __version__
        from coach_lmu.sources.runner import AcquisitionThread
        from coach_lmu.storage.recorder import RecorderThread
        from coach_lmu.storage.recording import RecordingWriter
        self.cfg = cfg
        self.recording_path = recording_path
        live_q: queue.Queue = queue.Queue(maxsize=cfg["hud"].get("live_queue_size", 256))
        outputs = [live_q]
        self.recorder = None
        if recording_path is not None:
            rec_q: queue.Queue = queue.Queue()
            writer = RecordingWriter(recording_path, {"app": "coach-lmu", "app_version": __version__,
                                                      "source": source.name},
                                     cfg["recording"]["flush_interval_s"])

            def recording_failed(details: str) -> None:
                on_update(LiveUpdate(None, alert=RECORDING_FAILED))
                if on_error is not None:
                    on_error(details)
            self.recorder = RecorderThread(rec_q, writer, recording_failed)
            outputs.append(rec_q)
        self.rivals = RivalWorker(cfg, outputs, rival_log)
        self.acq = AcquisitionThread(source, outputs, cfg["acquisition"]["poll_interval_s"],
                                     rival_output=self.rivals.frames, race_output=live_q,
                                     give_up_s=cfg["acquisition"]["read_give_up_s"], on_error=on_error)
        tracker = LiveTracker(cfg["hud"], cfg["metrics"])
        live_coach = LiveCoach(cfg["coaching"], cfg["hud"], audio_only=audio_only, cues=cues, radio=Radio(cfg),
                               warm_laps=cfg["lap_filter"]["warmup_laps"])
        self.worker = LiveWorker(live_q, tracker, live_coach, on_update,
                                 first_analysis_after_s=cfg["hud"]["first_analysis_after_s"],
                                 race=RaceTracker(cfg["race"]),
                                 race_coach=RaceCoach(cfg["race"], cfg["traffic"], traffic),
                                 wall=PitWall(plan or Race(), cfg["pit_wall"]), wall_coach=WallCoach(cfg["pit_wall"]),
                                 rain=RainWatch(cfg["rain"], (plan or Race()).stop_s, (plan or Race()).tyre_s),
                                 wall_log=wall_log, on_error=on_error, tyre_cfg=cfg["setup"])
        self.analysis = AnalysisWorker(analyze_fn or make_analyze_fn(cfg, db_path, focus, follow, top_n), self.worker.offer_reference,
                                       on_error)
        self.worker.analysis = self.analysis

    def start(self) -> None:
        if self.recorder:
            self.recorder.start()
        self.analysis.start()
        self.worker.start()
        self.rivals.start()
        self.acq.start()

    def stop(self) -> None:
        self.acq.stop()

    def join(self, timeout: float | None = None) -> None:
        self.acq.join(timeout)
        self.rivals.stop()
        self.rivals.join(timeout)
        self.worker.stop()
        self.worker.join(timeout)
        if self.recorder:
            self.recorder.stop()
            self.recorder.join(timeout)
        self.analysis.stop()
        self.analysis.join(timeout)

    @property
    def running(self) -> bool:
        return self.acq.is_alive() or self.worker.is_alive()
