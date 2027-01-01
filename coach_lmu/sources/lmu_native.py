"""LmuNativeSource: live telemetry from LMU's built-in LMU_Data shared memory.

Read-only (ADR-0001, ADR-0003). The Win32 specifics live in win32_shm; this
class only needs a view opener and an optional frame-waiter opener, so it is
fully testable on any OS with a fake mapping.
"""

from __future__ import annotations

import time
from typing import Callable

from coach_lmu.sources import lmu_layout as L
from coach_lmu.sources.base import (
    CarState, Compound, Event, FuelSample, RaceCar, RaceFrame, RivalFrame, ScoringSample, SessionInfo, SourceState, TelemetrySample, TelemetrySource,
    TrackState,
)
from coach_lmu.sources.lmu_reader import FrameWaiter, LayoutMismatch, LmuReader, MappedView, Snapshot


def _default_view_opener() -> MappedView:
    from coach_lmu.sources.win32_shm import Win32MappedView
    return Win32MappedView(L.MAPPING_NAME)


def _default_waiter_opener() -> FrameWaiter:
    from coach_lmu.sources.win32_shm import Win32FrameWaiter
    return Win32FrameWaiter(L.HOLD_EVENT_NAME, L.DATA_EVENT_NAME)


def telemetry_from(t: L.TelemInfoV01, host_ns: int) -> TelemetrySample:
    return TelemetrySample(
        elapsed_time=t.mElapsedTime,
        lap_number=t.mLapNumber,
        pos_x=t.mPos.x, pos_y=t.mPos.y, pos_z=t.mPos.z,
        vel_x=t.mLocalVel.x, vel_y=t.mLocalVel.y, vel_z=t.mLocalVel.z,
        accel_x=t.mLocalAccel.x, accel_y=t.mLocalAccel.y, accel_z=t.mLocalAccel.z,
        yaw_rate=t.mLocalRot.y,
        throttle=t.mUnfilteredThrottle,
        brake=t.mUnfilteredBrake,
        clutch=t.mUnfilteredClutch,
        steering=t.mUnfilteredSteering,
        gear=t.mGear,
        rpm=t.mEngineRPM,
        current_sector=t.mCurrentSector,
        lap_invalidated=bool(t.mLapInvalidated),
        host_ns=host_ns,
    )


def scoring_from(si: L.ScoringInfoV01, v: L.VehicleScoringInfoV01, host_ns: int) -> ScoringSample:
    return ScoringSample(
        current_et=si.mCurrentET,
        lap_dist=v.mLapDist,
        track_length=si.mLapDist,
        total_laps=v.mTotalLaps,
        sector=v.mSector,
        in_pits=bool(v.mInPits),
        pit_state=v.mPitState,
        in_garage=bool(v.mInGarageStall),
        count_lap_flag=v.mCountLapFlag,
        last_lap_time=v.mLastLapTime,
        last_sector1=v.mLastSector1,
        last_sector2=v.mLastSector2,
        best_lap_time=v.mBestLapTime,
        lap_start_et=v.mLapStartET,
        session=si.mSession,
        game_phase=si.mGamePhase,
        raining=si.mRaining,
        avg_path_wetness=si.mAvgPathWetness,
        host_ns=host_ns,
    )


def track_from(si: L.ScoringInfoV01) -> TrackState:
    return TrackState(int(si.mTrackGripLevel) if si.mTrackGripLevel <= 4 else None, round(si.mTrackTemp, 2),
                      round(si.mAmbientTemp, 2), round(si.mRaining, 3), round(si.mAvgPathWetness, 3),
                      round(si.mMinPathWetness, 3), round(si.mMaxPathWetness, 3))


def track_moved(a: TrackState | None, b: TrackState) -> bool:
    """Enough to be worth a record: the values drift a little at every update."""
    return (a is None or a.grip != b.grip or max(abs(a.track_temp - b.track_temp), abs(a.ambient_temp - b.ambient_temp)) >= 0.2
            or max(abs(getattr(a, k) - getattr(b, k)) for k in ("raining", "wetness", "wetness_min", "wetness_max")) >= 0.01)


def car_state_from(t: L.TelemInfoV01) -> CarState:
    wheels: list[float] = []
    for w in t.mWheels:
        wheels += [*w.mTemperature, *w.mTireInnerLayerTemperature, w.mTireCarcassTemperature, w.mOptimalTemp,
                   w.mPressure, w.mWear, w.mBrakeTemp, w.mRideHeight, w.mSuspensionDeflection, w.mTireLoad,
                   w.mLateralPatchVel, w.mCamber]
    car = (t.mFrontRideHeight, t.mRearRideHeight, t.mFrontDownforce, t.mRearDownforce, t.mRearBrakeBias, t.mFuel,
           t.mVirtualEnergy, t.mABSActive, t.mTCActive, t.mABS, t.mTC, t.mFrontAntiSway, t.mRearAntiSway)
    return CarState(t.mElapsedTime, tuple(float(v) for v in car), tuple(wheels))


_NO_LAP_LIMIT = 999_999          # the game writes a huge number when a race is by time only


def race_from(si: L.ScoringInfoV01, t: L.TelemInfoV01, me: L.VehicleScoringInfoV01,
              rows: list[L.VehicleScoringInfoV01]) -> RaceFrame:
    cars = []
    for v in rows:
        dx, dy, dz = v.mPos.x - me.mPos.x, v.mPos.y - me.mPos.y, v.mPos.z - me.mPos.z
        # world -> player's frame (the columns of mOri): local +x is the car's left, +z its rear
        o = me.mOri
        local = [o[0].x * dx + o[1].x * dy + o[2].x * dz, 0.0, o[0].z * dx + o[1].z * dy + o[2].z * dz]
        lv = v.mLocalVel
        cars.append(RaceCar(v.mID, bool(v.mIsPlayer), L.cstr(v.mVehicleClass), v.mPlace, v.mTotalLaps, v.mLapDist,
                            (lv.x ** 2 + lv.y ** 2 + lv.z ** 2) ** 0.5, v.mLastLapTime, v.mBestLapTime,
                            bool(v.mInPits), v.mTimeBehindLeader, v.mLapsBehindLeader, -local[2], local[0], v.mNumPitstops))
    return RaceFrame(si.mCurrentET, max(0.0, si.mEndET - si.mCurrentET) if si.mEndET >= 1 else None,
                     si.mMaxLaps if 0 < si.mMaxLaps < _NO_LAP_LIMIT else None, si.mSession, si.mGamePhase, si.mLapDist,
                     t.mFuel, t.mFuelCapacity, t.mVirtualEnergy, tuple(cars))


def session_from(snap: Snapshot, host_ns: int) -> SessionInfo:
    si, v, t = snap.scoring_info, snap.vehicle, snap.telem
    return SessionInfo(
        source="lmu",
        track_name=L.cstr(si.mTrackName),
        track_length=si.mLapDist,
        vehicle_name=L.cstr(t.mVehicleName) if t is not None else (L.cstr(v.mVehicleName) if v else ""),
        vehicle_model=L.cstr(t.mVehicleModel) if t is not None else "",
        vehicle_class=L.cstr(v.mVehicleClass) if v is not None else "",
        session=si.mSession,
        front_compound=L.cstr(t.mFrontTireCompoundName) if t is not None else "",
        rear_compound=L.cstr(t.mRearTireCompoundName) if t is not None else "",
        ambient_temp=si.mAmbientTemp,
        track_temp=si.mTrackTemp,
        raining=si.mRaining,
        avg_path_wetness=si.mAvgPathWetness,
        game_version=snap.game_version,
        host_ns=host_ns,
    )


class LmuNativeSource(TelemetrySource):
    """Never ends by itself: reconnects until closed (Ctrl+C / app exit).

    ``read()`` waits at most ``frame_wait_s`` for LMU's frame event, so it
    returns promptly (bounded wait).
    """

    name = "lmu"

    def __init__(
        self,
        stale_timeout_s: float = 2.0,
        reconnect_interval_s: float = 2.0,
        max_retries: int = 5,
        frame_wait_s: float = 0.005,
        open_view: Callable[[], MappedView] = _default_view_opener,
        open_waiter: Callable[[], FrameWaiter] | None = _default_waiter_opener,
        monotonic: Callable[[], float] = time.monotonic,
        clock_ns: Callable[[], int] = time.perf_counter_ns,
        rival_max_cars: int = 0,
        rival_hz: float = 50.0,
        car_state_hz: float = 0.0,
        race: bool = False,
    ) -> None:
        super().__init__()
        self.stale_timeout_s = stale_timeout_s
        self.reconnect_interval_s = reconnect_interval_s
        self.max_retries = max_retries
        self.frame_wait_s = frame_wait_s
        self._open_view = open_view
        self._open_waiter = open_waiter
        self._monotonic = monotonic
        self._clock_ns = clock_ns
        self.view: MappedView | None = None
        self.waiter: FrameWaiter | None = None
        self.reader: LmuReader | None = None
        self._last_attempt = -1e9
        self._last_check = 0.0
        self._last_new_sample = 0.0
        self._last_et: float | None = None
        self._last_scoring_et: float | None = None
        self._session_key: tuple | None = None
        self._announced = True                  # the SessionInfo of ``_session_key`` has left with its events
        self._last_message = ""
        self.rival_max_cars, self.rival_period = rival_max_cars, 1.0 / rival_hz
        self._rivals: list[tuple[int, int, int]] = []
        self._last_rival_et = -1e9
        self._last_fuel: float | None = None
        self._last_track: TrackState | None = None
        self._last_compound = ("", "")
        self.car_state_hz = car_state_hz
        self.race = race
        self._last_state_et = -1e9

    # -- connection ---------------------------------------------------------------
    def open(self) -> None:
        self.state = SourceState.CONNECTING

    def _release(self) -> None:
        for obj in (self.waiter, self.view):
            if obj is not None:
                try:
                    obj.close()
                except OSError:
                    pass
        self.view = self.waiter = self.reader = None

    def _try_connect(self, now: float, out: list[Event]) -> None:
        self._last_attempt = now
        try:
            view = self._open_view()
        except OSError as exc:
            msg = ("LMU_Data non trovato: LMU è chiuso oppure l'opzione 'Enable Plugins' è disattivata"
                   f" ({exc})")
            if msg != self._last_message or self.state != SourceState.CONNECTING:
                out.append(self._status(SourceState.CONNECTING, msg, self._clock_ns()))
                self._last_message = msg
            return
        try:
            reader = LmuReader(view, self.max_retries)
        except LayoutMismatch as exc:
            view.close()
            out.append(self._status(SourceState.ERROR, f"layout di LMU_Data inatteso: {exc}", self._clock_ns()))
            return
        waiter = None
        if self._open_waiter is not None:
            try:
                waiter = self._open_waiter()
            except OSError:
                waiter = None
        self.view, self.reader, self.waiter = view, reader, waiter
        self._last_new_sample = now
        self._last_check = now
        self._last_message = ""
        mode = "eventi di frame" if waiter else "polling"
        out.append(self._status(SourceState.CONNECTED, f"LMU_Data aperto in sola lettura ({mode})", self._clock_ns()))

    # -- reading -------------------------------------------------------------------
    def read(self) -> list[Event]:
        out: list[Event] = []
        if self.finished:
            return out
        now = self._monotonic()
        if self.reader is None:
            if now - self._last_attempt >= self.reconnect_interval_s:
                self._try_connect(now, out)
            return out
        if self.waiter is not None:
            self.waiter.wait(self.frame_wait_s)
        host_ns = self._clock_ns()
        snap = self.reader.snapshot(host_ns)
        got_sample = False
        if snap is not None:
            if not self._announced:             # the read that had it failed: say it again
                self._session_key = None
            got_sample = self._emit(snap, host_ns, out)
            self._announced = True
        if got_sample:
            self._last_new_sample = now
            if self.state == SourceState.STALE:
                out.insert(0, self._status(SourceState.CONNECTED, "dati di nuovo in arrivo", host_ns))
        elif self.state == SourceState.CONNECTED and now - self._last_new_sample > self.stale_timeout_s:
            if snap is not None and L.event_names(snap.events)[-1:] in (["SME_UNINIT_APPLICATION"], ["SME_SHUTDOWN"]):
                reason = "LMU si è chiuso (il buffer resta aperto da un altro programma, es. TinyPedal)"
            elif snap is not None and not snap.player_has_vehicle:
                reason = "nessuna auto del giocatore in pista"
            else:
                reason = "LMU non aggiorna più i dati (pausa, menu o gioco chiuso)"
            out.append(self._status(SourceState.STALE, reason, host_ns))
            self._last_check = now
        elif self.state == SourceState.STALE and now - self._last_check >= self.reconnect_interval_s:
            # Our open handle keeps the mapping alive after the game exits:
            # release and reopen to find out whether LMU is still running.
            self._last_check = now
            self._release()
            probe: list[Event] = []
            self._try_connect(now, probe)
            if self.reader is None:
                out.append(self._status(SourceState.DISCONNECTED, "LMU chiuso: attendo che si riavvii", host_ns))
                self.state = SourceState.CONNECTING
                self._last_message = ""
            else:
                self.state = SourceState.STALE     # still open but idle; no duplicate CONNECTED
        return out

    def _emit(self, snap: Snapshot, host_ns: int, out: list[Event]) -> bool:
        t, v, si = snap.telem, snap.vehicle, snap.scoring_info
        restarted = t is not None and self._last_et is not None and t.mElapsedTime < self._last_et - 0.5
        key = (L.cstr(si.mTrackName), si.mSession,
               L.cstr(t.mVehicleName) if t is not None else (L.cstr(v.mVehicleName) if v else ""))
        if (t is not None or v is not None) and (key != self._session_key or restarted):
            self._session_key, self._announced = key, False
            self._last_et = None
            self._last_scoring_et = None
            self._rivals, self._last_rival_et, self._last_fuel = [], -1e9, None
            self._last_state_et, self._last_track = -1e9, None
            info = session_from(snap, host_ns)
            self._last_compound = info.front_compound, info.rear_compound
            out.append(info)
        new_sample = False
        if t is not None and snap.player_has_vehicle and t.mElapsedTime != self._last_et:
            self._last_et = t.mElapsedTime
            out.append(telemetry_from(t, host_ns))
            new_sample = True
            if self.car_state_hz > 0 and t.mElapsedTime - self._last_state_et >= 1.0 / self.car_state_hz - 1e-3:
                self._last_state_et = t.mElapsedTime
                out.append(car_state_from(t))
        if new_sample:
            fitted = L.cstr(t.mFrontTireCompoundName), L.cstr(t.mRearTireCompoundName)
            if fitted[0] and fitted != self._last_compound:
                self._last_compound = fitted
                out.append(Compound(*fitted))
        new_scoring = v is not None and si.mCurrentET != self._last_scoring_et
        if new_scoring:
            self._last_scoring_et = si.mCurrentET
            track = track_from(si)
            if track_moved(self._last_track, track):
                self._last_track = track
                out.append(track)
            out.append(scoring_from(si, v, host_ns))
        if self.race and new_scoring and t is not None:
            rows = self.reader.field()
            if rows:
                out.append(race_from(si, t, v, rows))
        if self.rival_max_cars > 0 and t is not None:
            if new_scoring and t.mFuelCapacity > 0 and 0.0 <= t.mFuel <= t.mFuelCapacity:
                fuel = t.mFuel / t.mFuelCapacity
                if self._last_fuel is None or abs(fuel - self._last_fuel) >= 0.005:
                    self._last_fuel = fuel
                    out.append(FuelSample(round(fuel, 4)))
            self._emit_rivals(t, si, new_sample, new_scoring, host_ns, out)
        return new_sample

    def _emit_rivals(self, t: L.TelemInfoV01, si: L.ScoringInfoV01, new_sample: bool, new_scoring: bool,
                     host_ns: int, out: list[Event]) -> None:
        """The other cars of the player's model: telemetry at ``rival_hz``, scoring at every update."""
        model = t.mVehicleModel
        if new_scoring:
            self._rivals = self.reader.rivals(model, t.mID, self.rival_max_cars) if model else []
        due = new_sample and t.mElapsedTime - self._last_rival_et >= self.rival_period - 1e-3
        if due:
            self._last_rival_et = t.mElapsedTime
        if not (due or new_scoring):
            return
        name = L.cstr(model)
        for car, ti, vi in self._rivals:
            row = self.reader.telem_row(ti, car)
            score = self.reader.scoring_row(vi, car) if new_scoring else None
            if row is None and score is None:
                continue
            out.append(RivalFrame(car, name, L.cstr(row.mFrontTireCompoundName) if row is not None else "",
                                  telemetry_from(row, host_ns) if row is not None and due else None,
                                  scoring_from(si, score, host_ns) if score is not None else None,
                                  # 0 is what the game writes in practice sessions: "not published", not "empty"
                                  score.mFuelFraction / 255 if score is not None and score.mFuelFraction else None))

    def close(self) -> None:
        self._release()
        if not self.finished:
            self.state = SourceState.DISCONNECTED
