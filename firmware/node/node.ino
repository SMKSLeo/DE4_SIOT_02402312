// SPDX-License-Identifier: MIT
// HonestSignal sensing node (M5StickS3, waist-worn).
//
// One set of countermovement jumps per KEY1 press:
//
//   KEY1   beep + white flash (video sync), stand still 3 s (calibration)
//   jump   each jump is detected on the node; the screen shows its height
//          and time to take-off, "?" when a quality check failed
//   KEY2   voids the last jump (for example after a stumble)
//   KEY1   ends the set: double beep + flash, the set is saved to flash and
//          uploaded over HTTPS (Wi-Fi hotspot); failed uploads are retried
//
// The BMI270 runs at 800 Hz (+/-16 g, +/-2000 dps) and is read through its
// FIFO, so sample timing comes from the sensor clock. Each set measures the
// sensor's real sample rate against the ESP32 crystal and converts flight
// times with it. Raw data around every jump is kept in PSRAM and uploaded in
// the HSR1 format (docs/data-format.md) for offline re-analysis.
//
// Status: v0.1, compiled in CI, awaiting hardware validation against 240 fps
// video (docs/validation.md). Detector thresholds are tuned on the first
// validation sessions.

#include <M5Unified.h>

#include "node_app.h"

void setup() { node::setup(); }

void loop() { node::loop(); }
