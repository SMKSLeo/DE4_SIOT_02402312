# ADR 0002: BMI270 at ±16 g, ±2000 °/s, 800 Hz, FIFO read-out

Status: accepted, 2026-11-25 (sample rate provisional until the decimation study)

## Context

Jump height from flight time is h = g·t²/8, so timing resolution sets height resolution:
dh = g·t·dt/4. At a 650 ms flight, one 240 fps video frame (4.17 ms) is 0.66 cm. Landings
produce several g at the sacrum. The course's tennis example used the MPU-6050 power-on
default (±2 g, ±250 °/s) and clipped.

## Decision

- Accelerometer ±16 g (2048 LSB/g), gyroscope ±2000 °/s (16.4 LSB/°/s).
- 800 Hz output data rate, normal filter (3 dB cut-off about 343 Hz, below the 400 Hz
  Nyquist frequency), performance mode.
- Headerless FIFO with gyro and accel frames; the ESP32 empties it in 192-byte bursts.
- Every set measures the real rate (frames / ESP32-timed duration) and uses it.

## Consequences

- 1.25 ms per sample = 0.2 cm of height: finer than video.
- Clipping is checked per sample and flagged per jump.
- 9.6 kB/s of raw data: a 6-minute set fits in PSRAM (3.5 MB); windows around jumps
  (about 35 kB per jump) are kept and uploaded.
- 1600 Hz would halve the step again at twice the data; whether 800 Hz is more than
  needed will be tested by decimating recorded data (docs/validation.md §5).
