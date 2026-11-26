"""Physics-consistent synthetic CMJ data for a waist-worn IMU.

Used to test the detector and the phase analysis, and to demo the pipeline
without personal data. It verifies the *implementation*; agreement with
reality is established against 240 fps video (docs/validation.md).

Model per jump (vertical ground reaction force F, in body weights):

    quiet stance      F = 1 (+ sway)
    unweighting       F = 1 - Au sin^2(pi t / Tu)            (velocity goes negative)
    braking+propulsion F = 1 + Ah sin(pi t / Th)
    release           F = (1 + cos(pi t / Tr)) / 2            (F -> 0 at take-off)
    flight            F = 0                                   (duration T = 2 v_to / g)
    landing           F = Al (t/tau) e^(1 - t/tau) + (1 - e^(-t/tau_s))

Ah is solved from impulse-momentum so the take-off velocity v_to = g T / 2
matches the requested flight time, and Al so the landing impulse stops the
fall. The pelvis tilts forward by up to ``tilt_deg`` during the
countermovement and half that on landing; the sensor sees the specific force
rotated into its own (mounting-rotated) frame, and the gyroscope sees the tilt
rate. Not modelled: tangential and centripetal acceleration of the sacrum on
its arc, soft-tissue motion beyond a damped "strap wobble", air drag.
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass, field

import numpy as np

from .constants import ACC_LSB_PER_G, GYR_LSB_PER_DPS, G


@dataclass
class JumpSpec:
    flight_s: float = 0.62
    unweight_s: float = 0.35
    unweight_depth: float = 0.6
    hump_s: float = 0.45
    release_s: float = 0.05
    tilt_deg: float = 25.0
    landing_tau_s: float = 0.035
    landing_step_tau_s: float = 0.05
    quiet_before_s: float = 3.0
    rest_after_s: float = 4.0

    @property
    def takeoff_velocity(self) -> float:
        return G * self.flight_s / 2.0

    @property
    def height_cm(self) -> float:
        return 100.0 * G * self.flight_s**2 / 8.0

    def hump_amplitude(self) -> float:
        # -Au*Tu/2 + Ah*2*Th/pi - Tr/2 = v_to / g
        return (
            (self.takeoff_velocity / G + self.unweight_depth * self.unweight_s / 2 + self.release_s / 2)
            * np.pi
            / (2 * self.hump_s)
        )

    def landing_amplitude(self) -> float:
        # Al*tau*e - tau_s = v_to / g
        return (self.takeoff_velocity / G + self.landing_step_tau_s) / (self.landing_tau_s * np.e)


@dataclass
class SimConfig:
    fs_hz: float = 800.0  # the sensor's true sample rate (may differ from nominal)
    acc_noise_g: float = 0.003
    gyr_noise_dps: float = 0.15
    sway_g: float = 0.004
    wobble_g: float = 0.05
    mount_rpy_deg: tuple[float, float, float] = (-90.0, 4.0, 7.0)
    seed: int = 1


@dataclass
class JumpTruth:
    onset_s: float
    unweight_end_s: float  # velocity minimum
    braking_end_s: float  # velocity crosses zero (lowest point)
    takeoff_s: float
    landing_s: float
    flight_s: float
    height_cm: float
    takeoff_velocity: float


@dataclass
class SimResult:
    frames: np.ndarray  # (N, 6) int16: gx, gy, gz, ax, ay, az
    fs_hz: float
    truth: list[JumpTruth] = field(default_factory=list)

    @property
    def t(self) -> np.ndarray:
        return np.arange(len(self.frames)) / self.fs_hz


def _rot_x(a):
    c, s = np.cos(a), np.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


def _rot_y(a):
    c, s = np.cos(a), np.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def _rot_z(a):
    c, s = np.cos(a), np.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def mount_matrix(rpy_deg) -> np.ndarray:
    """Sensor-to-body rotation from roll, pitch, yaw in degrees."""
    r, p, y = np.radians(rpy_deg)
    return _rot_z(y) @ _rot_y(p) @ _rot_x(r)


def _jump_profile(spec: JumpSpec, t: np.ndarray):
    """F/BW, tilt (rad) and tilt rate (rad/s) at times t relative to onset."""
    tu, th, tr, tf = spec.unweight_s, spec.hump_s, spec.release_s, spec.flight_s
    t1, t2 = tu, tu + th
    t3 = t2 + tr  # take-off
    t4 = t3 + tf  # landing
    ah, al = spec.hump_amplitude(), spec.landing_amplitude()
    f = np.ones_like(t)
    m = (t >= 0) & (t < t1)
    f[m] = 1 - spec.unweight_depth * np.sin(np.pi * t[m] / tu) ** 2
    m = (t >= t1) & (t < t2)
    f[m] = 1 + ah * np.sin(np.pi * (t[m] - t1) / th)
    m = (t >= t2) & (t < t3)
    f[m] = 0.5 * (1 + np.cos(np.pi * (t[m] - t2) / tr))
    m = (t >= t3) & (t < t4)
    f[m] = 0.0
    m = t >= t4
    u = t[m] - t4
    f[m] = al * (u / spec.landing_tau_s) * np.exp(1 - u / spec.landing_tau_s) + (
        1 - np.exp(-u / spec.landing_step_tau_s)
    )

    tilt = np.zeros_like(t)
    rate = np.zeros_like(t)
    amax = np.radians(spec.tilt_deg)
    span = t2  # forward tilt over unweighting + braking/propulsion
    m = (t >= 0) & (t < span)
    tilt[m] = amax * np.sin(np.pi * t[m] / span) ** 2
    rate[m] = amax * np.pi / span * np.sin(2 * np.pi * t[m] / span)
    land_span = 0.6
    m = (t >= t4) & (t < t4 + land_span)
    u = t[m] - t4
    tilt[m] = 0.5 * amax * np.sin(np.pi * u / land_span) ** 2
    rate[m] = 0.5 * amax * np.pi / land_span * np.sin(2 * np.pi * u / land_span)
    return f, tilt, rate, (t1, t2, t3, t4)


def _braking_end(spec: JumpSpec) -> float:
    """Time after onset where the vertical velocity crosses zero (numerical)."""
    dt = 1e-5
    t = np.arange(0, spec.unweight_s + spec.hump_s, dt)
    f, *_ = _jump_profile(spec, t)
    v = np.cumsum((f - 1) * G) * dt
    after = np.nonzero((t > spec.unweight_s) & (v >= 0))[0]
    return float(t[after[0]]) if after.size else float("nan")


def simulate_set(specs: list[JumpSpec], cfg: SimConfig | None = None) -> SimResult:
    """Simulate one set of jumps as raw BMI270 frames."""
    cfg = cfg or SimConfig()
    rng = np.random.default_rng(cfg.seed)
    total = sum(
        s.quiet_before_s + s.unweight_s + s.hump_s + s.release_s + s.flight_s + s.rest_after_s for s in specs
    )
    n = int(total * cfg.fs_hz)
    t = np.arange(n) / cfg.fs_hz
    force = np.ones(n)
    tilt = np.zeros(n)
    rate = np.zeros(n)
    wobble = np.zeros((n, 3))
    truth: list[JumpTruth] = []
    cursor = 0.0
    for spec in specs:
        onset = cursor + spec.quiet_before_s
        end = onset + spec.unweight_s + spec.hump_s + spec.release_s + spec.flight_s + spec.rest_after_s
        m = (t >= onset) & (t < end)
        f, a, w, (t1, t2, t3, t4) = _jump_profile(spec, t[m] - onset)
        force[m], tilt[m], rate[m] = f, a, w
        # Strap wobble after take-off and after landing (damped oscillations).
        for start, freq, amp, tau in (
            (onset + t3, 18.0, cfg.wobble_g, 0.15),
            (onset + t4, 25.0, 6 * cfg.wobble_g, 0.05),
        ):
            mm = (t >= start) & (t < start + 6 * tau)
            u = t[mm] - start
            direction = rng.normal(size=3)
            direction /= np.linalg.norm(direction)
            wobble[mm] += np.outer(amp * np.sin(2 * np.pi * freq * u) * np.exp(-u / tau), direction)
        truth.append(
            JumpTruth(
                onset_s=onset,
                unweight_end_s=onset + t1,
                braking_end_s=onset + _braking_end(spec),
                takeoff_s=onset + t3,
                landing_s=onset + t4,
                flight_s=spec.flight_s,
                height_cm=spec.height_cm,
                takeoff_velocity=spec.takeoff_velocity,
            )
        )
        cursor = end

    # Quiet-stance sway: slow vertical force fluctuation and small tilt.
    sway = cfg.sway_g * (np.sin(2 * np.pi * 0.27 * t + 0.3) + 0.6 * np.sin(2 * np.pi * 1.9 * t + 1.1))
    contact = force > 0.05
    force = force + np.where(contact, sway, 0.0)
    sway_tilt = np.radians(0.8) * np.sin(2 * np.pi * 0.35 * t)
    sway_rate = np.radians(0.8) * 2 * np.pi * 0.35 * np.cos(2 * np.pi * 0.35 * t)
    tilt = tilt + sway_tilt
    rate = rate + sway_rate

    # Sensor-to-world rotation R_ws = R_y(tilt) R_mount, so a world vector v is
    # seen by the sensor as R_mount^T R_y(tilt)^T v (row-vector form: v' R_mount).
    r_mount = mount_matrix(cfg.mount_rpy_deg)
    body_force = np.stack([-np.sin(tilt) * force, np.zeros(n), np.cos(tilt) * force], axis=1)
    acc = body_force @ r_mount
    body_rate = np.stack([np.zeros(n), np.degrees(rate), np.zeros(n)], axis=1)  # about the tilt axis
    gyr = body_rate @ r_mount
    acc += wobble + rng.normal(scale=cfg.acc_noise_g, size=(n, 3))
    gyr += rng.normal(scale=cfg.gyr_noise_dps, size=(n, 3))
    raw = np.empty((n, 6), dtype=np.int16)
    raw[:, 0:3] = np.clip(np.round(gyr * GYR_LSB_PER_DPS), -32768, 32767)
    raw[:, 3:6] = np.clip(np.round(acc * ACC_LSB_PER_G), -32768, 32767)
    return SimResult(frames=raw, fs_hz=cfg.fs_hz, truth=truth)


def typical_set(
    n_jumps: int = 6, mean_height_cm: float = 52.0, sd_cm: float = 1.7, seed: int = 1
) -> list[JumpSpec]:
    """A plausible set: heights scattered by the athlete's typical error, varied technique."""
    rng = np.random.default_rng(seed)
    specs = []
    for _ in range(n_jumps):
        h = rng.normal(mean_height_cm, sd_cm) / 100.0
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


def write_csv(path: str, frames: np.ndarray) -> None:
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["gx", "gy", "gz", "ax", "ay", "az"])
        w.writerows(frames.tolist())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Simulate one set of CMJ as raw BMI270 frames.")
    ap.add_argument("--jumps", type=int, default=6)
    ap.add_argument("--height", type=float, default=52.0, help="mean jump height (cm)")
    ap.add_argument("--fs", type=float, default=800.0, help="true sensor sample rate (Hz)")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--csv", help="write frames as CSV (gx,gy,gz,ax,ay,az)")
    ap.add_argument("--hsr", help="write an HSR1 raw file with one window per jump")
    args = ap.parse_args(argv)
    res = simulate_set(
        typical_set(args.jumps, args.height, seed=args.seed), SimConfig(fs_hz=args.fs, seed=args.seed)
    )
    if args.csv:
        write_csv(args.csv, res.frames)
    if args.hsr:
        from .rawfile import RawWindow, write_hsr

        windows = []
        for k, tr in enumerate(res.truth, start=1):
            first = int((tr.onset_s - 1.0) * res.fs_hz)
            last = int((tr.landing_s + 1.0) * res.fs_hz)
            windows.append(RawWindow(jump_index=k, flags=0, first_frame=first, frames=res.frames[first:last]))
        write_hsr(args.hsr, windows, odr_hz=res.fs_hz, total_frames=len(res.frames))
    for k, tr in enumerate(res.truth, start=1):
        print(
            f"jump {k}: take-off {tr.takeoff_s:.3f} s, "
            f"flight {tr.flight_s * 1000:.1f} ms, {tr.height_cm:.1f} cm"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
