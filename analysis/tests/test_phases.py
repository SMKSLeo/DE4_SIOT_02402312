import pytest
from honestsignal.detector import detect
from honestsignal.phases import analyse_phases
from honestsignal.simulate import JumpSpec, SimConfig, simulate_set


def _one_jump(tilt_deg):
    spec = JumpSpec(flight_s=0.62, tilt_deg=tilt_deg, release_s=0.05)
    sim = simulate_set([spec], SimConfig(seed=5, acc_noise_g=0.002))
    jump = detect(sim.frames).jumps[0]
    acc = sim.frames[:, 3:6] / 2048.0
    gyr = sim.frames[:, 0:3] / 16.4
    return sim, jump, acc, gyr


def test_gyro_aided_orientation_recovers_takeoff_velocity():
    sim, jump, acc, gyr = _one_jump(tilt_deg=30)
    truth = sim.truth[0]
    res = analyse_phases(
        acc, gyr, sim.fs_hz, int(jump.onset_sample), jump.takeoff_sample, jump.landing_sample, track=True
    )
    assert res.takeoff_velocity == pytest.approx(truth.takeoff_velocity, rel=0.05)
    # The ballistic apex puts take-off closer to the truth than the threshold crossing.
    refined_err = abs(res.takeoff_refined_sample / sim.fs_hz - truth.takeoff_s)
    threshold_err = abs(jump.takeoff_sample / sim.fs_hz - truth.takeoff_s)
    assert refined_err < threshold_err
    assert res.peak_tilt_deg == pytest.approx(30, abs=3)
    t0 = jump.onset_sample / sim.fs_hz
    assert t0 + res.unweighting_s == pytest.approx(truth.unweight_end_s, abs=0.03)
    assert t0 + res.unweighting_s + res.braking_s == pytest.approx(truth.braking_end_s, abs=0.03)
    assert res.depth_cm < 0


def test_fixed_axis_projection_is_worse_under_tilt():
    sim, jump, acc, gyr = _one_jump(tilt_deg=30)
    truth = sim.truth[0]
    args = (acc, gyr, sim.fs_hz, int(jump.onset_sample), jump.takeoff_sample, jump.landing_sample)
    tracked = analyse_phases(*args, track=True)
    fixed = analyse_phases(*args, track=False)
    err_tracked = abs(tracked.takeoff_velocity - truth.takeoff_velocity)
    err_fixed = abs(fixed.takeoff_velocity - truth.takeoff_velocity)
    assert err_fixed > 2 * err_tracked
