"""ctypes layout of LMU's built-in ``LMU_Data`` shared memory (read-only use).

Sources (ADR-0002, docs/TELEMETRY_FIELDS.md):
- Containers (SharedMemoryObjectOut & co., event names, 104 slots, alignment):
  official ``SharedMemoryInterface.hpp`` (c) 2025 Studio 397, read from the
  user's installation. Not redistributed here.
- rF2-derived records (TelemInfoV01, VehicleScoringInfoV01, ScoringInfoV01,
  TelemWheelV01, ApplicationStateV01, ``#pragma pack(4)``): transcribed from
  two independent mappings of S397's ``InternalsPlugin.hpp`` that agree byte
  for byte: TinyPedal/pyLMUSharedMemory @8d6d46e (MIT) and
  Swizzjack/lmu-pitwall @a171b80. To be re-checked against the official
  ``InternalsPlugin.hpp`` (open question Q1).

Inner rF2 records are packed to 4 bytes; the SharedMemoryInterface containers
use natural alignment (``size_t scoringStreamSize`` sits after 4 bytes of
padding). Explicit-width types are used throughout so offsets are identical on
Linux (tests) and Windows x64 (``long`` is 4 bytes there: c_int32).
"""

from __future__ import annotations

import ctypes as C

MAPPING_NAME = "LMU_Data"
HOLD_EVENT_NAME = "LMU_Data_HoldEvent"
DATA_EVENT_NAME = "LMU_Data_DataEvent"
MAX_MAPPED_VEHICLES = 104
MAX_PATH = 260

# SharedMemoryEvent enum order (SharedMemoryInterface.hpp)
SME_NAMES = (
    "SME_ENTER", "SME_EXIT", "SME_STARTUP", "SME_SHUTDOWN", "SME_LOAD", "SME_UNLOAD",
    "SME_START_SESSION", "SME_END_SESSION", "SME_ENTER_REALTIME", "SME_EXIT_REALTIME",
    "SME_UPDATE_SCORING", "SME_UPDATE_TELEMETRY", "SME_INIT_APPLICATION",
    "SME_UNINIT_APPLICATION", "SME_SET_ENVIRONMENT", "SME_FFB",
)
SME_MAX = len(SME_NAMES)
SME_UPDATE_SCORING = SME_NAMES.index("SME_UPDATE_SCORING")
SME_UPDATE_TELEMETRY = SME_NAMES.index("SME_UPDATE_TELEMETRY")
SME_UNINIT_APPLICATION = SME_NAMES.index("SME_UNINIT_APPLICATION")
SME_SHUTDOWN = SME_NAMES.index("SME_SHUTDOWN")


def event_names(events) -> list[str]:
    """Decode ``generic.events``.

    The header calls it a "queue of events": each slot holds a
    SharedMemoryEvent value; unused slots hold SME_MAX (16). Observed on the
    user's PC with LMU closed: [13, 16, 16, ...] = [SME_UNINIT_APPLICATION].
    """
    return [SME_NAMES[e] if 0 <= e < SME_MAX else f"?{e}" for e in events if e != SME_MAX]

d, f, i32, u32, i16, u16, i8, u8, b, ch, u64 = (
    C.c_double, C.c_float, C.c_int32, C.c_uint32, C.c_int16, C.c_uint16,
    C.c_int8, C.c_uint8, C.c_bool, C.c_char, C.c_uint64,
)


class Vect3(C.Structure):          # TelemVect3
    _pack_ = 4
    _fields_ = [("x", d), ("y", d), ("z", d)]


class TelemWheelV01(C.Structure):
    _pack_ = 4
    _fields_ = [
        ("mSuspensionDeflection", d), ("mRideHeight", d), ("mSuspForce", d),
        ("mBrakeTemp", d), ("mBrakePressure", d), ("mRotation", d),
        ("mLateralPatchVel", d), ("mLongitudinalPatchVel", d),
        ("mLateralGroundVel", d), ("mLongitudinalGroundVel", d), ("mCamber", d),
        ("mLateralForce", d), ("mLongitudinalForce", d), ("mTireLoad", d),
        ("mGripFract", d), ("mPressure", d), ("mTemperature", d * 3), ("mWear", d),
        ("mTerrainName", ch * 16), ("mSurfaceType", u8), ("mFlat", b), ("mDetached", b),
        ("mStaticUndeflectedRadius", u8), ("mVerticalTireDeflection", d),
        ("mWheelYLocation", d), ("mToe", d), ("mTireCarcassTemperature", d),
        ("mTireInnerLayerTemperature", d * 3), ("mOptimalTemp", f),
        ("mCompoundIndex", u8), ("mCompoundType", u8), ("mExpansion", u8 * 18),
    ]


class TelemInfoV01(C.Structure):
    _pack_ = 4
    _fields_ = [
        ("mID", i32), ("mDeltaTime", d), ("mElapsedTime", d), ("mLapNumber", i32),
        ("mLapStartET", d), ("mVehicleName", ch * 64), ("mTrackName", ch * 64),
        ("mPos", Vect3), ("mLocalVel", Vect3), ("mLocalAccel", Vect3), ("mOri", Vect3 * 3),
        ("mLocalRot", Vect3), ("mLocalRotAccel", Vect3),
        ("mGear", i32), ("mEngineRPM", d), ("mEngineWaterTemp", d), ("mEngineOilTemp", d),
        ("mClutchRPM", d),
        ("mUnfilteredThrottle", d), ("mUnfilteredBrake", d), ("mUnfilteredSteering", d),
        ("mUnfilteredClutch", d),
        ("mFilteredThrottle", d), ("mFilteredBrake", d), ("mFilteredSteering", d),
        ("mFilteredClutch", d),
        ("mSteeringShaftTorque", d), ("mFront3rdDeflection", d), ("mRear3rdDeflection", d),
        ("mFrontWingHeight", d), ("mFrontRideHeight", d), ("mRearRideHeight", d),
        ("mDrag", d), ("mFrontDownforce", d), ("mRearDownforce", d),
        ("mFuel", d), ("mEngineMaxRPM", d), ("mScheduledStops", u8), ("mOverheating", b),
        ("mDetached", b), ("mHeadlights", b), ("mDentSeverity", u8 * 8),
        ("mLastImpactET", d), ("mLastImpactMagnitude", d), ("mLastImpactPos", Vect3),
        ("mEngineTorque", d), ("mCurrentSector", i32), ("mSpeedLimiter", u8),
        ("mMaxGears", u8), ("mFrontTireCompoundIndex", u8), ("mRearTireCompoundIndex", u8),
        ("mFuelCapacity", d), ("mFrontFlapActivated", u8), ("mRearFlapActivated", u8),
        ("mRearFlapLegalStatus", u8), ("mIgnitionStarter", u8),
        ("mFrontTireCompoundName", ch * 18), ("mRearTireCompoundName", ch * 18),
        ("mSpeedLimiterAvailable", u8), ("mAntiStallActivated", u8), ("mUnused", u8 * 2),
        ("mVisualSteeringWheelRange", f), ("mRearBrakeBias", d), ("mTurboBoostPressure", d),
        ("mPhysicsToGraphicsOffset", f * 3), ("mPhysicalSteeringWheelRange", f),
        ("mDeltaBest", d), ("mBatteryChargeFraction", d),
        ("mElectricBoostMotorTorque", d), ("mElectricBoostMotorRPM", d),
        ("mElectricBoostMotorTemperature", d), ("mElectricBoostWaterTemperature", d),
        ("mElectricBoostMotorState", u8),
        ("mLapInvalidated", b), ("mABSActive", b), ("mTCActive", b), ("mSpeedLimiterActive", b),
        ("mWiperState", u8), ("mTC", u8), ("mTCMax", u8), ("mTCSlip", u8), ("mTCSlipMax", u8),
        ("mTCCut", u8), ("mTCCutMax", u8), ("mABS", u8), ("mABSMax", u8), ("mMotorMap", u8),
        ("mMotorMapMax", u8), ("mMigration", u8), ("mMigrationMax", u8),
        ("mFrontAntiSway", u8), ("mFrontAntiSwayMax", u8), ("mRearAntiSway", u8),
        ("mRearAntiSwayMax", u8), ("mLiftAndCoastProgress", u8), ("mTrackLimitsSteps", u8),
        ("mRegen", f), ("mStateOfCharge", f), ("mVirtualEnergy", f),
        ("mTimeGapCarAhead", f), ("mTimeGapCarBehind", f), ("mTimeGapPlaceAhead", f),
        ("mTimeGapPlaceBehind", f), ("mVehicleModel", ch * 30), ("mVehicleClass", u8),
        ("mVehicleChampionship", u8), ("mExpansion", u8 * 20), ("mWheels", TelemWheelV01 * 4),
    ]


class VehicleScoringInfoV01(C.Structure):
    _pack_ = 4
    _fields_ = [
        ("mID", i32), ("mDriverName", ch * 32), ("mVehicleName", ch * 64),
        ("mTotalLaps", i16), ("mSector", i8), ("mFinishStatus", i8), ("mLapDist", d),
        ("mPathLateral", d), ("mTrackEdge", d), ("mBestSector1", d), ("mBestSector2", d),
        ("mBestLapTime", d), ("mLastSector1", d), ("mLastSector2", d), ("mLastLapTime", d),
        ("mCurSector1", d), ("mCurSector2", d), ("mNumPitstops", i16), ("mNumPenalties", i16),
        ("mIsPlayer", b), ("mControl", i8), ("mInPits", b), ("mPlace", u8),
        ("mVehicleClass", ch * 32), ("mTimeBehindNext", d), ("mLapsBehindNext", i32),
        ("mTimeBehindLeader", d), ("mLapsBehindLeader", i32), ("mLapStartET", d),
        ("mPos", Vect3), ("mLocalVel", Vect3), ("mLocalAccel", Vect3), ("mOri", Vect3 * 3),
        ("mLocalRot", Vect3), ("mLocalRotAccel", Vect3), ("mHeadlights", u8),
        ("mPitState", u8), ("mServerScored", u8), ("mIndividualPhase", u8),
        ("mQualification", i32), ("mTimeIntoLap", d), ("mEstimatedLapTime", d),
        ("mPitGroup", ch * 24), ("mFlag", u8), ("mUnderYellow", b), ("mCountLapFlag", u8),
        ("mInGarageStall", b), ("mUpgradePack", u8 * 16), ("mPitLapDist", f),
        ("mBestLapSector1", f), ("mBestLapSector2", f), ("mSteamID", u64),
        ("mVehFilename", ch * 32), ("mAttackMode", i16), ("mFuelFraction", u8),
        ("mDRSState", b), ("mExpansion", u8 * 4),
    ]


class ScoringInfoV01(C.Structure):
    _pack_ = 4
    _fields_ = [
        ("mTrackName", ch * 64), ("mSession", i32), ("mCurrentET", d), ("mEndET", d),
        ("mMaxLaps", i32), ("mLapDist", d), ("mResultsStreamPointer", u8 * 8),
        ("mNumVehicles", i32), ("mGamePhase", u8), ("mYellowFlagState", i8),
        ("mSectorFlag", u8 * 3), ("mStartLight", u8), ("mNumRedLights", u8),
        ("mInRealtime", b), ("mPlayerName", ch * 32), ("mPlrFileName", ch * 64),
        ("mDarkCloud", d), ("mRaining", d), ("mAmbientTemp", d), ("mTrackTemp", d),
        ("mWind", Vect3), ("mMinPathWetness", d), ("mMaxPathWetness", d), ("mGameMode", u8),
        ("mIsPasswordProtected", b), ("mServerPort", u16), ("mServerPublicIP", u32),
        ("mMaxPlayers", i32), ("mServerName", ch * 32), ("mStartET", f),
        ("mAvgPathWetness", d), ("mSessionTimeRemaining", f), ("mTimeOfDay", f),
        ("mIsFixedSetup", b), ("mTrackGripLevel", u8), ("mCloudCoverage", u8),
        ("mTrackLimitsStepsPerPenalty", u8), ("mTrackLimitsStepsPerPoint", u8),
        ("mExpansion", u8 * 187), ("mVehiclePointer", u8 * 8),
    ]


class ApplicationStateV01(C.Structure):
    _pack_ = 4
    _fields_ = [
        ("mAppWindow", u64), ("mWidth", u32), ("mHeight", u32), ("mRefreshRate", u32),
        ("mWindowed", u32), ("mOptionsLocation", u8), ("mOptionsPage", ch * 31),
        ("mExpansion", u8 * 204),
    ]


# --- SharedMemoryInterface.hpp containers: natural alignment (no _pack_) ---

class SharedMemoryGeneric(C.Structure):
    _fields_ = [("events", u32 * SME_MAX), ("gameVersion", i32), ("FFBTorque", f),
                ("appInfo", ApplicationStateV01)]


class SharedMemoryPathData(C.Structure):
    _fields_ = [("userData", ch * MAX_PATH), ("customVariables", ch * MAX_PATH),
                ("stewardResults", ch * MAX_PATH), ("playerProfile", ch * MAX_PATH),
                ("pluginsFolder", ch * MAX_PATH)]


class SharedMemoryScoringData(C.Structure):
    _fields_ = [("scoringInfo", ScoringInfoV01), ("scoringStreamSize", u64),
                ("vehScoringInfo", VehicleScoringInfoV01 * MAX_MAPPED_VEHICLES),
                ("scoringStream", ch * 65536)]


class SharedMemoryTelemetryData(C.Structure):
    _fields_ = [("activeVehicles", u8), ("playerVehicleIdx", u8), ("playerHasVehicle", b),
                ("telemInfo", TelemInfoV01 * MAX_MAPPED_VEHICLES)]


class SharedMemoryObjectOut(C.Structure):
    _fields_ = [("generic", SharedMemoryGeneric), ("paths", SharedMemoryPathData),
                ("scoring", SharedMemoryScoringData), ("telemetry", SharedMemoryTelemetryData)]


# Expected sizes: lmu-pitwall's compile-time asserts (LMU 1.4) + header alignment.
EXPECTED_SIZES = {
    TelemWheelV01: 260,
    TelemInfoV01: 1888,
    VehicleScoringInfoV01: 584,
    ScoringInfoV01: 548,
    ApplicationStateV01: 260,
    SharedMemoryGeneric: 332,
    SharedMemoryPathData: 1300,
    SharedMemoryScoringData: 126_832,
    SharedMemoryTelemetryData: 196_356,
}
# Data ends at 324 820; MSVC rounds sizeof up to 8 -> 324 824 (open question Q12).
DATA_END = 324_820
LAYOUT_SIZE = C.sizeof(SharedMemoryObjectOut)


def _off(*path: str) -> int:
    """Byte offset of a nested field, e.g. _off('scoring', 'scoringInfo')."""
    cls, total = SharedMemoryObjectOut, 0
    for name in path:
        field = getattr(cls, name)
        total += field.offset
        cls = dict(cls._fields_)[name]
        while hasattr(cls, "_length_"):          # array -> element type
            cls = cls._type_
    return total


OFF_GENERIC = _off("generic")
OFF_EVENTS = _off("generic", "events")
OFF_GAME_VERSION = _off("generic", "gameVersion")
OFF_SCORING_INFO = _off("scoring", "scoringInfo")
OFF_VEH_SCORING = _off("scoring", "vehScoringInfo")
OFF_TELEMETRY = _off("telemetry")
OFF_TELEM_INFO = _off("telemetry", "telemInfo")
SIZE_TELEM = C.sizeof(TelemInfoV01)
SIZE_VEH_SCORING = C.sizeof(VehicleScoringInfoV01)


def check_layout() -> list[str]:
    """Return a list of mismatches between this transcription and the expected sizes."""
    problems = [f"{cls.__name__}: {C.sizeof(cls)} != {n}"
                for cls, n in EXPECTED_SIZES.items() if C.sizeof(cls) != n]
    end = OFF_TELEM_INFO + SIZE_TELEM * MAX_MAPPED_VEHICLES
    if end != DATA_END:
        problems.append(f"data end {end} != {DATA_END}")
    return problems


def cstr(raw: bytes) -> str:
    """Decode a fixed-size C string (game strings are not guaranteed UTF-8)."""
    raw = raw.split(b"\0", 1)[0]
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")
