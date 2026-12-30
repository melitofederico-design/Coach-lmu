"""Raw session recordings (``.clmu``), see ADR-0006.

Layout::

    b"CLMU" | u16 format version
    record*  where record = u8 type | u32 payload length | u32 crc32(payload) | payload

Record types: 0 header (JSON), 1 telemetry (fixed struct), 2 scoring (fixed
struct), 3 session info (JSON), 4 source status (JSON), 5 lap of another car
(JSON line, then compressed numpy arrays), 6 player's fuel (JSON),
7 car state (float32), 8 track and weather (JSON), 9 tyre compound (JSON).

The file is append-only and flushed periodically. A crash leaves at most a
partial final record; the reader stops at the last record whose CRC checks
out and reports the file as truncated.
"""

from __future__ import annotations

import enum
import io
import json
import struct
import time
import zlib
from dataclasses import dataclass, fields
from pathlib import Path
from typing import BinaryIO, Iterator

import numpy as np

from coach_lmu.sources.base import (
    CAR_FIELDS,
    WHEEL_FIELDS,
    CarState,
    Compound,
    Event,
    FuelSample,
    RivalLap,
    ScoringSample,
    SessionInfo,
    SourceState,
    SourceStatus,
    TelemetrySample,
    TrackState,
    as_dict,
)

MAGIC = b"CLMU"
FORMAT_VERSION = 1
_PREAMBLE = struct.Struct("<4sH")
_FRAME = struct.Struct("<BII")
MAX_PAYLOAD = 16 * 1024 * 1024


class RecordType(enum.IntEnum):
    HEADER = 0
    TELEMETRY = 1
    SCORING = 2
    SESSION = 3
    STATUS = 4
    RIVAL_LAP = 5
    FUEL = 6
    CAR_STATE = 7
    TRACK = 8
    COMPOUND = 9


class RecordingError(ValueError):
    pass


def _struct_for(cls) -> struct.Struct:
    codes = {"float": "d", "int": "q", "bool": "?"}
    return struct.Struct("<" + "".join(codes[f.type] for f in fields(cls)))


_TELEMETRY = _struct_for(TelemetrySample)
_SCORING = _struct_for(ScoringSample)
_CAR_STATE = struct.Struct(f"<d{len(CAR_FIELDS) + 4 * len(WHEEL_FIELDS)}f")
_TELEMETRY_FIELDS = [f.name for f in fields(TelemetrySample)]
_SCORING_FIELDS = [f.name for f in fields(ScoringSample)]


def encode_event(event: Event) -> tuple[RecordType, bytes]:
    if isinstance(event, TelemetrySample):
        return RecordType.TELEMETRY, _TELEMETRY.pack(*(getattr(event, n) for n in _TELEMETRY_FIELDS))
    if isinstance(event, ScoringSample):
        return RecordType.SCORING, _SCORING.pack(*(getattr(event, n) for n in _SCORING_FIELDS))
    if isinstance(event, SessionInfo):
        return RecordType.SESSION, json.dumps(as_dict(event), sort_keys=True).encode("utf-8")
    if isinstance(event, SourceStatus):
        payload = {"state": event.state.value, "message": event.message, "host_ns": event.host_ns}
        return RecordType.STATUS, json.dumps(payload, sort_keys=True).encode("utf-8")
    if isinstance(event, RivalLap):
        head = {k: v for k, v in as_dict(event).items() if k != "channels"}
        buf = io.BytesIO()
        np.savez_compressed(buf, **event.channels)
        return RecordType.RIVAL_LAP, json.dumps(head, sort_keys=True).encode("utf-8") + b"\n" + buf.getvalue()
    if isinstance(event, FuelSample):
        return RecordType.FUEL, json.dumps(as_dict(event)).encode("utf-8")
    if isinstance(event, TrackState):
        return RecordType.TRACK, json.dumps(as_dict(event)).encode("utf-8")
    if isinstance(event, Compound):
        return RecordType.COMPOUND, json.dumps(as_dict(event)).encode("utf-8")
    if isinstance(event, CarState):
        return RecordType.CAR_STATE, _CAR_STATE.pack(event.elapsed_time, *event.car, *event.wheels)
    raise TypeError(f"cannot record {type(event).__name__}")


def decode_event(rtype: int, payload: bytes) -> Event:
    if rtype == RecordType.TELEMETRY:
        return TelemetrySample(*_TELEMETRY.unpack(payload))
    if rtype == RecordType.SCORING:
        return ScoringSample(*_SCORING.unpack(payload))
    if rtype == RecordType.SESSION:
        return SessionInfo(**json.loads(payload))
    if rtype == RecordType.STATUS:
        data = json.loads(payload)
        return SourceStatus(SourceState(data["state"]), data["message"], data["host_ns"])
    if rtype == RecordType.RIVAL_LAP:
        head, _, blob = payload.partition(b"\n")
        with np.load(io.BytesIO(blob)) as data:
            return RivalLap(**json.loads(head), channels={k: data[k] for k in data.files})
    if rtype == RecordType.FUEL:
        return FuelSample(**json.loads(payload))
    if rtype == RecordType.TRACK:
        return TrackState(**json.loads(payload))
    if rtype == RecordType.COMPOUND:
        return Compound(**json.loads(payload))
    if rtype == RecordType.CAR_STATE:
        t, *v = _CAR_STATE.unpack(payload)
        return CarState(t, tuple(v[:len(CAR_FIELDS)]), tuple(v[len(CAR_FIELDS):]))
    raise RecordingError(f"unknown record type {rtype}")


class RecordingWriter:
    """Append-only writer. Use as a context manager or call close()."""

    def __init__(self, path: Path, header: dict, flush_interval_s: float = 1.0) -> None:
        self.path = Path(path)
        if self.path.exists():
            raise RecordingError(f"refusing to overwrite {self.path}")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fh: BinaryIO | None = self.path.open("wb")
        self._flush_interval_s = flush_interval_s
        self._last_flush = time.monotonic()
        self.records = 0
        self._fh.write(_PREAMBLE.pack(MAGIC, FORMAT_VERSION))
        self._write_record(RecordType.HEADER, json.dumps(header, sort_keys=True).encode("utf-8"))
        self.flush()

    def _write_record(self, rtype: RecordType, payload: bytes) -> None:
        assert self._fh is not None, "writer is closed"
        self._fh.write(_FRAME.pack(rtype, len(payload), zlib.crc32(payload)))
        self._fh.write(payload)
        self.records += 1

    def write(self, event: Event) -> None:
        self._write_record(*encode_event(event))
        now = time.monotonic()
        if now - self._last_flush >= self._flush_interval_s:
            self.flush()
            self._last_flush = now

    def flush(self) -> None:
        if self._fh is not None:
            self._fh.flush()

    def close(self) -> None:
        if self._fh is not None:
            self._fh.flush()
            self._fh.close()
            self._fh = None

    def __enter__(self) -> "RecordingWriter":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


@dataclass
class RecordingInfo:
    header: dict
    format_version: int
    truncated: bool = False
    valid_bytes: int = 0


class RecordingReader:
    """Streams events from a recording; tolerant of a damaged tail."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._fh = self.path.open("rb")
        preamble = self._fh.read(_PREAMBLE.size)
        if len(preamble) != _PREAMBLE.size:
            raise RecordingError("file too short")
        magic, version = _PREAMBLE.unpack(preamble)
        if magic != MAGIC:
            raise RecordingError("not a Coach LMU recording")
        if version != FORMAT_VERSION:
            raise RecordingError(f"unsupported recording format version {version}")
        first = self._next_record()
        if first is None or first[0] != RecordType.HEADER:
            raise RecordingError("missing header record")
        self.info = RecordingInfo(json.loads(first[1]), version, valid_bytes=self._fh.tell())

    def _next_record(self) -> tuple[int, bytes] | None:
        frame = self._fh.read(_FRAME.size)
        if not frame:
            return None
        if len(frame) != _FRAME.size:
            return self._damaged()
        rtype, length, crc = _FRAME.unpack(frame)
        if length > MAX_PAYLOAD:
            return self._damaged()
        payload = self._fh.read(length)
        if len(payload) != length or zlib.crc32(payload) != crc:
            return self._damaged()
        return rtype, payload

    def _damaged(self) -> None:
        if hasattr(self, "info"):
            self.info.truncated = True
        return None

    def __iter__(self) -> Iterator[Event]:
        while True:
            record = self._next_record()
            if record is None:
                return
            try:
                event = decode_event(*record)
            except (RecordingError, struct.error, ValueError, TypeError):
                self.info.truncated = True
                return
            self.info.valid_bytes = self._fh.tell()
            yield event

    def close(self) -> None:
        self._fh.close()

    def __enter__(self) -> "RecordingReader":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def read_all(path: Path) -> tuple[RecordingInfo, list[Event]]:
    with RecordingReader(path) as reader:
        events = list(reader)
        return reader.info, events
