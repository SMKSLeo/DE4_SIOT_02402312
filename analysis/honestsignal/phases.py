"""CMJ phase analysis from a raw IMU window: gyro-aided orientation and
impulse-momentum integration.

The node reports flight time, height and time to take-off. Phase durations
need vertical velocity, which needs the *vertical* acceleration. A waist IMU
tilts forward by 15-35 deg during the countermovement, so projecting onto a
fixed axis mixes gravity into the signal (1 - cos 30 deg = 0.13 g, about
0.5 m/s of velocity error over 0.4 s). Here the orientation is tracked:

1. Quiet stance before onset gives the gravity direction in the sensor frame;
   the initial attitude rotates it onto world +Z (yaw is irrelevant).
2. Gyroscope rates are integrated as quaternions over the short jump window
   (gyro bias drift over ~2 s is negligible).
3. The specific force is rotated into the world frame; dividing its vertical
   component by the quiet-stance |g| removes the accelerometer gain error.
4. Net vertical acceleration (f_z / |g| - 1) g is integrated from onset
   (v = 0) to take-off.

Phases follow the force-plate convention (McMahon et al. 2018):
unweighting ends at the velocity minimum, braking ends where velocity crosses
zero (lowest point), propulsion runs from there to take-off. The take-off
velocity gives an impulse-momentum height v^2 / 2g, an independent check on
the flight-time height.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .constants import G


@dataclass
class PhaseResult:
    unweighting_s: float
    braking_s: float
    propulsion_s: float
    takeoff_velocity: float  # m/s
    impulse_height_cm: float
    depth_cm: float  # lowest centre-of-mass displacement (negative = down)
    peak_tilt_deg: float
    takeoff_refined_sample: float  # take-off from the ballistic apex, in window samples


def _quat_mul(q, r):
    w1, x1, y1, z1 = q
    w2, x2, y2, z2 = r
    return np.array(
        [
            w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2,
            w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
            w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
            w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2,
        ]
    )


def _quat_to_matrix(q):
    w, x, y, z = q
    return np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
    )


def _align_to_z(g_sensor: np.ndarray) -> np.ndarray:
    """Quaternion rotating the unit vector g_sensor onto +Z (shortest arc)."""
    u = g_sensor / np.linalg.norm(g_sensor)
    z = np.array([0.0, 0.0, 1.0])
    c = float(np.dot(u, z))
    if c < -0.999999:
        return np.array([0.0, 1.0, 0.0, 0.0])  # 180 deg about X
    axis = np.cross(u, z)
    q = np.array([1.0 + c, *axis])
    return q / np.linalg.norm(q)


def world_vertical(
    acc_g: np.ndarray,
    gyr_dps: np.ndarray,
    fs_hz: float,
    quiet: slice,
    track: bool = True,
    remove_gyro_bias: bool = False,
):
    """Vertical specific force (in units of quiet-stance |g|) and tilt angle per sample.

    acc_g, gyr_dps: (n, 3) arrays in sensor axes. quiet: samples of still standing.
    With track=False the orientation is frozen at the quiet-stance attitude
    (fixed-axis projection), for comparison. Gyro bias is not removed by
    default: half a second of quiet stance also contains real postural sway,
    and a typical BMI270 bias (< 0.5 deg/s) adds < 1 deg over a jump.
    """
    g_vec = acc_g[quiet].mean(axis=0)
    g_norm = float(np.linalg.norm(g_vec))
    gyro_bias = gyr_dps[quiet].mean(axis=0) if remove_gyro_bias else np.zeros(3)
    q = _align_to_z(g_vec)
    up0 = _quat_to_matrix(q)[2, :]  # world +Z seen in sensor axes at the start
    dt = 1.0 / fs_hz
    n = len(acc_g)
    fz = np.empty(n)
    tilt = np.empty(n)
    for i in range(n):
        rot = _quat_to_matrix(q)
        fz[i] = (rot @ acc_g[i])[2] / g_norm
        # Tilt: angle between today's "up" (in sensor axes) and the quiet-stance "up".
        tilt[i] = np.degrees(np.arccos(np.clip(float(rot[2, :] @ up0), -1.0, 1.0)))
        if track:
            w = np.radians(gyr_dps[i] - gyro_bias) * dt  # rotation vector over one sample (body frame)
            angle = float(np.linalg.norm(w))
            if angle > 0:
                dq = np.array([np.cos(angle / 2), *(np.sin(angle / 2) * w / angle)])
                q = _quat_mul(q, dq)
                q /= np.linalg.norm(q)
    return fz, tilt


def vertical_kinematics(
    acc_g: np.ndarray,
    gyr_dps: np.ndarray,
    fs_hz: float,
    onset: int,
    landing: float,
    quiet_s: float = 0.5,
    track: bool = True,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Vertical velocity v (m/s) and displacement s (m) from onset to landing, and tilt (deg).

    v[k] and s[k] belong to window sample onset + k (both zero at onset);
    tilt covers the window up to just after landing. The quiet stance used for
    the gravity direction is the quiet_s seconds ending 50 ms before onset.
    """
    q0 = max(0, onset - int(round((quiet_s + 0.05) * fs_hz)))
    q1 = max(q0 + 10, onset - int(round(0.05 * fs_hz)))
    i_ld = int(np.floor(landing))
    fz, tilt = world_vertical(acc_g[: i_ld + 2], gyr_dps[: i_ld + 2], fs_hz, slice(q0, q1), track=track)
    a = (fz - 1.0) * G
    dt = 1.0 / fs_hz
    seg = a[onset : i_ld + 1]
    v = np.concatenate([[0.0], np.cumsum(0.5 * (seg[1:] + seg[:-1]) * dt)])
    s = np.concatenate([[0.0], np.cumsum(0.5 * (v[1:] + v[:-1]) * dt)])
    return v, s, tilt


def analyse_phases(
    acc_g: np.ndarray,
    gyr_dps: np.ndarray,
    fs_hz: float,
    onset: int,
    takeoff: float,
    landing: float,
    quiet_s: float = 0.5,
    track: bool = True,
) -> PhaseResult:
    """Phase analysis for one jump; onset, takeoff and landing are sample indices in the window.

    The detected take-off (threshold crossing) comes slightly early, so the
    take-off velocity is not read there. In flight the trunk is ballistic, so
    velocity falls linearly through zero at the apex, half-way through the
    flight. With the sharp landing as the end point, the apex time gives the
    take-off velocity v_to = g (t_landing - t_apex) and a refined take-off
    time 2 t_apex - t_landing, which is used for the propulsion phase.
    """
    i_to = int(np.floor(takeoff))
    i_ld = int(np.floor(landing))
    dt = 1.0 / fs_hz
    v, s, tilt = vertical_kinematics(acc_g, gyr_dps, fs_hz, onset, landing, quiet_s=quiet_s, track=track)

    # Apex: first downward zero crossing of velocity after the detected take-off.
    k_to = i_to - onset
    apex = float(i_ld)
    for k in range(max(k_to, 1), len(v)):
        if v[k - 1] > 0 >= v[k]:
            apex = onset + (k - 1) + v[k - 1] / (v[k - 1] - v[k])
            break
    v_to = G * (landing - apex) * dt
    takeoff_refined = 2 * apex - landing

    pre = v[: k_to + 1]
    k_min = int(np.argmin(pre))
    after = np.nonzero(pre[k_min:] >= 0)[0]
    k_zero = k_min + int(after[0]) if after.size else k_to
    return PhaseResult(
        unweighting_s=k_min * dt,
        braking_s=(k_zero - k_min) * dt,
        propulsion_s=(takeoff_refined - onset - k_zero) * dt,
        takeoff_velocity=float(v_to),
        impulse_height_cm=100.0 * v_to * abs(v_to) / (2 * G),
        depth_cm=100.0 * float(s[: k_to + 1].min()),
        peak_tilt_deg=float(tilt[onset : i_to + 1].max()),
        takeoff_refined_sample=float(takeoff_refined),
    )
