"""Platform-independent reader of the LMU_Data layout (ADR-0003).

Works on anything with ``read(offset, size) -> bytes``: the real Win32 view
on Windows, a bytearray-backed fake in tests. Produces coherent snapshots of
the player's rows using a witness re-read (no version counter exists).
"""

from __future__ import annotations

import ctypes as C
import struct
from dataclasses import dataclass
from typing import Protocol

from coach_lmu.sources import lmu_layout as L


class MappedView(Protocol):
    size: int

    def read(self, offset: int, size: int) -> bytes: ...

    def close(self) -> None: ...


class FrameWaiter(Protocol):
    def wait(self, timeout_s: float) -> bool: ...

    def close(self) -> None: ...


_SI_ET = L.OFF_SCORING_INFO + L.ScoringInfoV01.mCurrentET.offset
_SI_NUMVEH = L.OFF_SCORING_INFO + L.ScoringInfoV01.mNumVehicles.offset
_VS_ISPLAYER = L.VehicleScoringInfoV01.mIsPlayer.offset
_VS_ID = L.VehicleScoringInfoV01.mID.offset
_TI_ID = L.TelemInfoV01.mID.offset
_TI_ET = L.TelemInfoV01.mElapsedTime.offset
_TI_MODEL = L.TelemInfoV01.mVehicleModel.offset
_VS_BEST = L.VehicleScoringInfoV01.mBestLapTime.offset
_D = struct.Struct("<d")
_I = struct.Struct("<i")


@dataclass
class Snapshot:
    game_version: int
    events: tuple[int, ...]
    active_vehicles: int
    player_has_vehicle: bool
    telem_index: int                      # index actually used (matched by mID)
    header_telem_index: int               # playerVehicleIdx as published
    scoring_index: int
    scoring_info: L.ScoringInfoV01
    vehicle: L.VehicleScoringInfoV01 | None
    telem: L.TelemInfoV01 | None
    retries: int
    host_ns: int = 0


class LayoutMismatch(RuntimeError):
    pass


class LmuReader:
    def __init__(self, view: MappedView, max_retries: int = 5) -> None:
        problems = L.check_layout()
        if problems:
            raise LayoutMismatch("; ".join(problems))
        if view.size < L.DATA_END:
            raise LayoutMismatch(f"mapping is {view.size} bytes, expected >= {L.DATA_END}")
        self.view = view
        self.max_retries = max_retries
        self._scoring_index = -1
        self.incoherent_reads = 0
        self.total_retries = 0
        self.id_mismatches = 0

    # -- small reads ------------------------------------------------------------
    def _f64(self, off: int) -> float:
        return _D.unpack(self.view.read(off, 8))[0]

    def _i32(self, off: int) -> int:
        return _I.unpack(self.view.read(off, 4))[0]

    def _telem_header(self) -> bytes:
        return self.view.read(L.OFF_TELEMETRY, 3)

    def _row_off(self, base: int, size: int, index: int) -> int:
        return base + size * index

    def _witness(self, telem_index: int) -> tuple:
        et = self._f64(self._row_off(L.OFF_TELEM_INFO, L.SIZE_TELEM, telem_index) + _TI_ET) if telem_index >= 0 else None
        return (self._telem_header(), self._f64(_SI_ET), self._i32(_SI_NUMVEH), et)

    def _find_player_scoring(self, num_vehicles: int) -> int:
        n = max(0, min(num_vehicles, L.MAX_MAPPED_VEHICLES))
        idx = self._scoring_index
        if 0 <= idx < n and self.view.read(self._row_off(L.OFF_VEH_SCORING, L.SIZE_VEH_SCORING, idx) + _VS_ISPLAYER, 1) != b"\0":
            return idx
        for i in range(n):
            if self.view.read(self._row_off(L.OFF_VEH_SCORING, L.SIZE_VEH_SCORING, i) + _VS_ISPLAYER, 1) != b"\0":
                self._scoring_index = i
                return i
        self._scoring_index = -1
        return -1

    def _match_telem(self, header_idx: int, active: int, player_id: int | None) -> int:
        if player_id is None:
            return header_idx if 0 <= header_idx < L.MAX_MAPPED_VEHICLES else -1
        if 0 <= header_idx < L.MAX_MAPPED_VEHICLES and self._i32(
                self._row_off(L.OFF_TELEM_INFO, L.SIZE_TELEM, header_idx) + _TI_ID) == player_id:
            return header_idx
        self.id_mismatches += 1
        for i in range(max(0, min(active, L.MAX_MAPPED_VEHICLES))):
            if self._i32(self._row_off(L.OFF_TELEM_INFO, L.SIZE_TELEM, i) + _TI_ID) == player_id:
                return i
        return -1

    # -- coherent snapshot -------------------------------------------------------
    def snapshot(self, host_ns: int = 0) -> Snapshot | None:
        """Copy the player's data; None if no coherent copy after max_retries."""
        for attempt in range(self.max_retries + 1):
            header = self._telem_header()
            active, header_idx, has_vehicle = header[0], header[1], header[2] != 0
            num_veh = self._i32(_SI_NUMVEH)
            s_idx = self._find_player_scoring(num_veh)
            player_id = None
            if s_idx >= 0:
                player_id = self._i32(self._row_off(L.OFF_VEH_SCORING, L.SIZE_VEH_SCORING, s_idx) + _VS_ID)
            t_idx = self._match_telem(header_idx, active, player_id) if has_vehicle else -1
            before = self._witness(t_idx)

            generic = L.SharedMemoryGeneric.from_buffer_copy(self.view.read(L.OFF_GENERIC, C.sizeof(L.SharedMemoryGeneric)))
            sinfo = L.ScoringInfoV01.from_buffer_copy(self.view.read(L.OFF_SCORING_INFO, C.sizeof(L.ScoringInfoV01)))
            vehicle = None
            if s_idx >= 0:
                vehicle = L.VehicleScoringInfoV01.from_buffer_copy(
                    self.view.read(self._row_off(L.OFF_VEH_SCORING, L.SIZE_VEH_SCORING, s_idx), L.SIZE_VEH_SCORING))
            telem = None
            if t_idx >= 0:
                telem = L.TelemInfoV01.from_buffer_copy(
                    self.view.read(self._row_off(L.OFF_TELEM_INFO, L.SIZE_TELEM, t_idx), L.SIZE_TELEM))

            if self._witness(t_idx) == before:
                self.total_retries += attempt
                return Snapshot(
                    game_version=generic.gameVersion,
                    events=tuple(generic.events),
                    active_vehicles=active,
                    player_has_vehicle=has_vehicle,
                    telem_index=t_idx,
                    header_telem_index=header_idx,
                    scoring_index=s_idx,
                    scoring_info=sinfo,
                    vehicle=vehicle,
                    telem=telem,
                    retries=attempt,
                    host_ns=host_ns,
                )
        self.total_retries += self.max_retries
        self.incoherent_reads += 1
        return None

    # -- other cars (ADR-0013) ---------------------------------------------------
    def rivals(self, model: bytes, player_id: int, max_cars: int) -> list[tuple[int, int, int]]:
        """(mID, telemetry row, scoring row) of the other cars of ``model``, fastest best lap first."""
        n = max(0, min(self._i32(_SI_NUMVEH), L.MAX_MAPPED_VEHICLES))
        rows = {self._i32(self._row_off(L.OFF_VEH_SCORING, L.SIZE_VEH_SCORING, i) + _VS_ID): i for i in range(n)}
        out = []
        for i in range(min(self._telem_header()[0], L.MAX_MAPPED_VEHICLES)):
            off = self._row_off(L.OFF_TELEM_INFO, L.SIZE_TELEM, i)
            car = self._i32(off + _TI_ID)
            if car == player_id or car not in rows:
                continue
            if self.view.read(off + _TI_MODEL, 30).split(b"\0")[0] != model:
                continue
            best = self._f64(self._row_off(L.OFF_VEH_SCORING, L.SIZE_VEH_SCORING, rows[car]) + _VS_BEST)
            out.append((best if best > 0 else float("inf"), car, i, rows[car]))
        return [(car, ti, si) for _, car, ti, si in sorted(out)[:max_cars]]

    def field(self) -> list[L.VehicleScoringInfoV01]:
        """Every scoring row of one update; empty if the game was writing it."""
        et, n = self._f64(_SI_ET), max(0, min(self._i32(_SI_NUMVEH), L.MAX_MAPPED_VEHICLES))
        raw = self.view.read(L.OFF_VEH_SCORING, L.SIZE_VEH_SCORING * n) if n else b""
        if self._f64(_SI_ET) != et or self._i32(_SI_NUMVEH) != n:
            return []
        return [L.VehicleScoringInfoV01.from_buffer_copy(raw, i * L.SIZE_VEH_SCORING) for i in range(n)]

    def telem_row(self, index: int, car: int) -> L.TelemInfoV01 | None:
        """One coherent telemetry row, or None (the game was writing it, or the row is another car now)."""
        off = self._row_off(L.OFF_TELEM_INFO, L.SIZE_TELEM, index)
        row = L.TelemInfoV01.from_buffer_copy(self.view.read(off, L.SIZE_TELEM))
        return row if row.mID == car and self._f64(off + _TI_ET) == row.mElapsedTime else None

    def scoring_row(self, index: int, car: int) -> L.VehicleScoringInfoV01 | None:
        row = L.VehicleScoringInfoV01.from_buffer_copy(
            self.view.read(self._row_off(L.OFF_VEH_SCORING, L.SIZE_VEH_SCORING, index), L.SIZE_VEH_SCORING))
        return row if row.mID == car else None
