"""Read-only access to a named Windows file mapping and named events (ADR-0003).

Only these Win32 calls are used:
  OpenFileMappingW(FILE_MAP_READ)  - never creates the mapping
  MapViewOfFile(FILE_MAP_READ)     - read-only view
  VirtualQuery                     - size of the mapped region
  OpenEventW(SYNCHRONIZE)          - wait-only access to LMU's frame events
  WaitForSingleObject, UnmapViewOfFile, CloseHandle
Nothing is ever written to the game's memory or objects.
"""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes

FILE_MAP_READ = 0x0004
SYNCHRONIZE = 0x00100000
WAIT_OBJECT_0 = 0x00000000
ERROR_FILE_NOT_FOUND = 2


class MappingNotFound(OSError):
    """The named mapping does not exist (game closed or interface disabled)."""


class MEMORY_BASIC_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("BaseAddress", ctypes.c_void_p),
        ("AllocationBase", ctypes.c_void_p),
        ("AllocationProtect", ctypes.c_uint32),   # DWORD (explicit width)
        ("PartitionId", ctypes.c_uint16),         # WORD
        ("RegionSize", ctypes.c_size_t),
        ("State", ctypes.c_uint32),
        ("Protect", ctypes.c_uint32),
        ("Type", ctypes.c_uint32),
    ]


def _kernel32():
    if sys.platform != "win32":
        raise OSError("Windows shared memory is only available on Windows")
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenFileMappingW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    k.OpenFileMappingW.restype = wintypes.HANDLE
    k.MapViewOfFile.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t]
    k.MapViewOfFile.restype = ctypes.c_void_p
    k.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
    k.UnmapViewOfFile.restype = wintypes.BOOL
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    k.CloseHandle.restype = wintypes.BOOL
    k.VirtualQuery.argtypes = [ctypes.c_void_p, ctypes.POINTER(MEMORY_BASIC_INFORMATION), ctypes.c_size_t]
    k.VirtualQuery.restype = ctypes.c_size_t
    k.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    k.OpenEventW.restype = wintypes.HANDLE
    k.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k.WaitForSingleObject.restype = wintypes.DWORD
    return k


class Win32MappedView:
    """Read-only view of a named mapping. ``read`` copies bytes out."""

    def __init__(self, name: str) -> None:
        self._k = _kernel32()
        self._handle = self._k.OpenFileMappingW(FILE_MAP_READ, False, name)
        if not self._handle:
            err = ctypes.get_last_error()
            if err == ERROR_FILE_NOT_FOUND:
                raise MappingNotFound(err, f"mapping '{name}' not found")
            raise ctypes.WinError(err)
        self._base = self._k.MapViewOfFile(self._handle, FILE_MAP_READ, 0, 0, 0)
        if not self._base:
            err = ctypes.get_last_error()
            self._k.CloseHandle(self._handle)
            raise ctypes.WinError(err)
        info = MEMORY_BASIC_INFORMATION()
        if not self._k.VirtualQuery(self._base, ctypes.byref(info), ctypes.sizeof(info)):
            self.close()
            raise ctypes.WinError(ctypes.get_last_error())
        self.size = int(info.RegionSize)        # page-rounded size of the view

    def read(self, offset: int, size: int) -> bytes:
        if offset < 0 or offset + size > self.size:
            raise ValueError("read outside the mapped view")
        return ctypes.string_at(self._base + offset, size)

    def close(self) -> None:
        if getattr(self, "_base", None):
            self._k.UnmapViewOfFile(self._base)
            self._base = None
        if getattr(self, "_handle", None):
            self._k.CloseHandle(self._handle)
            self._handle = None


class Win32FrameWaiter:
    """SharedMemoryUpdateWaiter: waits on LMU_Data_HoldEvent then LMU_Data_DataEvent."""

    def __init__(self, hold_name: str, data_name: str) -> None:
        self._k = _kernel32()
        self._hold = self._k.OpenEventW(SYNCHRONIZE, False, hold_name)
        self._data = self._k.OpenEventW(SYNCHRONIZE, False, data_name) if self._hold else None
        if not self._hold or not self._data:
            err = ctypes.get_last_error()
            self.close()
            raise MappingNotFound(err, "LMU frame events not found")

    def wait(self, timeout_s: float) -> bool:
        ms = max(0, int(timeout_s * 1000))
        if self._k.WaitForSingleObject(self._hold, ms) != WAIT_OBJECT_0:
            return False
        return self._k.WaitForSingleObject(self._data, ms) == WAIT_OBJECT_0

    def close(self) -> None:
        for attr in ("_hold", "_data"):
            h = getattr(self, attr, None)
            if h:
                self._k.CloseHandle(h)
                setattr(self, attr, None)
