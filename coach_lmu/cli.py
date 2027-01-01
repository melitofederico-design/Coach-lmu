"""Command line interface. User-facing text is Italian."""

from __future__ import annotations

import argparse
import json
import queue
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from coach_lmu import __version__
from coach_lmu.config import load_config, safe_config
from coach_lmu.core.session_summary import SessionSummary, summarize
from coach_lmu.sources.base import TelemetrySource
from coach_lmu.sources.replay import ReplaySource
from coach_lmu.sources.runner import AcquisitionThread
from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource
from coach_lmu.storage import paths
from coach_lmu.storage.db import Database
from coach_lmu.storage.recorder import RecorderThread
from coach_lmu.storage.recording import RecordingError, RecordingWriter, RecordingReader

NOT_YET = 2


def _fmt_time(seconds: float) -> str:
    if seconds is None or seconds <= 0:
        return "--:--.---"
    m, s = divmod(seconds, 60.0)
    return f"{int(m)}:{s:06.3f}"


def print_summary(summary: SessionSummary, out=None) -> None:
    out = out or sys.stdout
    for info in summary.sessions:
        print(f"Sessione {info.session} · fonte {info.source} · pista {info.track_name} "
              f"({info.track_length:.0f} m) · auto {info.vehicle_name} [{info.vehicle_class}]", file=out)
    print(f"Campioni telemetria: {summary.telemetry_count} a {summary.telemetry_hz:.1f} Hz · "
          f"scoring: {summary.scoring_count} a {summary.scoring_hz:.1f} Hz · "
          f"durata {summary.duration_s:.1f} s · velocità max {summary.max_speed_kmh:.1f} km/h", file=out)
    if not summary.laps:
        print("Nessun giro completato.", file=out)
    for lap in summary.laps:
        flag = " (non valido)" if lap.invalidated else ""
        print(f"  S{lap.session} giro {lap.lap_number:>2}: {_fmt_time(lap.lap_time)}  "
              f"settori {lap.sector1:6.3f} / {lap.sector2 - lap.sector1:6.3f} / {lap.sector3:6.3f}{flag}",
              file=out)
    if summary.statuses:
        print("Stati sorgente: " + " → ".join(summary.statuses), file=out)


def _make_source(args, config) -> TelemetrySource | None:
    if args.source == "lmu":
        if sys.platform != "win32":
            print("La lettura live da LMU funziona solo su Windows (usa --source synthetic).", file=sys.stderr)
            return None
        from coach_lmu.sources.lmu_native import LmuNativeSource
        acq = config["acquisition"]
        return LmuNativeSource(stale_timeout_s=acq["stale_timeout_s"],
                               reconnect_interval_s=acq["reconnect_interval_s"],
                               max_retries=acq["read_retries"],
                               car_state_hz=acq["car_state_hz"], race=True,
                               rival_max_cars=int(config["rivals"]["max_cars"]),
                               rival_hz=config["rivals"]["sample_hz"])
    if args.source == "synthetic":
        laps = ("out",) + ("flying",) * args.laps + ("in",)
        scenario = SyntheticScenario(laps=laps, seed=args.seed if args.seed is not None else config["synthetic"]["seed"],
                                     rate_hz=config["synthetic"]["rate_hz"],
                                     scoring_rate_hz=config["synthetic"]["scoring_rate_hz"])
        return SyntheticSource(scenario, speed=1.0 if args.realtime else None)
    return None


def cmd_record(args) -> int:
    config = load_config(paths.user_config_path())
    source = _make_source(args, config)
    if source is None:
        return NOT_YET
    paths.ensure_dirs()
    out = Path(args.out) if args.out else paths.new_recording()
    header = {"app": "coach-lmu", "app_version": __version__, "source": source.name}
    q: queue.Queue = queue.Queue()  # recorder queue is lossless
    writer = RecordingWriter(out, header, config["recording"]["flush_interval_s"])
    recorder = RecorderThread(q, writer)
    from coach_lmu.live_pipeline import RivalWorker
    rivals = RivalWorker(config, [q], paths.append_rival_log)
    acq = AcquisitionThread(source, [q], config["acquisition"]["poll_interval_s"], rival_output=rivals.frames,
                            give_up_s=config["acquisition"]["read_give_up_s"], on_error=paths.append_crash_log)
    recorder.start()
    rivals.start()
    acq.start()
    if source.name == "lmu":
        print(f"Registrazione in corso su {out}. Premi Ctrl+C per terminare.")
    last_state = None
    try:
        while acq.is_alive():
            acq.join(0.2)
            if source.name == "lmu" and source.state != last_state:
                last_state = source.state
                print(f"  stato: {last_state.value}")
    except KeyboardInterrupt:
        print("Interrotto: chiudo la registrazione…", file=sys.stderr)
        acq.stop()
        acq.join()
        rivals.stop()
        rivals.join()
        recorder.stop()
    recorder.join()
    rivals.stop()
    rivals.join()
    if acq.dropped[0]:
        print(f"Attenzione: {acq.dropped[0]} eventi persi in registrazione.", file=sys.stderr)
    if acq.error or recorder.error:
        print(f"Errore: {acq.error or recorder.error}", file=sys.stderr)
        return 1
    with RecordingReader(out) as events:
        summary, info = summarize(events), events.info
    if not summary.sessions:
        print(f"Registrazione salvata: {out}, ma non contiene una sessione (LMU non era in pista):"
              " non la aggiungo al database.")
        return 0
    db = Database(paths.database_path())
    session_id = db.add_session(out.resolve(), summary, info.truncated)
    db.close()
    print(f"Registrazione salvata: {out} (sessione #{session_id}, {writer.records} record, "
          f"eventi persi: {sum(acq.dropped)})")
    print_summary(summary)
    return 0


def cmd_replay(args) -> int:
    path = Path(args.file)
    try:
        source = ReplaySource(path, speed=args.speed)
        source.open()
    except (OSError, RecordingError) as exc:
        print(f"Impossibile aprire {path}: {exc}", file=sys.stderr)
        return 1
    events = list(source.iter_all())
    truncated = source.truncated
    source.close()
    print(f"Replay di {path}" + (" (file troncato: letti i record validi)" if truncated else ""))
    print_summary(summarize(events))
    return 0


def run_diagnose_to_file(seconds: float, dump: bool, echo=None) -> tuple[bool, str, Path]:
    """Windows only. Runs the diagnosis, saves the text report in the data folder."""
    import io
    from coach_lmu.diagnose import run_diagnose
    from coach_lmu.sources import lmu_layout as L
    from coach_lmu.sources.win32_shm import Win32FrameWaiter, Win32MappedView
    paths.ensure_dirs()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dump_path = paths.data_dir() / f"diagnose-{stamp}.bin" if dump else None

    class Tee(io.TextIOBase):
        def __init__(self):
            self.parts = []

        def write(self, s):
            if echo is not None:
                echo(s)
            self.parts.append(s)
            return len(s)

    tee = Tee()
    res = run_diagnose(lambda: Win32MappedView(L.MAPPING_NAME),
                       lambda: Win32FrameWaiter(L.HOLD_EVENT_NAME, L.DATA_EVENT_NAME),
                       seconds=seconds, out=tee, dump_path=dump_path)
    report = paths.data_dir() / f"diagnose-{stamp}.txt"
    text = "".join(tee.parts)
    report.write_text(text, encoding="utf-8")
    return res.ok, text, report


def cmd_diagnose(args) -> int:
    if sys.platform != "win32":
        print("diagnose legge la memoria condivisa di LMU: va lanciato su Windows con il gioco aperto.",
              file=sys.stderr)
        return 1
    ok, _, report = run_diagnose_to_file(args.seconds, args.dump, echo=sys.stdout.write)
    print(f"\nReport salvato in: {report}")
    return 0 if ok else 1


def cmd_sessions(args) -> int:
    db = Database(paths.database_path())
    rows = db.sessions()
    if not rows:
        print("Nessuna sessione registrata.")
    for row in rows:
        laps = db.laps(row["id"])
        best = min((lap["lap_time"] for lap in laps if not lap["invalidated"] and lap["lap_time"] > 0), default=0)
        print(f"#{row['id']} {row['recorded_at']} {row['track_name']} · {row['vehicle_name']} · "
              f"{len(laps)} giri · migliore {_fmt_time(best)} · {row['recording_path']}")
    db.close()
    return 0


# --------------------------------------------------------------------------- analysis


def _open_session(db: Database, ref: str) -> tuple[int, Path] | None:
    """A session is a database id (see `sessions`) or a .clmu path (added if new)."""
    if ref.isdigit():
        row = db.session(int(ref))
        if row is None:
            print(f"Sessione #{ref} non trovata (vedi `coach-lmu sessions`).", file=sys.stderr)
            return None
        return row["id"], Path(row["recording_path"])
    path = Path(ref).resolve()
    if not path.exists():
        print(f"File non trovato: {path}", file=sys.stderr)
        return None
    row = db.session_by_path(path)
    if row is not None:
        return row["id"], path
    try:
        with RecordingReader(path) as events:                # read as it goes: hours of driving do not fit in memory
            summary, info = summarize(events), events.info
    except (OSError, RecordingError) as exc:
        print(f"Impossibile leggere {path}: {exc}", file=sys.stderr)
        return None
    if not summary.sessions:
        print(f"{path} non contiene una sessione.", file=sys.stderr)
        return None
    ended = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    return db.add_session(path, summary, info.truncated, ended), path


def follows_fastest() -> bool:
    """The choice made in the app: follow the fastest driver (default) or only yourself."""
    try:
        data = json.loads((paths.data_dir() / "overlay.json").read_text(encoding="utf-8"))
        return data.get("reference", "fastest") != "self"
    except (OSError, ValueError, AttributeError):
        return True


def _analyze_session(ref: str):
    from coach_lmu.coaching.session_plan import coach
    from coach_lmu.core.analysis import analyze, track_id
    from coach_lmu.core.fitted import corrected
    config = safe_config(paths.user_config_path())
    db = Database(paths.database_path())
    try:
        opened = _open_session(db, ref)
        if opened is None:
            return None
        sid, path = opened
        try:
            with RecordingReader(path) as events:
                analysis = analyze(corrected(events, db.compounds()), config, prior=lambda key_id: db.prior_traces(key_id, sid),
                                   stored_corners=db.corner_map, rivals=lambda key_id: db.prior_rivals(key_id, sid),
                                   follow_fastest=follows_fastest())
        except (OSError, RecordingError) as exc:
            print(f"Impossibile leggere {path}: {exc}", file=sys.stderr)
            return None
        for key_id, traces in analysis.rivals.items():
            for trace in traces:
                db.save_rival(sid, key_id, trace)
        coachings = {}
        for ka in analysis.keys:
            key_id = ka.key.as_id()
            db.save_traces(sid, key_id, [lap.trace for lap in ka.valid_laps], [lap.trace for lap in ka.warm_up_laps])
            if ka.corners:
                db.save_corner_map(track_id(ka.key), ka.corners)
            co = coach(ka, config, db.previous_advice(key_id, sid))
            db.save_advice(sid, key_id, co.history())
            coachings[key_id] = co
        db.keep_only(sid, {(ka.key.as_id(), lap.trace.meta["game_session"], lap.trace.meta["lap_number"])
                           for ka in analysis.keys for lap in (*ka.valid_laps, *ka.warm_up_laps)})
        from coach_lmu.setup_history import note_setup
        for ka in analysis.keys:
            note_setup(db, sid, ka.key, path, config["setup"])
        return sid, analysis, config, coachings
    finally:
        db.close()


def cmd_analyze(args) -> int:
    res = _analyze_session(args.session)
    if res is None:
        return 1
    sid, analysis, config, coachings = res
    print(f"Sessione #{sid}: {analysis.total_laps} giri, telemetria a {analysis.rate_hz:.0f} Hz")
    for ka in analysis.keys:
        print(f"\n== {ka.key.as_text()}")
        for lap in ka.laps:
            state = "valido" if lap.valid else ", ".join(lap.status.reasons)
            mark = "  [riferimento]" if lap.is_reference else ""
            delta = f"{lap.delta_ref:+.3f}" if lap.delta_ref is not None and lap.raw.closed else "   –  "
            print(f"  {lap.label:<12} {_fmt_time(lap.lap_time if lap.raw.closed else 0)}  {delta}  {state}{mark}")
        if ka.reference is None:
            print("  Nessun giro valido completo: niente analisi.")
            continue
        print(f"  Riferimento {_fmt_time(ka.reference.lap_time)} ({ka.reference_source})"
              + (f" · tu {_fmt_time(ka.own_best.lap_time)}" if ka.rival else "")
              + (f" · ideale {_fmt_time(ka.ideal.time)}" if ka.ideal else ""))
        if not ka.enough_laps:
            print(f"  Servono almeno {config['reference']['min_valid_laps']} giri validi per stime e priorità "
                  f"(ne hai {ka.n_valid_total}).")
        for s in ka.corner_summaries:
            r = s.ref
            est = f" · stima: staccata fino a {s.estimate.shift_m:.0f} m più tardi" if s.estimate else ""
            loss = f"{s.loss_vs_ref:+.3f} s" if s.loss_vs_ref is not None else "–"
            bp = f"{r.brake_point:.0f} m" if r.brake_point is not None else "senza frenata"
            print(f"  {s.corner.name:<10} staccata {bp:>12} · Vmin {r.vmin_kmh:5.1f} km/h a {r.apex:.0f} m · "
                  f"perdita media {loss} · confidenza {s.confidence:.2f}{est}")
        co = coachings[ka.key.as_id()]
        if not co.enough_laps or co.note:
            print("  " + co.note)
            continue
        for r in co.reinforcements:
            print(f"  ★ {r.text}")
        print("  Consigli prioritari:")
        for i, a in enumerate(co.priorities, start=1):
            print(f"   {i}. {a.text}  (confidenza {a.confidence:.2f})")
        print("  Piano per la prossima sessione (le curve dove perdi più tempo):")
        for item in co.plan:
            print(f"   - {item.name} (perdi {item.loss_s:.3f} s a giro). Esercizio: {item.exercise}")
    return 0


def make_report(session_ref: str, out: Path | None = None) -> tuple[int, Path] | None:
    """Analyze a session (id or .clmu path), save what the next sessions need, write the HTML report."""
    res = _analyze_session(session_ref)
    return None if res is None else write_report(res, out)


def write_report(res, out: Path | None = None) -> tuple[int, Path]:
    """The HTML report of an analysis already made by ``_analyze_session``."""
    from coach_lmu.ui.report import render
    sid, analysis, config, coachings = res
    first = analysis.keys[0].key if analysis.keys else None
    title = f"sessione #{sid}" + (f" · {first.track} · {first.vehicle}" if first else "")
    paths.ensure_dirs()
    out = out or paths.reports_dir() / f"report-sessione-{sid}.html"
    out.write_text(render(analysis, config, title, coachings), encoding="utf-8")
    return sid, out


def cmd_report(args) -> int:
    res = make_report(args.session, Path(args.out) if args.out else None)
    if res is None:
        return 1
    print(f"Report salvato: {res[1]}")
    return 0


def cmd_corners(args) -> int:
    from coach_lmu.core.analysis import track_id
    db = Database(paths.database_path())
    try:
        if args.action == "rename":
            row = db.session(int(args.session)) if args.session.isdigit() else None
            if row is None:
                print("Indica il numero della sessione (vedi `coach-lmu sessions`).", file=sys.stderr)
                return 1
            tid = f"{row['track_name']}|{int(round(row['track_length']))}"
            if not db.rename_corner(tid, args.number, args.name):
                print(f"Curva {args.number} non trovata per {row['track_name']}: lancia prima `analyze`.",
                      file=sys.stderr)
                return 1
            print(f"Curva {args.number} di {row['track_name']} ora si chiama «{args.name}».")
            return 0
        tracks = db.corner_tracks()
        if not tracks:
            print("Nessuna mappa delle curve: lancia `analyze` su una sessione.")
        for tid in tracks:
            name, length = tid.rsplit("|", 1)
            print(f"{name} ({length} m)")
            for c in db.corner_map(tid):
                print(f"  {c.number:>3}  {c.name:<24} apice a {c.apex_d:.0f} m")
        return 0
    finally:
        db.close()


def cmd_live(args) -> int:
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:
        print("Per l'overlay serve PySide6: .venv\\Scripts\\python.exe -m pip install PySide6 (vedi docs/SETUP.md).",
              file=sys.stderr)
        return 1
    from coach_lmu.ui.live_run import LiveRun

    config = load_config(paths.user_config_path())
    if args.replay:
        try:
            source = ReplaySource(Path(args.replay), speed=args.speed)
        except (OSError, RecordingError) as exc:
            print(f"Impossibile aprire {args.replay}: {exc}", file=sys.stderr)
            return 1
    else:
        args.realtime = False
        source = _make_source(args, config)
        if source is None:
            return NOT_YET
        if args.source == "synthetic":
            source.speed = args.speed
    paths.ensure_dirs()
    from coach_lmu.ui.theme import apply_theme
    app = QApplication.instance() or QApplication(sys.argv[:1])
    apply_theme(app)
    settings_path = paths.data_dir() / "overlay.json"
    settings = load_overlay_settings(config, settings_path)
    if args.audio_only:
        settings.audio_only = True
    if args.no_voice:
        settings.voice = False
    run = LiveRun(config, source, settings, settings_path, record=not args.no_record and not args.replay)
    if settings.voice and not run.audio.voice_available:
        print(f"Attenzione: {run.audio.voice_status}. Resta il segnale acustico.", file=sys.stderr)
    run.done.connect(app.quit)
    if args.max_seconds:
        from PySide6.QtCore import QTimer
        QTimer.singleShot(int(args.max_seconds * 1000), run.stop)
    print("Coach LMU live: chiudi con «Termina sessione e analizza» nella finestra Coach LMU.")
    run.start()
    if not run.finished:
        app.exec()
    ctl = run.controller
    lat = ctl.latency_ms()
    if lat:
        print(f"Latenza campione→HUD su {lat['n']} campioni: mediana {lat['p50']:.1f} ms, "
              f"99° percentile {lat['p99']:.1f} ms, massima {lat['max']:.1f} ms")
    print(f"Segnali di staccata: {ctl.beeps} · messaggi vocali: {len(ctl.spoken)}")
    out = run.out
    if out is not None and out.exists():
        with RecordingReader(out) as events:
            on_track = bool(summarize(events).sessions)
        if not on_track:
            print(f"Registrazione {out}: nessuna sessione in pista, non la aggiungo al database.")
            return 0
        print(f"Registrazione salvata: {out}")
        args.session = str(out)
        return cmd_analyze(args)
    return 0


def load_overlay_settings(config, settings_path: Path):
    """Saved HUD settings; the config file gives the defaults for a first start."""
    from coach_lmu.ui.overlay import OverlaySettings
    hud = config["hud"]
    defaults = OverlaySettings(opacity=hud["opacity"], scale=hud["scale"], voice=hud["voice_enabled"],
                               audio_only=hud["audio_only"], reaction_time_s=hud["reaction_time_s"],
                               beep_volume=hud["beep_volume"], voice_volume=hud["voice_volume"])
    return OverlaySettings.load(settings_path, defaults)


def cmd_gui(args) -> int:
    from coach_lmu.gui import run_gui
    return run_gui(source=args.source, selftest=args.selftest, speed=args.speed)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="coach-lmu", description="Coach di guida per Le Mans Ultimate")
    p.add_argument("--version", action="version", version=f"coach-lmu {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    r = sub.add_parser("record", help="registra una sessione")
    r.add_argument("--source", choices=["synthetic", "lmu"], default="lmu" if sys.platform == "win32" else "synthetic")
    r.add_argument("--out", help="file .clmu di destinazione")
    r.add_argument("--laps", type=int, default=4, help="(sintetico) giri lanciati tra out lap e in lap")
    r.add_argument("--seed", type=int, help="(sintetico) seme del generatore")
    r.add_argument("--realtime", action="store_true", help="(sintetico) a velocità reale invece che massima")
    r.set_defaults(func=cmd_record)

    rp = sub.add_parser("replay", help="rilegge una registrazione")
    rp.add_argument("file")
    rp.add_argument("--speed", type=float, default=None, help="1.0 = tempo reale; omesso = massima velocità")
    rp.set_defaults(func=cmd_replay)

    s = sub.add_parser("sessions", help="elenca le sessioni registrate")
    s.set_defaults(func=cmd_sessions)

    a = sub.add_parser("analyze", help="analizza una sessione")
    a.add_argument("session", help="numero della sessione (vedi `sessions`) o file .clmu")
    a.set_defaults(func=cmd_analyze)
    rep = sub.add_parser("report", help="report HTML di una sessione")
    rep.add_argument("session", help="numero della sessione (vedi `sessions`) o file .clmu")
    rep.add_argument("--out", help="file .html di destinazione")
    rep.set_defaults(func=cmd_report)
    cs = sub.add_parser("corners", help="elenca o rinomina le curve")
    csub = cs.add_subparsers(dest="action", required=True)
    csub.add_parser("list", help="elenca le curve di ogni pista").set_defaults(func=cmd_corners)
    rn = csub.add_parser("rename", help="rinomina una curva")
    rn.add_argument("session", help="numero di una sessione su quella pista")
    rn.add_argument("number", type=int, help="numero della curva")
    rn.add_argument("name", help="nuovo nome")
    rn.set_defaults(func=cmd_corners)
    d = sub.add_parser("diagnose", help="verifica la connessione a LMU (Windows, gioco aperto)")
    d.add_argument("--seconds", type=float, default=10.0, help="durata del campionamento")
    d.add_argument("--dump", action="store_true",
                   help="salva anche una copia del buffer, senza nomi, Steam ID, server e percorsi")
    d.set_defaults(func=cmd_diagnose)
    lv = sub.add_parser("live", help="avvia l'overlay e il coach in tempo reale")
    lv.add_argument("--source", choices=["synthetic", "lmu"], default="lmu" if sys.platform == "win32" else "synthetic")
    lv.add_argument("--replay", metavar="FILE", help="usa una registrazione .clmu al posto del gioco")
    lv.add_argument("--speed", type=float, default=1.0, help="(replay/sintetico) 1.0 = tempo reale")
    lv.add_argument("--laps", type=int, default=4, help="(sintetico) giri lanciati")
    lv.add_argument("--seed", type=int, help="(sintetico) seme del generatore")
    lv.add_argument("--audio-only", action="store_true", help="modalità solo audio (VR): niente overlay")
    lv.add_argument("--no-voice", action="store_true", help="niente consigli vocali, solo il segnale acustico")
    lv.add_argument("--no-record", action="store_true", help="non registrare la sessione")
    lv.add_argument("--max-seconds", type=float, help="termina da solo dopo questi secondi (prove)")
    lv.set_defaults(func=cmd_live)
    g = sub.add_parser("gui", help="apre la finestra principale (come il doppio clic su CoachLMU.exe)")
    g.add_argument("--source", choices=["synthetic", "lmu"], default="lmu" if sys.platform == "win32" else "synthetic")
    g.add_argument("--speed", type=float, default=1.0, help="(sintetico) 1.0 = tempo reale")
    g.add_argument("--selftest", action="store_true", help="apre e chiude la finestra (verifica dell'installazione)")
    g.set_defaults(func=cmd_gui)
    return p


def _utf8_streams() -> None:
    """Windows consoles and pipes often use a legacy code page (cp1252/cp850) that cannot print
    the arrows, stars and dots of the Italian output: never crash on a character, replace it."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


def main(argv: list[str] | None = None) -> int:
    _utf8_streams()
    args = build_parser().parse_args(argv)
    return args.func(args)
