"""Test double: a bytearray laid out exactly like LMU_Data, filled from synthetic events."""

from __future__ import annotations

from typing import Callable

from coach_lmu.sources import lmu_layout as L
from coach_lmu.sources.base import ScoringSample, SessionInfo, TelemetrySample

PLAYER_ID = 7
AI_ID = 3
PLAYER_TELEM_IDX = 1
PLAYER_SCORING_IDX = 2


class FakeView:
    def __init__(self, buf: bytearray, on_read: Callable[[int, int], None] | None = None) -> None:
        self.buf = buf
        self.size = len(buf)
        self.on_read = on_read
        self.closed = False
        self.reads = 0

    def read(self, offset: int, size: int) -> bytes:
        self.reads += 1
        if self.on_read:
            self.on_read(offset, size)
        return bytes(self.buf[offset:offset + size])

    def close(self) -> None:
        self.closed = True


class FakeLmu:
    def __init__(self, game_version: int = 1234) -> None:
        self.buf = bytearray(L.LAYOUT_SIZE)
        self.obj = L.SharedMemoryObjectOut.from_buffer(self.buf)
        self.obj.generic.gameVersion = game_version
        self.set_events()
        tel = self.obj.telemetry
        tel.activeVehicles = 2
        tel.playerVehicleIdx = PLAYER_TELEM_IDX
        tel.playerHasVehicle = True
        tel.telemInfo[0].mID = AI_ID
        tel.telemInfo[PLAYER_TELEM_IDX].mID = PLAYER_ID
        sc = self.obj.scoring
        sc.scoringInfo.mNumVehicles = 3
        sc.vehScoringInfo[0].mID = AI_ID
        sc.vehScoringInfo[1].mID = 11
        sc.vehScoringInfo[PLAYER_SCORING_IDX].mID = PLAYER_ID
        sc.vehScoringInfo[PLAYER_SCORING_IDX].mIsPlayer = True

    def set_events(self, *names: str) -> None:
        """generic.events is a queue of SharedMemoryEvent values padded with SME_MAX."""
        values = [L.SME_NAMES.index(n) for n in names] + [L.SME_MAX] * (L.SME_MAX - len(names))
        for i, v in enumerate(values):
            self.obj.generic.events[i] = v

    @property
    def player_telem(self) -> L.TelemInfoV01:
        return self.obj.telemetry.telemInfo[self.obj.telemetry.playerVehicleIdx]

    _t = property(lambda self: self.player_telem)
    _v = property(lambda self: self.obj.scoring.vehScoringInfo[PLAYER_SCORING_IDX])

    def as_rival(self) -> "RivalWriter":
        return RivalWriter(self)

    def view(self, **kw) -> FakeView:
        return FakeView(self.buf, **kw)

    def write_session(self, info: SessionInfo) -> None:
        si = self.obj.scoring.scoringInfo
        si.mTrackName = info.track_name.encode()
        si.mLapDist = info.track_length
        si.mSession = info.session
        si.mAmbientTemp = info.ambient_temp
        si.mTrackTemp = info.track_temp
        si.mRaining = info.raining
        si.mAvgPathWetness = info.avg_path_wetness
        t = self.player_telem
        t.mVehicleName = info.vehicle_name.encode()
        t.mVehicleModel = info.vehicle_model.encode()
        t.mFrontTireCompoundName = info.front_compound.encode()
        t.mRearTireCompoundName = info.rear_compound.encode()
        v = self.obj.scoring.vehScoringInfo[PLAYER_SCORING_IDX]
        v.mVehicleName = info.vehicle_name.encode()
        v.mVehicleClass = info.vehicle_class.encode()

    def write_telemetry(self, s: TelemetrySample) -> None:
        t = self._t
        t.mElapsedTime = s.elapsed_time
        t.mLapNumber = s.lap_number
        t.mPos.x, t.mPos.y, t.mPos.z = s.pos_x, s.pos_y, s.pos_z
        t.mLocalVel.x, t.mLocalVel.y, t.mLocalVel.z = s.vel_x, s.vel_y, s.vel_z
        t.mLocalAccel.x, t.mLocalAccel.y, t.mLocalAccel.z = s.accel_x, s.accel_y, s.accel_z
        t.mLocalRot.y = s.yaw_rate
        t.mUnfilteredThrottle = s.throttle
        t.mUnfilteredBrake = s.brake
        t.mUnfilteredClutch = s.clutch
        t.mUnfilteredSteering = s.steering
        t.mGear = s.gear
        t.mEngineRPM = s.rpm
        t.mCurrentSector = s.current_sector
        t.mLapInvalidated = s.lap_invalidated
        self.set_events("SME_UPDATE_TELEMETRY")

    def write_scoring(self, s: ScoringSample) -> None:
        si = self.obj.scoring.scoringInfo
        si.mCurrentET = s.current_et
        si.mLapDist = s.track_length
        si.mSession = s.session
        si.mGamePhase = s.game_phase
        si.mRaining = s.raining
        si.mAvgPathWetness = s.avg_path_wetness
        v = self._v
        v.mLapDist = s.lap_dist
        v.mTotalLaps = s.total_laps
        v.mSector = s.sector
        v.mInPits = s.in_pits
        v.mPitState = s.pit_state
        v.mInGarageStall = s.in_garage
        v.mCountLapFlag = s.count_lap_flag
        v.mLastLapTime = s.last_lap_time
        v.mLastSector1 = s.last_sector1
        v.mLastSector2 = s.last_sector2
        v.mBestLapTime = s.best_lap_time
        v.mLapStartET = s.lap_start_et
        self.set_events("SME_UPDATE_SCORING")


class RivalWriter(FakeLmu):
    """Writes telemetry and scoring into the other car's rows of an existing FakeLmu."""

    def __init__(self, game: FakeLmu) -> None:
        self.obj = game.obj

    _t = property(lambda self: self.obj.telemetry.telemInfo[0])
    _v = property(lambda self: self.obj.scoring.vehScoringInfo[0])
