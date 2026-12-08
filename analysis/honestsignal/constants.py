"""Shared constants, with where each number comes from.

Personal noise figures are estimated from the athlete's own historical data
(My Jump Lab, 2026-09-04 to 2026-11-17) and are re-estimated as new data
arrives; see docs/validation.md.
"""

G = 9.81
"""Gravitational acceleration (m/s^2). My Jump Lab uses 9.81: heights recomputed
from its flight times with this value match its CSV exactly."""

ACC_LSB_PER_G = 2048.0
"""BMI270 at +/-16 g."""

GYR_LSB_PER_DPS = 16.4
"""BMI270 at +/-2000 deg/s (datasheet sensitivity)."""

ODR_NOMINAL_HZ = 800.0
"""Configured IMU output data rate. Each set measures the real rate."""

VIDEO_FPS = 240.0
"""My Jump Lab slow-motion recording rate."""

TE_WITHIN_SESSION_CM = 1.69
"""Typical error between jumps within a session, video (My Jump Lab), pooled
over sessions with at least three jumps, excluding the flagged 69.82 cm jump
(suspected labelling error). Hopkins (2000) method."""

JUMPS_PER_SESSION = 6
"""PZP protocol: 2 sets x 3 CMJ after the RAMP warm-up."""

NODE_GO_SD_CM = 2.0
"""Go/no-go criterion (2026-11-30): SD of node-minus-video height differences."""

NODE_GO_DETECTION = 5 / 6
"""R1: every set must have at least 5 of its 6 video jumps detected by the node."""

NODE_GO_MAX_FALSE_PER_SET = 1
"""R1: at most one node trigger per set with no jump on the video."""
"""Go/no-go criterion: at least 5 of 6 jumps detected automatically."""

MONITOR_START = "2026-11-29"
MONITOR_END = "2026-12-05"
"""The monitoring week (inclusive): every source is expected daily, the node
and video on test days. Completeness is reported over this period."""
