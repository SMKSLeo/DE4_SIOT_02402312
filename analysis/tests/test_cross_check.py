"""The C++ detector on the node and the Python reference must agree."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from honestsignal.detector import detect
from honestsignal.simulate import SimConfig, simulate_set, typical_set, write_csv

REPO = Path(__file__).resolve().parents[2]
TOOL = REPO / "firmware" / "test" / "bin" / "detect_csv"


@pytest.fixture(scope="module")
def detect_csv():
    if not TOOL.exists():
        if shutil.which("make") is None or shutil.which("g++") is None:
            pytest.skip("C++ toolchain not available")
        subprocess.run(
            ["make", "-C", str(REPO / "firmware" / "test"), "tools"], check=True, capture_output=True
        )
    return TOOL


@pytest.mark.parametrize("seed", [1, 7, 11])
def test_cpp_and_python_detectors_agree(detect_csv, tmp_path, seed):
    sim = simulate_set(
        typical_set(6, seed=seed), SimConfig(seed=seed, mount_rpy_deg=(-90.0 + seed, 5.0, 3.0 * seed))
    )
    path = tmp_path / "frames.csv"
    write_csv(str(path), sim.frames)
    out = subprocess.run(
        [str(detect_csv), str(path), "800"], check=True, capture_output=True, text=True
    ).stdout
    cpp = [json.loads(line) for line in out.splitlines() if line.strip()]
    py = detect(sim.frames).jumps
    assert len(cpp) == len(py) == 6
    for c, p in zip(cpp, py, strict=False):
        assert c["takeoff_sample"] == pytest.approx(p.takeoff_sample, abs=1e-3)
        assert c["landing_sample"] == pytest.approx(p.landing_sample, abs=1e-3)
        assert c["onset_sample"] == pytest.approx(p.onset_sample, abs=0.5)
        assert c["height_cm"] == pytest.approx(p.height_cm, abs=1e-3)
        assert c["ttt_s"] == pytest.approx(p.ttt_s, abs=1e-4)
        assert c["flags"] == p.flags
        assert c["propulsion_peak_g"] == pytest.approx(p.propulsion_peak_g, abs=1e-3)
        assert c["landing_peak_g"] == pytest.approx(p.landing_peak_g, abs=1e-3)
