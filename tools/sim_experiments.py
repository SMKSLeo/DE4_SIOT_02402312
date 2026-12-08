"""Design-stage predictions from SIMULATED jumps (no measured data is used or produced).

    python tools/sim_experiments.py              # numbers and figure
    python tools/sim_experiments.py --jumps 60   # quicker

Two experiments on the countermovement-jump simulator (honestsignal.simulate),
run through the same detector as the node's firmware:

A. Detector at the node's settings. Jumps of 20-65 cm with varied technique are
   simulated at the node's real sample rate (805.2 Hz); the detector runs at the
   nominal 800 Hz and flight time is rescaled with the real rate, as on the node.
   Reported: detection, false triggers, and flight-time error against (i) the
   simulated truth and (ii) a 240 fps "video" reading of the same jump (first
   frame after take-off, first frame after landing). (ii) predicts what the
   node-vs-video comparison should show before any athlete is measured.

B. Sample rate. The same jumps simulated at 800, 400, 200, 100 and 50 Hz, with
   the detector's sample counts scaled to the rate. Reported: how flight-time
   and height errors grow as the rate falls (why the node samples at 800 Hz).

C. (S3) Dry run of the co-test analysis, fixed before any co-test data exist.
   A simulated two-day co-test (2 sets x 6 jumps a day, as in docs/protocol.md)
   goes through the same code as the real data: order-preserving pairing
   (honestsignal.pairing), detection with exact intervals, Bland-Altman with
   confidence intervals, leave-one-day-out calibration and go/no-go
   (honestsignal.agreement). One node miss and one false trigger are planted,
   and the video labels carry a one-frame labelling slip on about 40 % of
   frames (an assumption). Reported: whether the pipeline finds the planted
   errors and pairs every jump with its own video label. This tests the code,
   not the node: its agreement numbers say nothing about real jumps.

Everything written is labelled as simulation:

- report/generated/sim_numbers.tex   macros \\HsSim... for the report
- report/generated/sim_numbers.json
- report/figures/fig_sim_rate.pdf

The predictions depend on the simulator's assumptions (force released over
35-65 ms before take-off, landing impact shape, sensor noise); they are
compared with measurements in the report, not used in place of them.
"""

import argparse
import json
import math
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "analysis"))

import pandas as pd  # noqa: E402

from honestsignal.agreement import (  # noqa: E402
    bland_altman,
    day_split_calibration,
    detection_summary,
    go_no_go,
)
from honestsignal.constants import ODR_NOMINAL_HZ, VIDEO_FPS, G  # noqa: E402
from honestsignal.pairing import align  # noqa: E402
from honestsignal.detector import DetectorConfig, detect  # noqa: E402
from honestsignal.simulate import JumpSpec, SimConfig, simulate_set  # noqa: E402

GENERATED = REPO / "report" / "generated"
FIGURES = REPO / "report" / "figures"
NODE_RATE_HZ = 805.2  # measured on the node (self-test and four sets)
RATES = (800.0, 400.0, 200.0, 100.0, 50.0)
SET_SIZE = 6


def jump_specs(n: int, seed: int) -> list[JumpSpec]:
    """n jumps, heights uniform in 20-65 cm, technique varied as in simulate.typical_set."""
    rng = np.random.default_rng(seed)
    specs = []
    for _ in range(n):
        h = rng.uniform(0.20, 0.65)
        specs.append(
            JumpSpec(
                flight_s=float(np.sqrt(8 * h / G)),
                unweight_s=float(rng.uniform(0.30, 0.40)),
                unweight_depth=float(rng.uniform(0.45, 0.70)),
                hump_s=float(rng.uniform(0.40, 0.50)),
                release_s=float(rng.uniform(0.035, 0.065)),
                tilt_deg=float(rng.uniform(15, 35)),
                quiet_before_s=float(rng.uniform(2.5, 4.0)),
                rest_after_s=float(rng.uniform(3.0, 6.0)),
            )
        )
    return specs


def config_for(fs_hz: float) -> DetectorConfig:
    """Detector settings with the sample counts scaled from the 800 Hz defaults."""
    base = DetectorConfig()
    k = fs_hz / ODR_NOMINAL_HZ
    return replace(
        base,
        fs_hz=fs_hz,
        takeoff_confirm=max(2, round(base.takeoff_confirm * k)),
        landing_confirm=max(1, round(base.landing_confirm * k)),
        onset_persist=max(2, round(base.onset_persist * k)),
    )


def run_sets(specs: list[JumpSpec], true_fs: float, cfg: DetectorConfig, seed: int) -> dict:
    """Simulate the jumps in sets of six and match detections to the truth by time."""
    rows, extra, attempted = [], 0, 0
    for s in range(0, len(specs), SET_SIZE):
        chunk = specs[s : s + SET_SIZE]
        sim = simulate_set(chunk, SimConfig(fs_hz=true_fs, seed=seed + s))
        found = detect(sim.frames, cfg).jumps
        for j in found:
            j.recompute(true_fs)  # as on the node: rescale with the measured rate
        used = set()
        for t_idx, truth in enumerate(sim.truth):
            attempted += 1
            mid = (truth.takeoff_s + truth.landing_s) / 2
            hit = next(
                (
                    k
                    for k, j in enumerate(found)
                    if k not in used and j.takeoff_sample / true_fs < mid < j.landing_sample / true_fs
                ),
                None,
            )
            if hit is None:
                continue
            used.add(hit)
            j = found[hit]
            v_to = math.ceil(truth.takeoff_s * VIDEO_FPS)  # first frame with the feet off the ground
            v_ld = math.ceil(truth.landing_s * VIDEO_FPS)  # first frame with a foot on the ground
            rows.append(
                {
                    "flight_true_ms": 1000 * truth.flight_s,
                    "flight_node_ms": 1000 * j.flight_s,
                    "flight_video_ms": 1000 * (v_ld - v_to) / VIDEO_FPS,
                    "takeoff_err_ms": 1000 * (j.takeoff_sample / true_fs - truth.takeoff_s),
                    "landing_err_ms": 1000 * (j.landing_sample / true_fs - truth.landing_s),
                    "height_true_cm": truth.height_cm,
                    "height_node_cm": j.height_cm,
                    "critical": bool(j.critical),
                    "key": s + t_idx,
                    "ttt_true_ms": 1000 * (truth.takeoff_s - truth.onset_s),
                    "ttt_node_ms": 1000 * j.ttt_s if j.onset_sample >= 0 else float("nan"),
                    "landing_peak_g": float(j.landing_peak_g),
                }
            )
        extra += len(found) - len(used)
    return {"rows": rows, "attempted": attempted, "extra": extra}


def height_cm(flight_ms: np.ndarray) -> np.ndarray:
    return 100 * G * (flight_ms / 1000) ** 2 / 8


def experiment_a(specs: list[JumpSpec], seed: int) -> dict:
    r = run_sets(specs, NODE_RATE_HZ, DetectorConfig(fs_hz=ODR_NOMINAL_HZ), seed)
    rows = r["rows"]
    node = np.array([x["flight_node_ms"] for x in rows])
    true = np.array([x["flight_true_ms"] for x in rows])
    video = np.array([x["flight_video_ms"] for x in rows])
    d_true, d_video = node - true, node - video
    dh = height_cm(node) - height_cm(video)
    return {
        "SimJumps": r["attempted"],
        "SimDetected": len(rows),
        "SimDetectionPct": round(100 * len(rows) / r["attempted"], 1),
        "SimExtra": r["extra"],
        "SimCritical": int(sum(x["critical"] for x in rows)),
        "SimFlightBiasTrue": round(float(d_true.mean()), 1),
        "SimFlightSDTrue": round(float(d_true.std(ddof=1)), 1),
        "SimTakeoffErr": round(float(np.mean([x["takeoff_err_ms"] for x in rows])), 1),
        "SimLandingErr": round(float(np.mean([x["landing_err_ms"] for x in rows])), 1),
        "SimFlightBiasVideo": round(float(d_video.mean()), 1),
        "SimFlightSDVideo": round(float(d_video.std(ddof=1)), 1),
        "SimVideoSD": round(float((video - true).std(ddof=1)), 1),
        "SimHeightBiasVideo": round(float(dh.mean()), 2),
        "SimHeightSDVideo": round(float(dh.std(ddof=1)), 2),
    }


def experiment_b(specs: list[JumpSpec], seed: int) -> list[dict]:
    out = []
    peaks_800 = None
    for fs in RATES:
        r = run_sets(specs, fs, config_for(fs), seed)
        rows = r["rows"]
        d = np.array([x["flight_node_ms"] - x["flight_true_ms"] for x in rows])
        dh = np.array([x["height_node_cm"] - x["height_true_cm"] for x in rows])
        dt = np.array([x["ttt_node_ms"] - x["ttt_true_ms"] for x in rows])
        dt = dt[np.isfinite(dt)]
        peaks = {x["key"]: x["landing_peak_g"] for x in rows}
        if peaks_800 is None:
            peaks_800 = peaks
        common = [k for k in peaks if k in peaks_800]
        peak_ratio = float(np.mean([peaks[k] / peaks_800[k] for k in common])) if common else float("nan")
        out.append(
            {
                "rate_hz": fs,
                "detected_pct": round(100 * len(rows) / r["attempted"], 1),
                "extra": r["extra"],
                "flight_bias_ms": round(float(d.mean()), 2) if len(d) else None,
                "flight_sd_ms": round(float(d.std(ddof=1)), 2) if len(d) > 1 else None,
                "height_bias_cm": round(float(dh.mean()), 2) if len(dh) else None,
                "height_sd_cm": round(float(dh.std(ddof=1)), 2) if len(dh) > 1 else None,
                "ttt_bias_ms": round(float(dt.mean()), 1) if len(dt) else None,
                "ttt_sd_ms": round(float(dt.std(ddof=1)), 1) if len(dt) > 1 else None,
                "landing_peak_pct_of_800": round(100 * peak_ratio, 1),
            }
        )
    return out


DRY_DAYS, DRY_SETS = 2, 2
DRY_MISS = (0, 1, 3)  # day 1, set 2, 4th jump: the node misses it
DRY_FALSE = (1, 0, 2)  # day 2, set 1: a spurious node trigger after the 3rd jump
DRY_FALSE_FLIGHT_MS = 300.0  # a short hop: inside the detector's plausible range


def experiment_c(seed: int) -> tuple[dict, pd.DataFrame]:
    """S3: the co-test analysis run end to end on a simulated two-day co-test."""
    rng = np.random.default_rng(seed + 7)
    n = DRY_DAYS * DRY_SETS * SET_SIZE
    specs = jump_specs(n, seed + 101)
    rows = []
    true_links = wrong_links = 0
    for d in range(DRY_DAYS):
        for s in range(DRY_SETS):
            k = (d * DRY_SETS + s) * SET_SIZE
            sim = simulate_set(
                specs[k : k + SET_SIZE], SimConfig(fs_hz=NODE_RATE_HZ, seed=seed + 1000 * d + 10 * s)
            )
            found = detect(sim.frames, DetectorConfig(fs_hz=ODR_NOMINAL_HZ)).jumps
            for j in found:
                j.recompute(NODE_RATE_HZ)
            # node jumps as (idx, flight ms), each tagged with the true jump it belongs to
            truth_of = {}
            node = []
            for i, j in enumerate(found):
                mid = (j.takeoff_sample + j.landing_sample) / 2 / NODE_RATE_HZ
                t = next((q for q, tr in enumerate(sim.truth) if tr.takeoff_s < mid < tr.landing_s), None)
                truth_of[i] = t
                node.append((i, 1000 * j.flight_s))
            if (d, s) == DRY_MISS[:2]:
                node = [(i, f) for i, f in node if truth_of[i] != DRY_MISS[2]]
            if (d, s) == DRY_FALSE[:2]:
                after = next(pos for pos, (i, _) in enumerate(node) if truth_of[i] == DRY_FALSE[2])
                node.insert(after + 1, (99, DRY_FALSE_FLIGHT_MS))
                truth_of[99] = None
            # video labels: first frame after take-off and after landing, with a one-frame slip
            video = []
            for tr in sim.truth:
                slip = rng.choice([-1, 0, 0, 0, 0, 1], size=2)
                v_to = math.ceil(tr.takeoff_s * VIDEO_FPS) + int(slip[0])
                v_ld = math.ceil(tr.landing_s * VIDEO_FPS) + int(slip[1])
                video.append(1000 * (v_ld - v_to) / VIDEO_FPS)
            pairs, _ = align(video, node)
            for p in pairs:
                if p.video is not None and p.node is not None:
                    if truth_of.get(p.node) == p.video - 1:
                        true_links += 1
                    else:
                        wrong_links += 1
                rows.append(
                    {
                        "day": f"day{d + 1}",
                        "session": f"d{d + 1}s{s + 1}",
                        "jump": p.video,
                        "node_flight_ms": p.node_ms,
                        "video_flight_ms": p.video_ms,
                        "node_cm": float(height_cm(np.array(p.node_ms))) if p.node_ms is not None else np.nan,
                        "video_cm": float(height_cm(np.array(p.video_ms)))
                        if p.video_ms is not None
                        else np.nan,
                    }
                )
    df = pd.DataFrame(rows)
    det = detection_summary(df)
    paired = df.dropna(subset=["node_cm", "video_cm"])
    ba = bland_altman(paired["node_cm"].to_numpy(), paired["video_cm"].to_numpy())
    cal = day_split_calibration(paired)
    bc = bland_altman(cal["node_corrected"].to_numpy(), cal["video_cm"].to_numpy())
    decision = go_no_go(paired, det.detected, det.attempted, detection=det)
    planted_miss_found = bool(
        (
            (df["session"] == f"d{DRY_MISS[0] + 1}s{DRY_MISS[1] + 1}")
            & (df["jump"] == DRY_MISS[2] + 1)
            & df["node_cm"].isna()
        ).any()
    )
    planted_false_found = bool(
        (
            (df["session"] == f"d{DRY_FALSE[0] + 1}s{DRY_FALSE[1] + 1}")
            & df["video_cm"].isna()
            & (df["node_flight_ms"] == DRY_FALSE_FLIGHT_MS)
        ).any()
    )
    values = {
        "SimDryJumps": det.attempted,
        "SimDryDetected": det.detected,
        "SimDryFalse": det.false,
        "SimDryMissFound": "yes" if planted_miss_found else "no",
        "SimDryFalseFound": "yes" if planted_false_found else "no",
        "SimDryLinksRight": true_links,
        "SimDryLinksWrong": wrong_links,
        "SimDryRecallLo": round(100 * det.recall_ci[0], 1),
        "SimDryRecallHi": round(100 * det.recall_ci[1], 1),
        "SimDryBias": round(ba.bias, 2),
        "SimDrySD": round(ba.sd, 2),
        "SimDryLoALo": round(ba.loa_low, 2),
        "SimDryLoAHi": round(ba.loa_high, 2),
        "SimDryLoAHalfCI": round(ba.loa_high_ci[1] - ba.loa_high, 2),
        "SimDryCalBias": round(bc.bias, 2),
        "SimDryCalSD": round(bc.sd, 2),
        "SimDryGo": "GO" if decision.go else "NO-GO",
    }
    return values, df


NAMES = {800.0: "Eight", 400.0: "Four", 200.0: "Two", 100.0: "One", 50.0: "Fifty"}


def write(values: dict, rates: list[dict], dry: dict | None = None) -> None:
    GENERATED.mkdir(parents=True, exist_ok=True)
    macros = dict(values)
    macros.update(dry or {})
    for row in rates:
        tag = NAMES[row["rate_hz"]]
        macros[f"SimRate{tag}SD"] = row["height_sd_cm"] if row["height_sd_cm"] is not None else "--"
        macros[f"SimRate{tag}Det"] = row["detected_pct"]
        macros[f"SimRate{tag}TttSD"] = row["ttt_sd_ms"] if row["ttt_sd_ms"] is not None else "--"
        macros[f"SimRate{tag}Peak"] = row["landing_peak_pct_of_800"]
    lines = ["% SIMULATION (tools/sim_experiments.py). Design-stage predictions, not measurements."]
    for k, v in sorted(macros.items()):
        lines.append(f"\\newcommand{{\\Hs{k}}}{{{v}}}")
    (GENERATED / "sim_numbers.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (GENERATED / "sim_numbers.json").write_text(
        json.dumps(
            {
                "simulation": True,
                "detector_at_node_settings": values,
                "sample_rate": rates,
                "dry_run": dry or {},
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def figure(rates: list[dict]) -> Path | None:
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib not installed: figure skipped")
        return None
    FIGURES.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.size": 8, "axes.spines.top": False, "axes.spines.right": False})
    ok = [r for r in rates if r["height_sd_cm"] is not None]
    x = [r["rate_hz"] for r in ok]
    y = [r["height_sd_cm"] for r in ok]
    fig, ax = plt.subplots(figsize=(3.5, 2.2))
    ax.plot(x, y, color="#257de0", lw=1.5, marker="o", ms=4)
    for xi, yi, r in zip(x, y, ok, strict=True):
        label = f"{yi:.2f}" + ("" if r["detected_pct"] >= 99.95 else f"\n({r['detected_pct']:.0f}% found)")
        ax.annotate(label, (xi, yi), textcoords="offset points", xytext=(0, 6), ha="center", fontsize=6)
    ax.set_xscale("log")
    ax.set_xticks(x, [f"{int(v)}" for v in x])
    ax.minorticks_off()
    ax.set_ylim(0, max(y) * 1.35)
    ax.set_xlabel("sample rate (Hz)")
    ax.set_ylabel("SD of height error (cm)")
    ax.set_title("Simulation: random height error against sample rate", fontsize=7, loc="left")
    ax.tick_params(labelsize=7)
    fig.tight_layout()
    path = FIGURES / "fig_sim_rate.pdf"
    fig.savefig(path, metadata={"CreationDate": None})
    plt.close(fig)
    return path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--jumps", type=int, default=300, help="simulated jumps (multiple of 6)")
    ap.add_argument("--seed", type=int, default=20261201)
    ap.add_argument("--no-write", action="store_true", help="print only")
    args = ap.parse_args(argv)
    specs = jump_specs(args.jumps - args.jumps % SET_SIZE, args.seed)

    a = experiment_a(specs, args.seed)
    b = experiment_b(specs, args.seed)
    c, _ = experiment_c(args.seed)
    print("SIMULATION, detector at the node's settings (805.2 Hz real, 800 Hz nominal):")
    for k, v in a.items():
        print(f"  {k} = {v}")
    print("SIMULATION, sample rate:")
    for row in b:
        print("  " + "  ".join(f"{k}={v}" for k, v in row.items()))
    print("SIMULATION, S3 dry run of the co-test analysis (tests the code, not the node):")
    for k, v in c.items():
        print(f"  {k} = {v}")
    if not args.no_write:
        write(a, b, c)
        print(f"wrote {(GENERATED / 'sim_numbers.tex').relative_to(REPO)}")
        p = figure(b)
        if p:
            print(f"wrote {p.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
