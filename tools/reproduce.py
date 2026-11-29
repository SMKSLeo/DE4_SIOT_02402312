"""Recompute the report's numbers (and figures) from the published data.

    python tools/reproduce.py                 # numbers and, if matplotlib is installed, figures
    python tools/reproduce.py --no-figures

Reads only data/public/ (the de-identified files described in
data/public/DATASHEET.md), so anyone with the repository can check every
number in the report. Writes

- report/generated/numbers.tex   one LaTeX macro per number (\\HsTE, \\HsBias, ...)
- report/generated/numbers.json  the same values, for checking by eye or in tests
- report/figures/*.pdf           the figures, when matplotlib is available

The report uses the macros instead of typed numbers, so the text, the tables
and the figures cannot disagree. A value whose data do not exist yet (for
example node-vs-video agreement before the first validation day) prints as
"--", and numbers.json says why.
"""

import argparse
import datetime as dt
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "analysis"))

from honestsignal import coverage  # noqa: E402
from honestsignal.agreement import bland_altman, day_split_calibration, go_no_go  # noqa: E402
from honestsignal.constants import JUMPS_PER_SESSION, MONITOR_END, MONITOR_START, VIDEO_FPS, G  # noqa: E402
from honestsignal.reliability import combined_error, mdc, typical_error  # noqa: E402

DATA = REPO / "data" / "public"
GENERATED = REPO / "report" / "generated"
FIGURES = REPO / "report" / "figures"


def history_numbers(h: pd.DataFrame) -> dict:
    inc = h[h["include"] == 1].rename(columns={"date": "session"})
    te = typical_error(inc, value="height_cm", group="session", min_n=3)
    t = float(np.median(inc["flight_ms"])) / 1000.0
    frame_cm = 100.0 * G * t * (1.0 / VIDEO_FPS) / 4.0
    return {
        "MjlJumps": len(h),
        "MjlSessions": h["date"].nunique(),
        "MjlExcluded": int((h["include"] == 0).sum()),
        "MjlFirst": h["date"].min(),
        "MjlLast": h["date"].max(),
        "TE": round(te["te"], 2),
        "TEdof": te["dof"],
        "TEsessions": te["sessions"],
        "CV": round(te["cv_pct"], 1),
        "MDCone": round(mdc(te["te"], 1), 1),
        "MDCsix": round(mdc(te["te"], JUMPS_PER_SESSION), 1),
        "FrameCm": round(frame_cm, 2),
        "_te_exact": te["te"],
    }


def agreement_numbers(jumps: pd.DataFrame, te: float) -> dict:
    """Node vs video on the same jumps (video labels stored under the node set)."""
    v = jumps[jumps["source"] == "video"].set_index(["session", "jump"])
    n = jumps[jumps["source"] == "node"].set_index(["session", "jump"])
    if v.empty:
        return {"_note_agreement": "no video labels attached to node sets yet"}
    pairs = v.join(n, lsuffix="_v", rsuffix="_n", how="left")
    attempted = len(pairs)
    matched = pairs.dropna(subset=["height_cm_n"])
    out = {
        "Attempted": attempted,
        "Detected": len(matched),
        "DetectionPct": round(100 * len(matched) / attempted),
    }
    if len(matched) < 3:
        out["_note_agreement"] = "fewer than three pairs"
        return out
    ba = bland_altman(matched["height_cm_n"].to_numpy(), matched["height_cm_v"].to_numpy())
    bf = bland_altman(matched["flight_ms_n"].to_numpy(), matched["flight_ms_v"].to_numpy())
    per_jump = combined_error(te, ba.sd)
    p = pd.DataFrame(
        {"node_cm": matched["height_cm_n"], "video_cm": matched["height_cm_v"], "day": matched["date_v"]}
    )
    decision = go_no_go(p, detected=len(matched), attempted=attempted)
    if p["day"].nunique() >= 2:
        cal = day_split_calibration(p)
        corrected = bland_altman(cal["node_corrected"].to_numpy(), cal["video_cm"].to_numpy())
        out["SDdiffCal"] = round(corrected.sd, 2)
    out.update(
        {
            "Pairs": len(matched),
            "PairDays": decision.days,
            "Bias": round(ba.bias, 2),
            "BiasLo": round(ba.bias_ci[0], 2),
            "BiasHi": round(ba.bias_ci[1], 2),
            "SDdiff": round(ba.sd, 2),
            "LoALo": round(ba.loa_low, 2),
            "LoAHi": round(ba.loa_high, 2),
            "FlightBias": round(bf.bias, 1),
            "FlightSD": round(bf.sd, 1),
            "Combined": round(per_jump, 2),
            "MDCnode": round(mdc(per_jump, JUMPS_PER_SESSION), 1),
            "GoNoGo": "GO" if decision.go else "NO-GO",
        }
    )
    if not decision.go:
        out["_gonogo_reasons"] = decision.reasons
    return out


def system_numbers(sessions: pd.DataFrame) -> dict:
    node = sessions[sessions["source"] == "node"]
    if node.empty:
        return {"_note_system": "no node sets yet"}
    lat = node["upload_latency_s"].dropna()
    out = {
        "Sets": len(node),
        "OdrMean": round(float(node["odr_measured_hz"].mean()), 2),
        "Overflows": int(node["fifo_overflows"].sum()),
    }
    if not lat.empty:
        out["UploadMedian"] = round(float(lat.median()), 1)
        out["UploadPninetyfive"] = round(float(lat.quantile(0.95)), 1)
    seq = node["seq"].dropna().astype(int).sort_values()
    if len(seq) >= 2:
        out["SeqMissing"] = int(seq.max() - seq.min() + 1 - seq.nunique())
    return out


def coverage_numbers(cov: pd.DataFrame) -> dict:
    """Data completeness over the monitoring week (requirement R8), e.g. CovWhoop = "7/7"."""
    names = {
        "checkin": "Checkin",
        "training": "Training",
        "whoop": "Whoop",
        "node": "Node",
        "video": "Video",
        "decision": "Decision",
    }
    out = {f"Cov{names[s]}": f"{n}/{m}" for s, (n, m) in coverage.completeness(cov).items()}
    out["CovDays"] = len(cov)
    out["CovAllSources"] = coverage.all_sources_days(cov)
    return out


# Macros the report may use before their data exist; they print "--" until then,
# so the report always compiles.
LATER = (
    "Attempted Detected DetectionPct Pairs PairDays Bias BiasLo BiasHi SDdiff SDdiffCal LoALo LoAHi "
    "FlightBias FlightSD Combined MDCnode GoNoGo "
    "Sets OdrMean Overflows UploadMedian UploadPninetyfive SeqMissing "
    "CovCheckin CovTraining CovWhoop CovNode CovVideo CovDecision CovDays CovAllSources"
).split()


def write_numbers(values: dict) -> None:
    GENERATED.mkdir(parents=True, exist_ok=True)
    public = {k: "--" for k in LATER} | {k: v for k, v in values.items() if not k.startswith("_")}
    lines = ["% Generated by tools/reproduce.py from data/public/. Do not edit by hand."]
    for k, v in sorted(public.items()):
        lines.append(f"\\newcommand{{\\Hs{k}}}{{{v}}}")
    (GENERATED / "numbers.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")
    rounded = {k: round(v, 6) if isinstance(v, float) else v for k, v in values.items()}
    (GENERATED / "numbers.json").write_text(
        json.dumps(rounded, indent=2, default=str) + "\n", encoding="utf-8"
    )


def figures(
    h: pd.DataFrame, jumps: pd.DataFrame | None, te: float, cov: pd.DataFrame | None = None
) -> list[Path]:
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib not installed: figures skipped (pip install -e 'analysis[plots]')")
        return []
    FIGURES.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.size": 8, "axes.spines.top": False, "axes.spines.right": False})
    made = []

    # History: every jump, session means, and the 6-jump MDC band around the overall mean.
    fig, ax = plt.subplots(figsize=(3.5, 2.5))
    d = pd.to_datetime(h["date"])
    inc = h["include"] == 1
    ax.scatter(d[inc], h.loc[inc, "height_cm"], s=6, color="#4a6fa5", label="jump")
    ax.scatter(d[~inc], h.loc[~inc, "height_cm"], s=14, marker="x", color="#c0392b", label="excluded")
    means = h[inc].groupby("date")["height_cm"].mean()
    ax.plot(pd.to_datetime(means.index), means.values, color="#1f2d3d", lw=0.8, label="session mean")
    centre = float(h.loc[inc, "height_cm"].mean())
    band = mdc(te, JUMPS_PER_SESSION)
    ax.axhspan(
        centre - band, centre + band, color="#4a6fa5", alpha=0.12, lw=0, label=f"±MDC (6 jumps) {band:.1f} cm"
    )
    ax.set_ylabel("CMJ height (cm)")
    ax.legend(frameon=False, fontsize=6, loc="lower left", bbox_to_anchor=(0, 1.0), ncol=2)
    import matplotlib.dates as mdates

    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    ax.tick_params(labelsize=7)
    fig.tight_layout()
    path = FIGURES / "fig_history.pdf"
    fig.savefig(path, metadata={"CreationDate": None})
    plt.close(fig)
    made.append(path)

    if jumps is not None and not jumps.empty:
        v = jumps[jumps["source"] == "video"].set_index(["session", "jump"])
        n = jumps[jumps["source"] == "node"].set_index(["session", "jump"])
        pairs = v.join(n, lsuffix="_v", rsuffix="_n", how="inner")
        if len(pairs) >= 3:
            a, b = pairs["height_cm_n"].to_numpy(), pairs["height_cm_v"].to_numpy()
            ba = bland_altman(a, b)
            fig, ax = plt.subplots(figsize=(3.5, 2.4))
            ax.scatter((a + b) / 2, a - b, s=10, color="#4a6fa5")
            for y, style in ((ba.bias, "-"), (ba.loa_low, "--"), (ba.loa_high, "--")):
                ax.axhline(y, color="#1f2d3d", lw=0.8, ls=style)
            ax.set_xlabel("mean of node and video (cm)")
            ax.set_ylabel("node − video (cm)")
            fig.tight_layout()
            path = FIGURES / "fig_bland_altman.pdf"
            fig.savefig(path, metadata={"CreationDate": None})
            plt.close(fig)
            made.append(path)

    if cov is not None and cov.to_numpy().any():
        # Which source has data on which day: filled = data, outline = none.
        fig, ax = plt.subplots(figsize=(3.5, 1.5))
        labels = ["check-in", "training", "WHOOP", "node", "video", "decision"]
        for i, src in enumerate(coverage.SOURCES):
            for k, has in enumerate(cov[src].to_numpy()):
                ax.scatter(
                    k,
                    i,
                    s=36,
                    marker="s",
                    color="#257de0" if has else "white",
                    edgecolors="#257de0" if has else "#b0b0b0",
                    linewidths=0.8,
                )
        ax.set_yticks(range(len(labels)), labels)
        ax.set_xticks(range(len(cov)), [pd.Timestamp(d).strftime("%d %b") for d in cov.index], rotation=0)
        ax.invert_yaxis()
        ax.tick_params(labelsize=6, length=0)
        for side in ("left", "bottom"):
            ax.spines[side].set_visible(False)
        fig.tight_layout()
        path = FIGURES / "fig_coverage.pdf"
        fig.savefig(path, metadata={"CreationDate": None})
        plt.close(fig)
        made.append(path)
    return made


def shown(p: Path) -> str:
    return str(p.relative_to(REPO)) if p.is_relative_to(REPO) else str(p)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-figures", action="store_true")
    ap.add_argument("--data", type=Path, default=DATA)
    args = ap.parse_args(argv)

    hist_path = args.data / "cmj_myjumplab_history.csv"
    if not hist_path.exists():
        raise SystemExit(f"{hist_path} not found")
    h = pd.read_csv(hist_path)
    values = history_numbers(h)
    te = values["_te_exact"]
    jumps = pd.read_csv(args.data / "cmj_jumps.csv") if (args.data / "cmj_jumps.csv").exists() else None
    if jumps is not None:
        values.update(agreement_numbers(jumps, te))
    if (args.data / "cmj_sessions.csv").exists():
        values.update(system_numbers(pd.read_csv(args.data / "cmj_sessions.csv")))
    cov = coverage.daily_coverage(
        coverage.load_tables(args.data),
        dt.date.fromisoformat(MONITOR_START),
        dt.date.fromisoformat(MONITOR_END),
    )
    if cov.to_numpy().any():
        values.update(coverage_numbers(cov))
    values = {k: v for k, v in values.items() if not (isinstance(v, float) and math.isnan(v))}
    write_numbers(values)
    print(f"wrote {shown(GENERATED / 'numbers.tex')}")
    for k, v in sorted(values.items()):
        if not k.startswith("_"):
            print(f"  \\Hs{k} = {v}")
    if not args.no_figures:
        for p in figures(h, jumps, te, cov):
            print(f"wrote {shown(p)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
