"""Exercises win32_shm against a fake kernel32 (the real one exists only on Windows)."""

import ctypes
import sys

import pytest

from coach_lmu.sources import win32_shm as W


class FakeFunc:
    def __init__(self, impl):
        self.impl = impl
        self.argtypes = None
        self.restype = None

    def __call__(self, *args):
        return self.impl(*args)


class FakeKernel32:
    def __init__(self, exists=True, size=324_824):
        self.calls = []
        self.last_error = 0
        self.exists = exists
        self.buf = ctypes.create_string_buffer(b"LMU" + bytes(size - 3), size)
        self.size = size
        k = self

        def open_mapping(access, inherit, name):
            k.calls.append(("OpenFileMappingW", access, name))
            if not k.exists:
                k.last_error = W.ERROR_FILE_NOT_FOUND
                return None
            return 11

        def map_view(handle, access, hi, lo, size):
            k.calls.append(("MapViewOfFile", access, size))
            return ctypes.addressof(k.buf)

        def vquery(addr, info, size):
            info._obj.RegionSize = k.size
            return ctypes.sizeof(W.MEMORY_BASIC_INFORMATION)

        def open_event(access, inherit, name):
            k.calls.append(("OpenEventW", access, name))
            return 21 if k.exists else None

        self.OpenFileMappingW = FakeFunc(open_mapping)
        self.MapViewOfFile = FakeFunc(map_view)
        self.UnmapViewOfFile = FakeFunc(lambda a: k.calls.append(("UnmapViewOfFile",)) or 1)
        self.CloseHandle = FakeFunc(lambda h: k.calls.append(("CloseHandle", h)) or 1)
        self.VirtualQuery = FakeFunc(vquery)
        self.OpenEventW = FakeFunc(open_event)
        self.WaitForSingleObject = FakeFunc(lambda h, ms: k.calls.append(("Wait", h, ms)) or W.WAIT_OBJECT_0)


@pytest.fixture
def fake_win(monkeypatch):
    def install(**kw):
        k = FakeKernel32(**kw)
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setattr(ctypes, "WinDLL", lambda name, use_last_error=False: k, raising=False)
        monkeypatch.setattr(ctypes, "get_last_error", lambda: k.last_error, raising=False)
        monkeypatch.setattr(ctypes, "WinError", lambda code=None: OSError(code, "win32 error"), raising=False)
        return k
    return install


def test_view_is_read_only_and_reads_bytes(fake_win):
    k = fake_win()
    v = W.Win32MappedView("LMU_Data")
    assert ("OpenFileMappingW", W.FILE_MAP_READ, "LMU_Data") in k.calls
    assert ("MapViewOfFile", W.FILE_MAP_READ, 0) in k.calls
    assert v.size == 324_824
    assert v.read(0, 3) == b"LMU"
    with pytest.raises(ValueError):
        v.read(v.size - 2, 4)
    v.close()
    v.close()                                   # idempotent
    assert k.calls.count(("UnmapViewOfFile",)) == 1 and ("CloseHandle", 11) in k.calls


def test_absent_mapping_raises_mapping_not_found(fake_win):
    fake_win(exists=False)
    with pytest.raises(W.MappingNotFound):
        W.Win32MappedView("LMU_Data")


def test_frame_waiter_uses_synchronize_only(fake_win):
    k = fake_win()
    w = W.Win32FrameWaiter("LMU_Data_HoldEvent", "LMU_Data_DataEvent")
    assert [c for c in k.calls if c[0] == "OpenEventW"] == [
        ("OpenEventW", W.SYNCHRONIZE, "LMU_Data_HoldEvent"), ("OpenEventW", W.SYNCHRONIZE, "LMU_Data_DataEvent")]
    assert w.wait(0.005)
    assert ("Wait", 21, 5) in k.calls
    w.close()


def test_memory_basic_information_layout_x64():
    if ctypes.sizeof(ctypes.c_void_p) == 8:
        assert ctypes.sizeof(W.MEMORY_BASIC_INFORMATION) == 48
        assert W.MEMORY_BASIC_INFORMATION.RegionSize.offset == 24
