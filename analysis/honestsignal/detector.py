"""Python reference implementation of the on-device CMJ detector.

Mirrors ``firmware/node/src/hs_core/cmj_detector.cpp`` step for step,
including its single-precision arithmetic where the C++ uses ``float``, so
the two can be cross-checked on the same raw data
(``tests/test_cross_check.py``). Use it to re-run detection on uploaded raw
windows, or to tune thresholds offline before changing the firmware.

Signal: |a|, the magnitude of the accelerometer's specific force in g, which
is independent of how the node sits on the belt, finds each jump. Since v2
(9 Dec 2026) the take-off and landing are then refined on the vertical
component (:func:`refine_vertical`): against 120 fps video the node rocked on
the belt for ~0.15 s after take-off and before landing, which kept |a| above
the threshold and made v1 read flight time ~0.2 s short.

    quiet stance  |a| ~ 1 g with a small SD -> baseline for this jump
    onset         |a| leaves the baseline by max(0.05 g, 5 SD) for 15 ms
    take-off      |a| < 0.35 g for 10 ms (free fall); interpolated crossing
    landing       |a| >= 0.35 g for 3 samples or >= 1.5 g; interpolated crossing

Flight time gives height by h = g t^2 / 8 (flight-time method, as My Jump Lab).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntFlag

import numpy as np

from .constants import ACC_LSB_PER_G, GYR_LSB_PER_DPS, G

F32 = np.float32


class JumpFlag(IntFlag):
    CLIP_ACC = 1 << 0
    CLIP_GYR = 1 << 1
    NO_QUIET = 1 << 2
    NO_ONSET = 1 << 3
    FLIGHT_RANGE = 1 << 4
    WEAK_PROPULSION = 1 << 5
    NO_IMPACT = 1 << 6
    FIFO_OVERFLOW = 1 << 7
    GRAVITY_ODD = 1 << 8
    VOIDED = 1 << 9


CRITICAL_FLAGS = (
    JumpFlag.CLIP_ACC | JumpFlag.FLIGHT_RANGE | JumpFlag.NO_IMPACT | JumpFlag.FIFO_OVERFLOW | JumpFlag.VOIDED
)

CLIP_RAW = 32700


@dataclass
class DetectorConfig:
    fs_hz: float = 800.0
    flight_threshold_g: float = 0.35
    takeoff_confirm: int = 8
    landing_confirm: int = 3
    min_flight_s: float = 0.20
    max_flight_s: float = 1.00
    quiet_window_s: float = 0.50
    quiet_sd_max_g: float = 0.05
    quiet_mean_tol_g: float = 0.10
    onset_min_g: float = 0.05
    onset_k_sd: float = 5.0
    onset_persist: int = 12
    onset_refine_k_sd: float = 2.0
    search_back_s: float = 3.0
    min_ttt_s: float = 0.20
    propulsion_min_g: float = 1.30
    impact_min_g: float = 2.00
    impact_window_s: float = 0.15
    refractory_s: float = 0.50
    # v2 (9 Dec 2026): refine take-off and landing on the vertical component.
    refine_vertical: bool = True
    refine_tail_s: float = 0.30  # wait this long after the |a| landing for the impact
    flight_offset_s: float = 0.028  # constant offset against 120 fps video (6-jump dev set, 9 Dec)


def height_from_flight_cm(flight_s: float) -> float:
    """Flight-time method, g = 9.81 m/s^2, in single precision like the node."""
    f = F32(flight_s)
    return float(F32(100.0) * F32(G) * f * f / F32(8.0))


@dataclass
class Jump:
    index: int
    takeoff_sample: float
    landing_sample: float
    onset_sample: float  # < 0 when not found
    propulsion_peak_g: float
    unweight_min_g: float
    landing_peak_g: float
    quiet_mean_g: float
    quiet_sd_g: float
    flags: int
    confidence: float
    flight_s: float = 0.0
    height_cm: float = 0.0
    ttt_s: float = 0.0
    rsi_mod: float = 0.0
    flight_offset_s: float = 0.0  # subtracted from the event interval (0 when not refined)
    refined: bool = False  # events refined on the vertical component (v2)

    def recompute(self, fs_hz: float) -> None:
        fs = float(F32(fs_hz))
        self.flight_s = float(F32((self.landing_sample - self.takeoff_sample) / fs - self.flight_offset_s))
        self.height_cm = height_from_flight_cm(self.flight_s)
        if self.onset_sample >= 0:
            self.ttt_s = float(F32((self.takeoff_sample - self.onset_sample) / fs))
            self.rsi_mod = (
                float(F32(F32(self.height_cm) / F32(100.0)) / F32(self.ttt_s)) if self.ttt_s > 0 else 0.0
            )
        else:
            self.ttt_s = 0.0
            self.rsi_mod = 0.0

    @property
    def critical(self) -> bool:
        return bool(self.flags & CRITICAL_FLAGS)


class CmjDetector:
    """Streaming detector; feed one sample at a time with :meth:`push_magnitude`."""

    RING = 4096

    def __init__(self, cfg: DetectorConfig | None = None):
        self.cfg = cfg or DetectorConfig()
        self.reset()

    # -- state -----------------------------------------------------------------
    def reset(self) -> None:
        self.ring = np.ones(self.RING, dtype=np.float32)
        self.raw = np.zeros((self.RING, 6), dtype=np.int16)
        self.raw_ok = True  # False once a sample arrives without its raw frame
        self.n = 0
        self.state = "ground"
        self.prev = F32(1.0)
        self.below = 0
        self.above = 0
        self.cross_down = 0.0
        self.cross_up = 0.0
        self.takeoff = 0.0
        self.landing = 0.0
        self.impact_end = 0
        self.impact_peak = F32(0.0)
        self.armed = True
        self.last_landing = -1e9
        self.last_clip_acc = -1
        self.last_clip_gyr = -1
        self.jump_count = 0
        self.rejected = 0
        self.jumps: list[Jump] = []

    def _at(self, i: int) -> np.float32:
        return self.ring[i % self.RING]

    # -- streaming ---------------------------------------------------------------
    def push_frame(self, frame) -> Jump | None:
        """frame = (gx, gy, gz, ax, ay, az) raw int16 counts."""
        ax, ay, az = (F32(v) / F32(ACC_LSB_PER_G) for v in frame[3:6])
        m = np.sqrt(ax * ax + ay * ay + az * az, dtype=np.float32)
        clip_acc = any(v >= CLIP_RAW or v <= -CLIP_RAW for v in frame[3:6])
        clip_gyr = any(v >= CLIP_RAW or v <= -CLIP_RAW for v in frame[0:3])
        return self.push_magnitude(m, clip_acc, clip_gyr, raw=frame)

    def push_magnitude(
        self, m, clipped_acc: bool = False, clipped_gyr: bool = False, raw=None
    ) -> Jump | None:
        c = self.cfg
        m = F32(m)
        n = self.n
        self.ring[n % self.RING] = m
        if raw is None:
            self.raw_ok = False
        else:
            self.raw[n % self.RING] = np.asarray(raw, dtype=np.int16)
        if clipped_acc:
            self.last_clip_acc = n
        if clipped_gyr:
            self.last_clip_gyr = n
        thr = F32(c.flight_threshold_g)
        fs = F32(c.fs_hz)
        done: Jump | None = None

        if self.state == "ground":
            if not self.armed:
                if m >= thr:
                    self.armed = True
            elif m < thr:
                if self.below == 0:
                    if n == 0 or self.prev <= m:
                        self.cross_down = float(n)
                    else:
                        self.cross_down = float(n) - 1.0 + float((self.prev - thr) / (self.prev - m))
                if self.below < 0xFFFF:
                    self.below += 1
                if self.below >= c.takeoff_confirm and self.cross_down - self.last_landing >= float(
                    F32(c.refractory_s) * fs
                ):
                    self.takeoff = self.cross_down
                    self.above = 0
                    self.state = "flight"
            else:
                self.below = 0

        elif self.state == "flight":
            if m >= thr:
                if self.above == 0:
                    if self.prev >= m:
                        self.cross_up = float(n)
                    else:
                        self.cross_up = float(n) - 1.0 + float((thr - self.prev) / (m - self.prev))
                self.above += 1
                if self.above >= c.landing_confirm or m >= F32(1.5):
                    if self.cross_up - self.takeoff < float(F32(c.min_flight_s) * fs):
                        self.rejected += 1
                        self.state = "ground"
                        self.below = 0
                    else:
                        self.landing = self.cross_up
                        self.impact_peak = m
                        wait = c.impact_window_s
                        if c.refine_vertical and self.raw_ok and c.refine_tail_s > wait:
                            wait = c.refine_tail_s
                        self.impact_end = n + int(F32(wait) * fs)
                        self.state = "impact"
            else:
                self.above = 0
                if float(n) - self.takeoff > float(F32(c.max_flight_s) * fs * F32(1.5)):
                    self.rejected += 1
                    self.state = "ground"
                    self.below = 0
                    self.armed = False

        elif self.state == "impact":
            if m > self.impact_peak:
                self.impact_peak = m
            if n >= self.impact_end:
                done = self._finalise()
                self.state = "ground"
                self.below = 0
                self.above = 0

        self.prev = m
        self.n += 1
        return done

    # -- post-landing analysis -----------------------------------------------------
    def _find_onset(self, start: int, stop: int, mu: float, sd: float) -> int:
        c = self.cfg
        thr = max(float(F32(c.onset_min_g)), float(F32(c.onset_k_sd)) * sd)
        refine = max(0.01, float(F32(c.onset_refine_k_sd)) * sd)
        run = 0
        for k in range(start, stop):
            if abs(float(self._at(k)) - mu) > thr:
                run += 1
                if run >= c.onset_persist:
                    j = k + 1 - run
                    while j > start and abs(float(self._at(j - 1)) - mu) > refine:
                        j -= 1
                    return j
            else:
                run = 0
        return -1

    def _window_stats(self, end: int, w: int) -> tuple[float, float]:
        vals = self.ring[np.arange(end - w, end) % self.RING].astype(np.float64)
        s = float(vals.sum())
        ss = float((vals * vals).sum())
        mean = s / w
        var = (ss - w * mean * mean) / (w - 1)
        return mean, (var**0.5 if var > 0 else 0.0)

    def _finalise(self) -> Jump:
        c = self.cfg
        fs = F32(c.fs_hz)
        self.last_landing = self.landing
        flags = 0
        i_to = int(self.takeoff)
        oldest = self.n + 1 - self.RING if self.n + 1 > self.RING else 0
        back = int(F32(c.search_back_s) * fs)
        search_start = i_to - back if (i_to > back and i_to - back > oldest) else oldest
        w = int(F32(c.quiet_window_s) * fs)

        quiet_found = False
        quiet_start = search_start
        base_start = -1
        mu, sd = 1.0, 0.02
        if i_to > search_start + w:
            # Scan windows ending at e = i_to, i_to-1, ... (same order as the C++).
            e = i_to
            while True:
                mean, sdev = self._window_stats(e, w)
                if sdev < float(F32(c.quiet_sd_max_g)) and abs(F32(mean - 1.0)) < F32(c.quiet_mean_tol_g):
                    quiet_found, quiet_start, mu, sd = True, e - w, mean, sdev
                    base_start = e - w
                    break
                if e - w <= search_start:
                    break
                e -= 1
        if not quiet_found:
            flags |= JumpFlag.NO_QUIET
        quiet_mean, quiet_sd = mu, sd

        onset = self._find_onset(quiet_start, i_to, mu, sd)
        if quiet_found and onset >= 0:
            margin = int(F32(0.05) * fs)
            if onset > search_start + w + margin:
                end2 = onset - margin
                mean2, sd2 = self._window_stats(end2, w)
                if sd2 < float(F32(c.quiet_sd_max_g)) and abs(F32(mean2 - 1.0)) < F32(c.quiet_mean_tol_g):
                    mu, sd = mean2, sd2
                    quiet_mean, quiet_sd = mu, sd
                    base_start = end2 - w
                    onset = self._find_onset(end2 - w, i_to, mu, sd)
        if quiet_found and abs(F32(mu - 1.0)) > F32(0.05):
            flags |= JumpFlag.GRAVITY_ODD
        onset_sample = -1.0
        if onset >= 0 and self.takeoff - onset >= float(F32(c.min_ttt_s) * fs):
            onset_sample = float(onset)
        else:
            flags |= JumpFlag.NO_ONSET

        one_second = int(fs)
        start = int(onset_sample) if onset_sample >= 0 else (i_to - one_second if i_to > one_second else 0)
        seg = self.ring[np.arange(max(start, oldest), i_to + 1) % self.RING]
        peak = float(seg.max()) if seg.size else 0.0
        trough = float(seg.min()) if seg.size else 99.0
        if peak < F32(c.propulsion_min_g):
            flags |= JumpFlag.WEAK_PROPULSION
        if self.impact_peak < F32(c.impact_min_g):
            flags |= JumpFlag.NO_IMPACT
        clip_from = int(onset_sample) if onset_sample >= 0 else start
        if self.last_clip_acc >= clip_from:
            flags |= JumpFlag.CLIP_ACC
        if self.last_clip_gyr >= clip_from:
            flags |= JumpFlag.CLIP_GYR

        takeoff, landing, offset, refined = self.takeoff, self.landing, 0.0, False
        if c.refine_vertical and self.raw_ok and quiet_found and onset_sample >= 0 and base_start >= oldest:
            idx = np.arange(base_start, self.n + 1)
            r = refine_vertical(
                self.raw[idx % self.RING],
                w,
                int(onset_sample) - base_start,
                i_to - base_start,
                int(self.landing) - base_start,
                int(F32(c.refine_tail_s) * fs),
                float(c.flight_threshold_g),
                float(fs),
            )
            if r.impact_g < c.impact_min_g:
                flags |= JumpFlag.NO_IMPACT
            if r.takeoff is None or r.landing is None or r.landing <= r.takeoff:
                flags |= JumpFlag.FLIGHT_RANGE
            else:
                takeoff, landing = base_start + r.takeoff, base_start + r.landing
                offset, refined = float(c.flight_offset_s), True

        jump = Jump(
            index=self.jump_count + 1,
            takeoff_sample=takeoff,
            landing_sample=landing,
            onset_sample=onset_sample,
            propulsion_peak_g=peak,
            unweight_min_g=trough,
            landing_peak_g=float(self.impact_peak),
            quiet_mean_g=float(F32(quiet_mean)),
            quiet_sd_g=float(F32(quiet_sd)),
            flags=0,
            confidence=0.0,
            flight_offset_s=offset,
            refined=refined,
        )
        jump.recompute(c.fs_hz)
        if jump.flight_s < 0.25 or jump.flight_s > 0.95:
            flags |= JumpFlag.FLIGHT_RANGE
        checks = [
            JumpFlag.NO_QUIET,
            JumpFlag.NO_ONSET,
            JumpFlag.FLIGHT_RANGE,
            JumpFlag.WEAK_PROPULSION,
            JumpFlag.NO_IMPACT,
            JumpFlag.CLIP_ACC | JumpFlag.CLIP_GYR,
        ]
        jump.flags = int(flags)
        jump.confidence = float(F32(sum(0 if flags & ch else 1 for ch in checks)) / F32(6.0))
        self.jump_count += 1
        self.jumps.append(jump)
        return jump


@dataclass
class Refinement:
    takeoff: float | None  # window samples, interpolated
    landing: float | None
    impact_g: float  # peak vertical specific force after the |a| landing


def refine_vertical(
    frames: np.ndarray, w: int, onset: int, i_to: int, i_ld: int, tail: int, thr: float, fs: float
) -> Refinement:
    """Take-off and landing on the vertical component of specific force (v2).

    frames: raw frames from the start of the quiet-stance window (index 0) to
    the current sample. The first ``w`` samples give the gravity direction; the
    gyroscope then tracks the node's attitude, so rocking of the node on the
    belt, which is mostly not vertical, drops out. Take-off is the first
    crossing below ``thr`` after the propulsion peak (the largest vertical value
    between onset and the |a| take-off); landing is the last crossing above
    ``thr`` before the impact peak (the largest vertical value within ``tail``
    samples of the |a| landing). Mirrors CmjDetector::refineVertical in C++.
    """
    acc = frames[:, 3:6].astype(np.float64) / ACC_LSB_PER_G
    gyr = np.radians(frames[:, 0:3].astype(np.float64) / GYR_LSB_PER_DPS) / fs
    g0 = acc[:w].mean(axis=0)
    g_norm = float(np.linalg.norm(g0))
    u = g0 / g_norm
    c = u[2]
    if c < -0.999999:
        q = np.array([0.0, 1.0, 0.0, 0.0])
    else:
        q = np.array([1.0 + c, u[1], -u[0], 0.0])  # shortest arc u -> +Z
        q /= np.linalg.norm(q)
    peak, peak_k = -1e9, -1
    tk = None
    last_up = None
    ld = None
    imp, prev = -1e9, None
    end = min(len(frames) - 1, i_ld + tail)
    for k in range(0, end + 1):
        qw, qx, qy, qz = q
        a = acc[k]
        fz = (
            2 * (qx * qz - qy * qw) * a[0]
            + 2 * (qy * qz + qx * qw) * a[1]
            + (1 - 2 * (qx * qx + qy * qy)) * a[2]
        ) / g_norm
        if k >= onset:
            if k <= i_to and fz > peak:
                peak, peak_k, tk, last_up = fz, k, None, None
            elif prev is not None and k > peak_k >= 0:
                if tk is None and prev >= thr > fz:
                    tk = (k - 1) + (prev - thr) / (prev - fz)
                elif tk is not None and prev < thr <= fz:
                    last_up = (k - 1) + (thr - prev) / (fz - prev)
            if k >= i_ld and fz > imp:
                imp, ld = fz, last_up
        prev = fz
        wx, wy, wz = gyr[k]
        ang = np.sqrt(wx * wx + wy * wy + wz * wz)
        if ang > 0:
            s_ = np.sin(ang / 2) / ang
            dq = (np.cos(ang / 2), wx * s_, wy * s_, wz * s_)
            q = np.array(
                [
                    qw * dq[0] - qx * dq[1] - qy * dq[2] - qz * dq[3],
                    qw * dq[1] + qx * dq[0] + qy * dq[3] - qz * dq[2],
                    qw * dq[2] - qx * dq[3] + qy * dq[0] + qz * dq[1],
                    qw * dq[3] + qx * dq[2] - qy * dq[1] + qz * dq[0],
                ]
            )
            q /= np.linalg.norm(q)
    return Refinement(takeoff=tk, landing=ld, impact_g=float(imp))


@dataclass
class DetectionResult:
    jumps: list[Jump] = field(default_factory=list)
    samples: int = 0
    rejected: int = 0


def detect(frames: np.ndarray, cfg: DetectorConfig | None = None) -> DetectionResult:
    """Run the detector over an (N, 6) array of raw frames (gx, gy, gz, ax, ay, az)."""
    det = CmjDetector(cfg)
    frames = np.asarray(frames)
    acc = frames[:, 3:6].astype(np.float32) / F32(ACC_LSB_PER_G)
    mag = np.sqrt((acc * acc).sum(axis=1, dtype=np.float32), dtype=np.float32)
    clip_acc = (np.abs(frames[:, 3:6].astype(np.int32)) >= CLIP_RAW).any(axis=1)
    clip_gyr = (np.abs(frames[:, 0:3].astype(np.int32)) >= CLIP_RAW).any(axis=1)
    for i in range(len(mag)):
        det.push_magnitude(mag[i], bool(clip_acc[i]), bool(clip_gyr[i]), raw=frames[i])
    return DetectionResult(jumps=det.jumps, samples=det.n, rejected=det.rejected)
