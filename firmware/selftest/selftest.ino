// SPDX-License-Identifier: MIT
// HonestSignal - day-one self-test for the M5StickS3 sensing node.
//
// Runs the eight checks in docs/protocol.md before the node is used for any
// measurement. One check per screen:
//
//   1 IMU config   BMI270 found, ranges and rates read back as written
//   2 Gravity      lying still, |a| = 1.00 g within 5 %
//   3 Six faces    each sensor axis reads +1 g and -1 g
//   4 Sample rate  FIFO frames counted for 10 s against the ESP32 clock
//   5 Shake        peak acceleration and rotation, clipping warning
//   6 Wi-Fi + time joins the phone hotspot and syncs the clock (NTP)
//   7 Upload       posts this result to the server over HTTPS
//   8 Battery      charge level; optional 30-minute endurance run
//
// Buttons: KEY1 (BtnA) starts a check or moves on, KEY2 (BtnB) repeats it.
// Every result is printed to the serial monitor (115200 baud); the last
// screen prints a one-line JSON summary starting with HS_SELFTEST_JSON.
//
// The BMI270 is driven through M5Unified's internal I2C bus. M5.begin()
// resets the sensor and uploads its configuration blob; this sketch then
// sets the node configuration (+/-16 g, +/-2000 dps, 800 Hz, FIFO) itself.

#include <M5Unified.h>

#include "selftest_app.h"

void setup() { selftest::setup(); }

void loop() { selftest::loop(); }
