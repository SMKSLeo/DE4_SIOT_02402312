import numpy as np
import pytest
from honestsignal.detector import CRITICAL_FLAGS, DetectorConfig, JumpFlag, detect, height_from_flight_cm
from honestsignal.simulate import JumpSpec, SimConfig, simulate_set, typical_set


def test_height_formula_matches_my_jump_lab():
    # My Jump Lab CSV, 2026-09-11: 695.83 ms -> 59.37 cm
    assert height_from_flight_cm(0.69583) == pytest.approx(59.37, abs=0.01)


def test_six_jump_set_detected_without_critical_flags():
    sim = simulate_set(typical_set(6, seed=3), SimConfig(seed=3))
    res = detect(sim.frames)
    assert len(res.jumps) == 6
    for jump, truth in zip(res.jumps, sim.truth, strict=False):
        assert not (jump.flags & CRITICAL_FLAGS), JumpFlag(jump.flags)
        assert jump.onset_sample >= 0
        # Detected take-off precedes true take-off (release crosses 0.35 g first).
        assert jump.takeoff_sample / sim.fs_hz <= truth.takeoff_s + 1.0 / sim.fs_hz


def test_flight_error_is_small_and_stable():
    """Bias comes from the release phase; its spread (not its mean) limits detection."""
    errors = []
    for seed in range(4):
        sim = simulate_set(typical_set(6, seed=seed), SimConfig(seed=seed))
        res = detect(sim.frames)
        assert len(res.jumps) == 6
        # Event interval: the reported flight adds back the constant video offset (v2).
        errors += [
            j.flight_s + j.flight_offset_s - t.flight_s for j, t in zip(res.jumps, sim.truth, strict=False)
        ]
    errors = np.array(errors)
    assert 0.0 < errors.mean() < 0.030  # positive bias, below 30 ms
    assert errors.std(ddof=1) < 0.006  # spread below 6 ms (~1 % of flight)


def test_measured_sample_rate_removes_clock_error():
    """A sensor clock 1 % slow biases height by 2 % unless the measured rate is used."""
    fs_true = 792.0
    sim = simulate_set([JumpSpec(flight_s=0.62, release_s=0.05)], SimConfig(fs_hz=fs_true, seed=2))
    nominal = detect(sim.frames, DetectorConfig(fs_hz=800.0)).jumps[0]
    measured = detect(sim.frames, DetectorConfig(fs_hz=fs_true)).jumps[0]
    truth = sim.truth[0]
    assert measured.flight_s - truth.flight_s < 0.03
    # Same samples, wrong rate: flight shrinks by 792/800.
    # (the constant video offset is subtracted after the conversion, so add it back)
    off = measured.flight_offset_s
    assert nominal.flight_s + off == pytest.approx((measured.flight_s + off) * fs_true / 800.0, rel=1e-4)
    assert (measured.height_cm - nominal.height_cm) / measured.height_cm == pytest.approx(
        1 - (fs_true / 800) ** 2, abs=2e-3
    )


def test_dropped_node_is_not_a_jump():
    frames = np.zeros((6000, 6), dtype=np.int16)
    frames[:, 5] = 2048  # standing still at 1 g
    frames[2000:3400, 5] = 0  # 1.75 s free fall
    frames[3400:3480, 5] = 10000  # impact
    res = detect(frames)
    assert res.jumps == []
    assert res.rejected >= 1
