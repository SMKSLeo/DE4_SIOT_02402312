"""Node-vs-video validation report (go/no-go, 2026-11-30).

Input: a CSV of paired jumps with columns
    day, session, jump, node_cm, video_cm, node_flight_ms, video_flight_ms
(one row per aligned entry: node columns empty when the node missed a jump,
video columns empty when the node triggered with no jump on the video).

    hs-validate pairs.csv

Prints detection rate, Bland-Altman statistics before and after the
leave-one-day-out bias correction, the resulting per-jump error and the
6-jump minimal detectable change, and the go/no-go decision.
"""

from __future__ import annotations

import argparse
import sys

import pandas as pd

from .agreement import bland_altman, day_split_calibration, detection_summary, go_no_go
from .constants import JUMPS_PER_SESSION, TE_WITHIN_SESSION_CM
from .reliability import combined_error, mdc


def report(pairs_all: pd.DataFrame) -> str:
    det = detection_summary(pairs_all)
    attempted, detected = det.attempted, det.detected
    pairs = pairs_all.dropna(subset=["node_cm", "video_cm"])
    lines = [
        f"jumps on video: {attempted}, detected by node: {detected}, false triggers: {det.false} "
        f"over {det.sets} sets",
        f"recall {det.recall:.1%} (exact 95% CI {det.recall_ci[0]:.1%} to {det.recall_ci[1]:.1%}), "
        f"precision {det.precision:.1%} "
        f"(exact 95% CI {det.precision_ci[0]:.1%} to {det.precision_ci[1]:.1%}), F1 {det.f1:.3f}; "
        f"worst set {det.min_set_share:.0%} detected, most false triggers in a set {det.max_set_false}",
    ]
    ba = bland_altman(pairs["node_cm"].to_numpy(), pairs["video_cm"].to_numpy())
    lines.append(
        f"raw agreement:  bias {ba.bias:+.2f} cm (95% CI {ba.bias_ci[0]:+.2f} to {ba.bias_ci[1]:+.2f}), "
        f"SD {ba.sd:.2f} cm, LoA {ba.loa_low:+.2f} to {ba.loa_high:+.2f} cm, "
        f"proportional slope {ba.slope:+.3f} (p={ba.slope_p:.2f}), r={ba.r:.3f}"
    )
    if pairs["day"].nunique() >= 2:
        cal = day_split_calibration(pairs)
        bc = bland_altman(cal["node_corrected"].to_numpy(), cal["video_cm"].to_numpy())
        lines.append(
            f"after leave-one-day-out bias correction: bias {bc.bias:+.2f} cm, SD {bc.sd:.2f} cm, "
            f"LoA {bc.loa_low:+.2f} to {bc.loa_high:+.2f} cm"
        )
    per_jump = combined_error(TE_WITHIN_SESSION_CM, ba.sd)
    lines.append(
        f"per-jump error with the node: sqrt({TE_WITHIN_SESSION_CM:.2f}^2 + {ba.sd:.2f}^2) "
        f"= {per_jump:.2f} cm; "
        f"{JUMPS_PER_SESSION}-jump MDC = {mdc(per_jump, JUMPS_PER_SESSION):.2f} cm "
        f"(video alone: {mdc(TE_WITHIN_SESSION_CM, JUMPS_PER_SESSION):.2f} cm)"
    )
    decision = go_no_go(pairs, detected, attempted, detection=det)
    lines.append("GO" if decision.go else "NO-GO: " + "; ".join(decision.reasons))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pairs_csv")
    args = ap.parse_args(argv)
    print(report(pd.read_csv(args.pairs_csv)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
