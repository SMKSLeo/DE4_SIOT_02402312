"""Reader and writer for the node's HSR1 raw files.

Format (little-endian), specified in docs/data-format.md and implemented on
the node in firmware/node/src/hs_core/raw_format.h:

    file header (64 B) | window header (16 B) + frames (12 B each) ... | CRC-32 (4 B)

A frame is six int16 values in FIFO order: gyro x, y, z then accel x, y, z.
"""

from __future__ import annotations

import struct
import uuid as uuidlib
import zlib
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .constants import ACC_LSB_PER_G, GYR_LSB_PER_DPS

MAGIC = b"HSR1"
FILE_HEADER = struct.Struct("<4sHH16sqfffHHI12x")
WINDOW_HEADER = struct.Struct("<HHII4x")
FRAME_BYTES = 12
assert FILE_HEADER.size == 64 and WINDOW_HEADER.size == 16


class RawFileError(ValueError):
    pass


@dataclass
class RawWindow:
    jump_index: int
    flags: int
    first_frame: int
    frames: np.ndarray  # (n, 6) int16

    def acc_g(self, lsb_per_g: float = ACC_LSB_PER_G) -> np.ndarray:
        return self.frames[:, 3:6].astype(np.float64) / lsb_per_g

    def gyr_dps(self, lsb_per_dps: float = GYR_LSB_PER_DPS) -> np.ndarray:
        return self.frames[:, 0:3].astype(np.float64) / lsb_per_dps


@dataclass
class RawFile:
    session_id: str
    start_unix_ms: int
    odr_hz: float
    acc_lsb_per_g: float
    gyr_lsb_per_dps: float
    total_frames: int
    windows: list[RawWindow] = field(default_factory=list)


def parse_hsr(data: bytes) -> RawFile:
    if len(data) < FILE_HEADER.size + 4:
        raise RawFileError("file too short")
    body, trailer = data[:-4], data[-4:]
    (crc,) = struct.unpack("<I", trailer)
    if zlib.crc32(body) & 0xFFFFFFFF != crc:
        raise RawFileError("CRC mismatch")
    magic, version, header_bytes, uid, start_ms, odr, acc_lsb, gyr_lsb, frame_bytes, n_windows, total = (
        FILE_HEADER.unpack_from(body, 0)
    )
    if magic != MAGIC:
        raise RawFileError("bad magic")
    if version != 1 or header_bytes != 64 or frame_bytes != FRAME_BYTES:
        raise RawFileError(f"unsupported layout v{version} header {header_bytes} frame {frame_bytes}")
    out = RawFile(
        session_id=str(uuidlib.UUID(bytes=uid)),
        start_unix_ms=start_ms,
        odr_hz=odr,
        acc_lsb_per_g=acc_lsb,
        gyr_lsb_per_dps=gyr_lsb,
        total_frames=total,
    )
    pos = FILE_HEADER.size
    for _ in range(n_windows):
        if pos + WINDOW_HEADER.size > len(body):
            raise RawFileError("truncated window header")
        jump_index, flags, first, count = WINDOW_HEADER.unpack_from(body, pos)
        pos += WINDOW_HEADER.size
        end = pos + count * FRAME_BYTES
        if end > len(body):
            raise RawFileError("truncated frames")
        frames = np.frombuffer(body, dtype="<i2", count=count * 6, offset=pos).reshape(count, 6).copy()
        out.windows.append(RawWindow(jump_index, flags, first, frames))
        pos = end
    if pos != len(body):
        raise RawFileError("trailing bytes before CRC")
    return out


def read_hsr(path: str | Path) -> RawFile:
    return parse_hsr(Path(path).read_bytes())


def build_hsr(
    windows: list[RawWindow],
    odr_hz: float,
    total_frames: int,
    session_id: str | None = None,
    start_unix_ms: int = 0,
    acc_lsb_per_g: float = ACC_LSB_PER_G,
    gyr_lsb_per_dps: float = GYR_LSB_PER_DPS,
) -> bytes:
    uid = uuidlib.UUID(session_id) if session_id else uuidlib.uuid4()
    parts = [
        FILE_HEADER.pack(
            MAGIC,
            1,
            64,
            uid.bytes,
            start_unix_ms,
            odr_hz,
            acc_lsb_per_g,
            gyr_lsb_per_dps,
            FRAME_BYTES,
            len(windows),
            total_frames,
        )
    ]
    for w in windows:
        frames = np.asarray(w.frames, dtype="<i2").reshape(-1, 6)
        parts.append(WINDOW_HEADER.pack(w.jump_index, w.flags, w.first_frame, len(frames)))
        parts.append(frames.tobytes())
    body = b"".join(parts)
    return body + struct.pack("<I", zlib.crc32(body) & 0xFFFFFFFF)


def write_hsr(path: str | Path, windows: list[RawWindow], **kwargs) -> None:
    Path(path).write_bytes(build_hsr(windows, **kwargs))
