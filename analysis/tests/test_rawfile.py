import uuid

import numpy as np
import pytest
from honestsignal.rawfile import RawFileError, RawWindow, build_hsr, parse_hsr


def _windows():
    rng = np.random.default_rng(0)
    return [
        RawWindow(
            jump_index=1, flags=0, first_frame=100, frames=rng.integers(-3000, 3000, (50, 6), dtype=np.int16)
        ),
        RawWindow(
            jump_index=2,
            flags=0x40,
            first_frame=900,
            frames=rng.integers(-3000, 3000, (30, 6), dtype=np.int16),
        ),
    ]


def test_round_trip():
    sid = "1b4e28ba-2fa1-41d2-883f-0016d3cca427"
    data = build_hsr(
        _windows(), odr_hz=799.25, total_frames=2000, session_id=sid, start_unix_ms=1795689600123
    )
    assert len(data) == 64 + 2 * 16 + 80 * 12 + 4
    f = parse_hsr(data)
    assert f.session_id == sid
    assert f.start_unix_ms == 1795689600123
    assert f.odr_hz == pytest.approx(799.25)
    assert f.total_frames == 2000
    assert [w.jump_index for w in f.windows] == [1, 2]
    assert f.windows[1].flags == 0x40
    np.testing.assert_array_equal(f.windows[0].frames, _windows()[0].frames)
    assert f.windows[0].acc_g().shape == (50, 3)


def test_corruption_is_detected():
    data = bytearray(build_hsr(_windows(), odr_hz=800.0, total_frames=2000))
    data[200] ^= 0xFF
    with pytest.raises(RawFileError, match="CRC"):
        parse_hsr(bytes(data))


def test_header_layout_matches_firmware():
    sid = "00010203-0405-4607-8809-0a0b0c0d0e0f"
    data = build_hsr([], odr_hz=800.0, total_frames=0, session_id=sid)
    assert data[:4] == b"HSR1"
    assert data[4] == 1 and data[6] == 64  # version, header size
    assert data[8:24] == uuid.UUID(sid).bytes  # RFC 4122 byte order at offset 8
    assert data[44] == 12  # frame size at offset 44
