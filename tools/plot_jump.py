"""Plot one jump's raw waveform from a node .hsr file, with phases and node/video events.

    python tools/plot_jump.py data/private/<set>.hsr                       # jump 1
    python tools/plot_jump.py data/private/<set>.hsr --jump 3 --video 2215 2368 --flash 128
    python tools/plot_jump.py data/private/<set>.hsr --overlay             # all jumps, aligned at take-off

Download the set's raw file from Supabase Storage (bucket raw-imu) into
data/private/ (git-ignored: raw IMU data are not published). The figure goes
to report/figures/ and contains no raw values that identify anyone.

Top panel: acceleration magnitude |a| with the 0.35 g flight threshold, the
phases from honestsignal.phases (unweighting, braking, propulsion, flight)
and the take-off and landing found by the node's detector (the same code as
the firmware, run again here). Bottom panel: vertical velocity from
gyro-aided orientation and integration, zero at movement onset.

--video TAKEOFF LANDING takes the frame numbers you chose in My Jump Lab
(240 fps). With --flash F, the frame where the node's white flash appears,
video events are placed on the node's clock (flash = start of the set). Without
it, the video landing is aligned with the node landing, so the plot shows the
flight-time difference only.

The script prints the numbers it plots, including the take-off and landing as
set frame numbers: they should match takeoff_frame and landing_frame in
cmj_jumps.
"""

import argparse
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "analysis"))

from honestsignal.constants import VIDEO_FPS  # noqa: E402
from honestsignal.detector import DetectorConfig, detect  # noqa: E402
from honestsignal.phases import analyse_phases, vertical_kinematics  # noqa: E402
from honestsignal.rawfile import RawFile, RawWindow, read_hsr  # noqa: E402

FIGURES = REPO / "report" / "figures"
NODE = "#257de0"  # categorical slot 1 (validated palette, dataviz skill)
VIDEO = "#f47230"  # categorical slot 2
INK = "#3a3a3a"
MUTED = "#8a8a8a"
BANDS = ("#efefef", "#e2e2e2")  # alternating phase bands, named by direct labels


def find_jump(raw: RawFile, w: RawWindow):
    """The jump in this window, found by the detector at the set's measured rate."""
    found = detect(w.frames, DetectorConfig(fs_hz=raw.odr_hz)).jumps
    if not found:
        raise SystemExit(f"jump {w.jump_index}: the detector found no jump in the raw window")
    # The window is cut around one jump; if a second one starts inside it, keep the longest flight.
    return max(found, key=lambda j: j.flight_s)


def video_events(args, raw: RawFile, w: RawWindow, j) -> tuple[float, float] | None:
    """Video take-off and landing as window sample positions, or None."""
    if not args.video:
        return None
    to_f, ld_f = args.video
    if args.flash is not None:
        to_s = (to_f - args.flash) / args.fps * raw.odr_hz - w.first_frame
        ld_s = (ld_f - args.flash) / args.fps * raw.odr_hz - w.first_frame
        return to_s, ld_s
    flight_samples = (ld_f - to_f) / args.fps * raw.odr_hz
    return j.landing_sample - flight_samples, j.landing_sample


def plot_one(args, raw: RawFile, w: RawWindow, out: Path) -> None:
    import matplotlib.pyplot as plt

    fs = raw.odr_hz
    acc = w.acc_g(raw.acc_lsb_per_g)
    gyr = w.gyr_dps(raw.gyr_lsb_per_dps)
    mag = np.linalg.norm(acc, axis=1)
    j = find_jump(raw, w)
    t0 = j.takeoff_sample
    t = (np.arange(len(mag)) - t0) / fs
    to_t, ld_t = 0.0, (j.landing_sample - t0) / fs

    print(
        f"set {raw.session_id[:8]}  jump {w.jump_index}  rate {fs:.3f} Hz  "
        f"window frames {w.first_frame}+{len(mag)}"
    )
    print(
        f"node: take-off frame {w.first_frame + j.takeoff_sample:.2f}, landing frame "
        f"{w.first_frame + j.landing_sample:.2f}, flight {1000 * j.flight_s:.2f} ms, "
        f"height {j.height_cm:.2f} cm, flags 0x{j.flags:04X}"
    )

    phases = None
    if j.onset_sample >= 0:
        onset = int(j.onset_sample)
        phases = analyse_phases(acc, gyr, fs, onset, j.takeoff_sample, j.landing_sample)
        v, _, _ = vertical_kinematics(acc, gyr, fs, onset, j.landing_sample)
        tv = (np.arange(len(v)) + onset - t0) / fs
        ms = {k: 1000 * getattr(phases, f"{k}_s") for k in ("unweighting", "braking", "propulsion")}
        print(
            f"phases: unweighting {ms['unweighting']:.0f} ms, braking {ms['braking']:.0f} ms, "
            f"propulsion {ms['propulsion']:.0f} ms; take-off velocity {phases.takeoff_velocity:.2f} m/s "
            f"(impulse height {phases.impulse_height_cm:.1f} cm); "
            f"peak trunk tilt {phases.peak_tilt_deg:.0f} deg"
        )
    else:
        print("no movement onset found: phases and velocity not drawn")

    vid = video_events(args, raw, w, j)
    if vid is not None:
        vto_t, vld_t = (vid[0] - t0) / fs, (vid[1] - t0) / fs
        v_flight = 1000 * (args.video[1] - args.video[0]) / args.fps
        print(
            f"video: flight {v_flight:.2f} ms; node - video {1000 * j.flight_s - v_flight:+.2f} ms; "
            f"take-off {1000 * (to_t - vto_t):+.1f} ms, landing {1000 * (ld_t - vld_t):+.1f} ms "
            + ("(on the flash clock)" if args.flash is not None else "(aligned at landing)")
        )

    plt.rcParams.update({"font.size": 8, "axes.spines.top": False, "axes.spines.right": False})
    n_rows = 2 if phases is not None else 1
    fig, axes = plt.subplots(
        n_rows, 1, figsize=(3.5, 3.3 if n_rows == 2 else 2.0), sharex=True, squeeze=False
    )
    ax = axes[0, 0]

    # Phase bands with direct labels (identity by text, not by colour).
    if phases is not None:
        onset_t = (j.onset_sample - t0) / fs
        edges = [
            ("unweight", onset_t, onset_t + phases.unweighting_s),
            ("brake", onset_t + phases.unweighting_s, onset_t + phases.unweighting_s + phases.braking_s),
            (
                "propel",
                onset_t + phases.unweighting_s + phases.braking_s,
                (phases.takeoff_refined_sample - t0) / fs,
            ),
            ("flight", to_t, ld_t),
        ]
        for k, (name, a, b) in enumerate(edges):
            for row in axes[:, 0]:
                row.axvspan(a, b, color=BANDS[k % 2], lw=0, zorder=0)
            # Alternate heights so the labels of short phases do not collide.
            ax.text(
                (a + b) / 2,
                1.0 + 0.09 * (k % 2),
                name,
                transform=ax.get_xaxis_transform(),
                ha="center",
                va="bottom",
                fontsize=6,
                color=MUTED,
            )

    ax.plot(t, mag, color=INK, lw=0.8, zorder=2)
    ax.axhline(0.35, color=MUTED, lw=0.6, ls=":", zorder=1)
    ax.set_ylabel("|a| (g)")
    lines = [ax.axvline(to_t, color=NODE, lw=1.0, zorder=3, label="node take-off / landing")]
    ax.axvline(ld_t, color=NODE, lw=1.0, zorder=3)
    if vid is not None:
        lines.append(ax.axvline(vto_t, color=VIDEO, lw=1.0, ls="--", zorder=3, label="video (240 fps)"))
        ax.axvline(vld_t, color=VIDEO, lw=1.0, ls="--", zorder=3)
    ax.legend(handles=lines, frameon=False, fontsize=6, loc="upper left")

    if phases is not None:
        bx = axes[1, 0]
        bx.plot(tv, v, color=INK, lw=0.8, zorder=2)
        bx.axhline(0, color=MUTED, lw=0.5, zorder=1)
        bx.axvline(to_t, color=NODE, lw=1.0, zorder=3)
        bx.axvline(ld_t, color=NODE, lw=1.0, zorder=3)
        if vid is not None:
            bx.axvline(vto_t, color=VIDEO, lw=1.0, ls="--", zorder=3)
            bx.axvline(vld_t, color=VIDEO, lw=1.0, ls="--", zorder=3)
        bx.set_ylabel("vertical v (m/s)")
        left = onset_t - 0.3
    else:
        left = -1.5
    axes[-1, 0].set_xlabel("time from node take-off (s)")
    axes[-1, 0].set_xlim(left, ld_t + 0.4)
    for row in axes[:, 0]:
        row.tick_params(labelsize=7)
    ax.text(
        0.99,
        0.35,
        "0.35 g",
        transform=ax.get_yaxis_transform(),
        ha="right",
        va="bottom",
        fontsize=6,
        color=MUTED,
    )
    fig.tight_layout()
    fig.savefig(out, metadata={"CreationDate": None})
    plt.close(fig)
    print(f"wrote {out.relative_to(REPO) if out.is_relative_to(REPO) else out}")


def plot_overlay(raw: RawFile, out: Path) -> None:
    import matplotlib.pyplot as plt

    fs = raw.odr_hz
    plt.rcParams.update({"font.size": 8, "axes.spines.top": False, "axes.spines.right": False})
    fig, ax = plt.subplots(figsize=(3.5, 2.0))
    flights = []
    for w in raw.windows:
        mag = np.linalg.norm(w.acc_g(raw.acc_lsb_per_g), axis=1)
        j = find_jump(raw, w)
        flights.append(1000 * j.flight_s)
        ax.plot((np.arange(len(mag)) - j.takeoff_sample) / fs, mag, color=INK, lw=0.6, alpha=0.6)
    ax.axhline(0.35, color=MUTED, lw=0.6, ls=":")
    ax.axvline(0, color=NODE, lw=1.0)
    ax.text(0.02, 0.97, "node take-off", transform=ax.get_xaxis_transform(), va="top", fontsize=6, color=INK)
    ax.set_xlim(-1.6, 1.2)
    ax.set_xlabel("time from node take-off (s)")
    ax.set_ylabel("|a| (g)")
    spread = np.std(flights, ddof=1) if len(flights) > 1 else 0.0
    ax.set_title(
        f"{len(flights)} jumps, flight {np.mean(flights):.0f} ± {spread:.0f} ms",
        fontsize=7,
        color=INK,
        loc="left",
    )
    ax.tick_params(labelsize=7)
    fig.tight_layout()
    fig.savefig(out, metadata={"CreationDate": None})
    plt.close(fig)
    print(f"{len(flights)} jumps: flight " + ", ".join(f"{f:.1f}" for f in flights) + " ms")
    print(f"wrote {out.relative_to(REPO) if out.is_relative_to(REPO) else out}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("hsr", type=Path)
    ap.add_argument("--jump", type=int, default=1, help="jump number within the set (default 1)")
    ap.add_argument(
        "--video", type=float, nargs=2, metavar=("TAKEOFF", "LANDING"), help="video frame numbers"
    )
    ap.add_argument("--flash", type=float, help="video frame of the node's flash at the start of the set")
    ap.add_argument("--fps", type=float, default=VIDEO_FPS)
    ap.add_argument("--overlay", action="store_true", help="all jumps of the set, aligned at take-off")
    ap.add_argument("--out", type=Path, help="output file (default report/figures/fig_waveform*.pdf)")
    args = ap.parse_args(argv)

    try:
        import matplotlib

        matplotlib.use("Agg")
    except ImportError:
        raise SystemExit("matplotlib is needed: pip install -e 'analysis[plots]'") from None

    raw = read_hsr(args.hsr)
    if not raw.windows:
        raise SystemExit("the file has no jump windows")
    FIGURES.mkdir(parents=True, exist_ok=True)
    if args.overlay:
        plot_overlay(raw, args.out or FIGURES / "fig_waveform_overlay.pdf")
        return 0
    w = next((w for w in raw.windows if w.jump_index == args.jump), None)
    if w is None:
        raise SystemExit(f"no jump {args.jump}; the file has jumps {[w.jump_index for w in raw.windows]}")
    plot_one(args, raw, w, args.out or FIGURES / "fig_waveform.pdf")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
