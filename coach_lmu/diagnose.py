"""``diagnose``: checks the LMU_Data connection and prints what Coach LMU sees.

Read-only. Answers the open questions that need the real game (Q2-Q4, Q6, Q8,
Q12) on evidence. Output is Italian; field names stay as in the game headers.
"""

from __future__ import annotations

import ctypes as C
import math
import platform
import statistics
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, TextIO

from coach_lmu import __version__
from coach_lmu.sources import lmu_layout as L
from coach_lmu.sources.lmu_reader import FrameWaiter, LayoutMismatch, LmuReader, MappedView, Snapshot


@dataclass
class _Row:
    wall: float
    snap: Snapshot


@dataclass
class DiagnoseResult:
    ok: bool
    lines: list[str] = field(default_factory=list)


def _f(x: float, nd: int = 2) -> str:
    return f"{x:.{nd}f}" if math.isfinite(x) else str(x)


def _rate(values: list[float], wall: list[float]) -> tuple[float, float]:
    """(per wall second, per game second) of distinct consecutive values.

    Only the stretch after the last backwards jump of the game clock counts: the buffer can still
    hold a sample of an earlier game session (e.g. kept alive by another app) when sampling starts."""
    start = max((i for i in range(1, len(values)) if values[i] < values[i - 1]), default=0)
    values, wall = values[start:], wall[start:]
    if len(values) < 2:
        return 0.0, 0.0
    span_wall = wall[-1] - wall[0]
    span_game = values[-1] - values[0]
    n = len(values) - 1
    return (n / span_wall if span_wall > 0 else 0.0, n / span_game if span_game > 0 else 0.0)


def sanitize_dump(raw: bytes) -> bytes:
    """Zero out personal data (names, Steam IDs, server, Windows paths) before saving."""
    buf = bytearray(raw[:L.LAYOUT_SIZE].ljust(L.LAYOUT_SIZE, b"\0"))
    obj = L.SharedMemoryObjectOut.from_buffer(buf)
    C.memset(C.addressof(obj.paths), 0, C.sizeof(obj.paths))
    si = obj.scoring.scoringInfo
    for name in ("mPlayerName", "mPlrFileName", "mServerName"):
        fld = getattr(L.ScoringInfoV01, name)
        C.memset(C.addressof(si) + fld.offset, 0, fld.size)
    si.mServerPublicIP = 0
    si.mServerPort = 0
    C.memset(C.addressof(obj.scoring) + L.SharedMemoryScoringData.scoringStream.offset, 0, 65536)
    for v in obj.scoring.vehScoringInfo:
        C.memset(C.addressof(v) + L.VehicleScoringInfoV01.mDriverName.offset, 0, 32)
        v.mSteamID = 0
    del obj
    return bytes(buf)


def run_diagnose(
    open_view: Callable[[], MappedView],
    open_waiter: Callable[[], FrameWaiter] | None,
    seconds: float = 5.0,
    out: TextIO | None = None,
    monotonic: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    dump_path: Path | None = None,
) -> DiagnoseResult:
    out = out or sys.stdout
    res = DiagnoseResult(ok=False)

    def say(line: str = "") -> None:
        res.lines.append(line)
        print(line, file=out)

    say(f"=== Coach LMU diagnose (v{__version__}) ===")
    say(f"Sistema: {platform.platform()} · Python {platform.python_version()}")

    say("\n[1] Layout atteso (trascrizione in coach_lmu/sources/lmu_layout.py)")
    problems = L.check_layout()
    say(f"  sizeof(SharedMemoryObjectOut) = {L.LAYOUT_SIZE}, fine dati = {L.DATA_END}, "
        f"TelemInfoV01 = {L.SIZE_TELEM}, VehicleScoringInfoV01 = {L.SIZE_VEH_SCORING}")
    say("  OK" if not problems else "  ERRORE: " + "; ".join(problems))

    say("\n[2] Apertura di LMU_Data in sola lettura")
    try:
        view = open_view()
    except OSError as exc:
        say(f"  NON TROVATO: {exc}")
        say("  → Avvia LMU, attiva Impostazioni › Gameplay › 'Enable Plugins', entra in pista e rilancia.")
        return res
    try:
        say(f"  OK · regione mappata: {view.size} byte (arrotondata alla pagina di memoria)")
        verdict = "OK" if view.size >= L.LAYOUT_SIZE else (
            "OK (fine dati coperta)" if view.size >= L.DATA_END else "TROPPO PICCOLA: layout diverso")
        say(f"  ≥ {L.DATA_END} (fine dati) / {L.LAYOUT_SIZE} (sizeof atteso): {verdict}")
        try:
            reader = LmuReader(view)
        except LayoutMismatch as exc:
            say(f"  ERRORE layout: {exc}")
            return res

        say("\n[3] Eventi di frame (LMU_Data_HoldEvent / LMU_Data_DataEvent)")
        waiter = None
        if open_waiter is not None:
            try:
                waiter = open_waiter()
                say("  presenti: la lettura si sincronizza sui frame del gioco")
            except OSError as exc:
                say(f"  assenti ({exc}): uso il polling")
        else:
            say("  non richiesti")

        say(f"\n[4] Campionamento per {seconds:g} s (resta in pista e guida, se puoi)")
        rows: list[_Row] = []
        t0 = monotonic()
        polls = waits_ok = 0
        while monotonic() - t0 < seconds:
            polls += 1
            if waiter is not None:
                waits_ok += bool(waiter.wait(0.05))
            else:
                sleep(0.002)
            snap = reader.snapshot()
            if snap is not None:
                rows.append(_Row(monotonic(), snap))
        if waiter is not None:
            waiter.close()
        if dump_path is not None:
            dump_path.parent.mkdir(parents=True, exist_ok=True)
            dump_path.write_bytes(sanitize_dump(view.read(0, min(view.size, L.LAYOUT_SIZE))))
    finally:
        view.close()

    tel_rows, last_et = [], None
    sco_rows, last_set = [], None
    for r in rows:
        t = r.snap.telem
        if t is not None and r.snap.player_has_vehicle and t.mElapsedTime != last_et:
            last_et = t.mElapsedTime
            tel_rows.append(r)
        if r.snap.scoring_info.mCurrentET != last_set:
            last_set = r.snap.scoring_info.mCurrentET
            sco_rows.append(r)
    tw, tg = _rate([r.snap.telem.mElapsedTime for r in tel_rows], [r.wall for r in tel_rows])
    sw, sg = _rate([r.snap.scoring_info.mCurrentET for r in sco_rows], [r.wall for r in sco_rows])
    say(f"  letture: {polls} · snapshot coerenti: {len(rows)} · ritentativi testimone: {reader.total_retries}"
        f" · letture incoerenti scartate: {reader.incoherent_reads}"
        + (f" · frame segnalati: {waits_ok}" if waiter is not None else ""))
    say(f"  telemetria: {len(tel_rows)} campioni nuovi · {_f(tw, 1)} Hz (orologio PC) · {_f(tg, 1)} Hz (orologio gioco)")
    say(f"  scoring:    {len(sco_rows)} aggiornamenti · {_f(sw, 1)} Hz (orologio PC) · {_f(sg, 1)} Hz (orologio gioco)")

    if not rows:
        say("  Nessuna lettura coerente: il gioco sta scrivendo? Rilancia dentro una sessione.")
        return res
    last = rows[-1].snap
    events = L.event_names(last.events)
    if not tel_rows:
        if events and events[-1] in ("SME_UNINIT_APPLICATION", "SME_SHUTDOWN"):
            say("  LMU_Data esiste ma LMU non sta scrivendo: l'ultimo evento dice che il gioco si è chiuso."
                " Un altro programma (es. TinyPedal) tiene aperto il buffer. Avvia LMU, entra in pista e rilancia.")
        else:
            say("  Nessun campione nuovo: sei in pista? Nei menu e in pausa LMU non aggiorna la telemetria.")
    si, v, t = last.scoring_info, last.vehicle, last.telem
    say("\n[5] Sessione e giocatore")
    say(f"  gameVersion = {last.game_version} · coda eventi = {events or '(vuota)'} · grezzi = {list(last.events)}")
    say(f"  pista (mTrackName) = '{L.cstr(si.mTrackName)}' · lunghezza giro (mLapDist) = {_f(si.mLapDist, 1)} m")
    say(f"  sessione (mSession) = {si.mSession} · fase (mGamePhase) = {si.mGamePhase} · in realtime = {bool(si.mInRealtime)}")
    say(f"  meteo: mRaining = {_f(si.mRaining)} · mDarkCloud = {_f(si.mDarkCloud)} · aria {_f(si.mAmbientTemp, 1)} °C"
        f" · pista {_f(si.mTrackTemp, 1)} °C · bagnato medio/min/max = {_f(si.mAvgPathWetness)}/"
        f"{_f(si.mMinPathWetness)}/{_f(si.mMaxPathWetness)} · grip = {si.mTrackGripLevel}")
    say(f"  veicoli: scoring mNumVehicles = {si.mNumVehicles} · telemetria activeVehicles = {last.active_vehicles}")
    say(f"  giocatore: playerHasVehicle = {last.player_has_vehicle} · playerVehicleIdx = {last.header_telem_index}"
        f" · indice telemetria usato = {last.telem_index} · indice scoring (mIsPlayer) = {last.scoring_index}"
        f" · mID diversi tra i due indici: {reader.id_mismatches} volte")
    if t is not None:
        say(f"  auto: mVehicleName = '{L.cstr(t.mVehicleName)}' · mVehicleModel = '{L.cstr(t.mVehicleModel)}'"
            f" · classe (enum) = {t.mVehicleClass}")
        say(f"  mescole: '{L.cstr(t.mFrontTireCompoundName)}' / '{L.cstr(t.mRearTireCompoundName)}'")
    if v is not None:
        say(f"  classe (mVehicleClass) = '{L.cstr(v.mVehicleClass)}' · giri completati = {v.mTotalLaps}"
            f" · ultimo giro = {_f(v.mLastLapTime, 3)} s · miglior giro = {_f(v.mBestLapTime, 3)} s")

    say("\n[6] 10 campioni di telemetria (giocatore)")
    say("  t[s]      giro  lapdist[m]  x        y       z         vel(x,y,z)[m/s]         acc(x,y,z)[m/s²]        "
        "gas  freno frizione sterzo marcia  rpm    yaw[rad/s] settore inval")
    picks = tel_rows if len(tel_rows) <= 10 else [tel_rows[round(i * (len(tel_rows) - 1) / 9)] for i in range(10)]
    for r in picks:
        tt, vv = r.snap.telem, r.snap.vehicle
        lapdist = vv.mLapDist if vv is not None else float("nan")
        say(f"  {tt.mElapsedTime:9.3f} {tt.mLapNumber:4d} {lapdist:10.1f} {tt.mPos.x:8.1f} {tt.mPos.y:7.1f} {tt.mPos.z:8.1f}"
            f"  ({tt.mLocalVel.x:6.1f},{tt.mLocalVel.y:5.1f},{tt.mLocalVel.z:6.1f})"
            f"  ({tt.mLocalAccel.x:6.1f},{tt.mLocalAccel.y:5.1f},{tt.mLocalAccel.z:6.1f})"
            f"  {tt.mUnfilteredThrottle:4.2f} {tt.mUnfilteredBrake:5.2f} {tt.mUnfilteredClutch:5.2f}"
            f" {tt.mUnfilteredSteering:6.2f} {tt.mGear:5d} {tt.mEngineRPM:6.0f} {tt.mLocalRot.y:8.3f}"
            f" {tt.mCurrentSector:8d} {bool(tt.mLapInvalidated)!s:>5}")

    say("\n[7] Controlli di plausibilità e convenzioni (domande Q4, Q8)")
    tels = [r.snap.telem for r in tel_rows]
    checks = [
        ("gas in [0,1]", all(0 <= x.mUnfilteredThrottle <= 1 for x in tels)),
        ("freno in [0,1]", all(0 <= x.mUnfilteredBrake <= 1 for x in tels)),
        ("sterzo in [-1,1]", all(-1 <= x.mUnfilteredSteering <= 1 for x in tels)),
        ("marcia in [-1,10]", all(-1 <= x.mGear <= 10 for x in tels)),
        ("rpm in [0,25000]", all(0 <= x.mEngineRPM <= 25000 for x in tels)),
        ("velocità < 120 m/s", all(math.hypot(x.mLocalVel.x, x.mLocalVel.y, x.mLocalVel.z) < 120 for x in tels)),
        # in the pit lane before the line the lap distance is negative: normal (mInPits / sector sign bit)
        ("lapdist in [0, lunghezza] (fuori dalla corsia box)",
         all(r.snap.vehicle is None or r.snap.vehicle.mInPits or r.snap.telem.mCurrentSector < 0
             or -1 <= r.snap.vehicle.mLapDist <= si.mLapDist + 1 for r in tel_rows)),
    ]
    for name, good in checks:
        say(f"  {'OK       ' if good else 'ANOMALIA '} {name}")
    moving = [(a, b) for a, b in zip(tel_rows, tel_rows[1:])
              if math.hypot(b.snap.telem.mLocalVel.x, b.snap.telem.mLocalVel.y, b.snap.telem.mLocalVel.z) > 10
              and b.snap.telem.mElapsedTime > a.snap.telem.mElapsedTime]
    if moving:
        ratios, axes = [], {"x": [], "y": [], "z": []}
        for a, b in moving:
            ta, tb = a.snap.telem, b.snap.telem
            dt = tb.mElapsedTime - ta.mElapsedTime
            world = math.dist((ta.mPos.x, ta.mPos.y, ta.mPos.z), (tb.mPos.x, tb.mPos.y, tb.mPos.z)) / dt
            speed = math.hypot(tb.mLocalVel.x, tb.mLocalVel.y, tb.mLocalVel.z)
            ratios.append(world / speed)
            for ax in "xyz":
                axes[ax].append(getattr(tb.mLocalVel, ax))
        dom = max("xyz", key=lambda ax: statistics.fmean(abs(x) for x in axes[ax]))
        sign = "+" if statistics.fmean(axes[dom]) > 0 else "-"
        say(f"  spostamento/velocità (deve essere ≈ 1.00): {_f(statistics.median(ratios))}")
        say(f"  asse longitudinale di mLocalVel: {dom}, segno andando avanti: {sign}")
        braking = [r.snap.telem for r in tel_rows if r.snap.telem.mUnfilteredBrake > 0.3]
        if braking:
            means = {ax: statistics.fmean(getattr(x.mLocalAccel, ax) for x in braking) for ax in "xyz"}
            say(f"  mLocalAccel medio in frenata (freno > 30%): x={_f(means['x'])} y={_f(means['y'])} z={_f(means['z'])}")
        else:
            say("  nessuna frenata decisa nel campione: per Q4 rilancia frenando forte durante il campionamento")
    else:
        say("  auto ferma: per le convenzioni (Q4) rilancia mentre guidi")
    say(f"  mLapInvalidated visto: {sorted({bool(x.mLapInvalidated) for x in tels})}"
        f" · mCountLapFlag visti: {sorted({r.snap.vehicle.mCountLapFlag for r in tel_rows if r.snap.vehicle})}"
        f" · mInPits visti: {sorted({bool(r.snap.vehicle.mInPits) for r in tel_rows if r.snap.vehicle})}")
    if dump_path is not None:
        say(f"\nDump (senza nomi, Steam ID, server e percorsi): {dump_path}")
    res.ok = not problems and len(tel_rows) > 0 and all(good for _, good in checks)
    say(f"\nEsito: {'OK' if res.ok else 'DA VERIFICARE'}")
    return res
