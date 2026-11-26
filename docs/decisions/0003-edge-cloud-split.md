# ADR 0003: What runs on the node and what runs in the cloud

Status: accepted, 2026-11-26

## Decision

On the node: FIFO read-out, the streaming CMJ detector (take-off, landing, onset,
flight time, height, time to take-off, RSImod, peaks), quality flags, the measured sample
rate, the raw recorder and the upload queue.

In the cloud and offline: phase analysis (gyro-aided orientation, impulse-momentum
integration, unweighting/braking/propulsion), calibration against video, baselines,
fusion with check-ins, training load and WHOOP, the dashboard.

## Why

- Feedback after each jump must not depend on the network (gyms have poor coverage).
- The detector works on |a|, so it does not need orientation and is cheap enough to run
  at 800 Hz on the ESP32.
- Phase analysis needs orientation tracking and is easier to improve in Python; the raw
  windows make every set re-analysable without re-flashing.
- One algorithm, two implementations: the C++ detector and its Python reference are
  cross-checked in CI, so offline re-analysis gives the same answer as the node.
