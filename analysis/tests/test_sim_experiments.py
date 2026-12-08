"""tools/sim_experiments.py: design-stage predictions from simulated jumps."""

import importlib.util
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("sim_experiments", REPO / "tools" / "sim_experiments.py")
sim = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sim)


def test_detector_at_node_settings_finds_every_jump_and_leaves_early():
    a = sim.experiment_a(sim.jump_specs(12, seed=7), seed=7)
    assert a["SimDetected"] == a["SimJumps"] == 12 and a["SimExtra"] == 0
    # The 0.35 g threshold is crossed while force is still being released: take-off reads early.
    assert -30 < a["SimTakeoffErr"] < -10 and abs(a["SimLandingErr"]) < 5
    assert a["SimHeightSDVideo"] < 1.5


def test_sample_rate_rows_and_scaled_settings():
    rows = sim.experiment_b(sim.jump_specs(6, seed=3), seed=3)
    assert [r["rate_hz"] for r in rows] == list(sim.RATES)
    assert rows[0]["landing_peak_pct_of_800"] == 100.0
    assert sim.config_for(100.0).takeoff_confirm == 2
    assert sim.config_for(800.0) == sim.DetectorConfig(fs_hz=800.0)


def test_dry_run_finds_planted_miss_and_false_trigger_and_pairs_correctly():
    values, df = sim.experiment_c(seed=20261201)
    assert values["SimDryJumps"] == 24 and values["SimDryDetected"] == 23 and values["SimDryFalse"] == 1
    assert values["SimDryMissFound"] == "yes" and values["SimDryFalseFound"] == "yes"
    assert values["SimDryLinksWrong"] == 0 and values["SimDryLinksRight"] == 23
    assert set(df["day"]) == {"day1", "day2"} and df["session"].nunique() == 4
