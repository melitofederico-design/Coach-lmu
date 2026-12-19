import ctypes
import sys

import pytest

from coach_lmu.sources import lmu_layout as L


def test_sizes_match_two_independent_transcriptions():
    assert L.check_layout() == []


def test_container_offsets_follow_header_alignment():
    # natural alignment of the SharedMemoryInterface containers (see TELEMETRY_FIELDS.md)
    assert L.OFF_GAME_VERSION == 64
    assert L.OFF_SCORING_INFO == 1632
    assert L.OFF_VEH_SCORING == 1632 + 548 + 4 + 8          # padding + size_t
    assert L.OFF_TELEMETRY == 1632 + 126_832
    assert L.OFF_TELEM_INFO == L.OFF_TELEMETRY + 4
    assert L.OFF_TELEM_INFO + L.SIZE_TELEM * 104 == L.DATA_END == 324_820
    assert L.LAYOUT_SIZE == 324_824                         # MSVC rounds to 8 (Q12)


def test_fields_used_by_coach_lmu_have_expected_offsets():
    t = L.TelemInfoV01
    assert (t.mID.offset, t.mElapsedTime.offset, t.mLapNumber.offset) == (0, 12, 20)
    # 4 (mID) + 8 + 8 + 4 + 8 + 64 + 64 = 160
    assert t.mPos.offset == 160 and t.mLocalVel.offset == 184 and t.mLocalAccel.offset == 208
    assert t.mWheels.offset == 1888 - 4 * 260
    assert ctypes.sizeof(ctypes.c_int32) == 4               # Windows 'long'


def test_events_enum():
    assert L.SME_MAX == 16
    assert L.SME_UPDATE_SCORING == 10 and L.SME_UPDATE_TELEMETRY == 11


def test_event_queue_decoding_as_seen_on_user_pc():
    # LMU closed, buffer kept open by another app: [13, 16, 16, ...]
    assert L.event_names([13] + [16] * 15) == ["SME_UNINIT_APPLICATION"]
    assert L.event_names([16] * 16) == []
    assert L.event_names([11, 10, 16]) == ["SME_UPDATE_TELEMETRY", "SME_UPDATE_SCORING"]


def test_cstr_decoding():
    assert L.cstr(b"Le Mans\0garbage") == "Le Mans"
    assert L.cstr(b"N\xfcrburgring\0") == "Nürburgring"    # cp1252 fallback


@pytest.mark.skipif(sys.platform == "win32", reason="non-Windows behaviour")
def test_win32_access_refused_off_windows():
    from coach_lmu.sources.win32_shm import Win32MappedView
    with pytest.raises(OSError):
        Win32MappedView("LMU_Data")
