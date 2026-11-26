// SPDX-License-Identifier: MIT
// Self-test settings. Nothing here is secret; secrets go in secrets.h.
#pragma once

#define HS_SELFTEST_VERSION "selftest-0.1.0"

// I2C clock for BMI270 transactions (the sensor supports up to 1 MHz; the
// internal bus also carries the PM1 power chip and the audio codec).
#define HS_I2C_FREQ_HZ 400000UL

// Speaker volume 0-255. M5Stack advises staying below ~75 % on battery.
#define HS_SPEAKER_VOLUME 64

// Pass/fail limits (docs/protocol.md, "Day-one self-test").
#define HS_GRAVITY_TOLERANCE_G 0.05f   // |mean |a| - 1 g| must be below this
#define HS_STILL_SD_MAX_G 0.02f        // node must be still during the gravity check
#define HS_FACE_ON_AXIS_G 0.85f        // a face counts when its axis reads > this
#define HS_FACE_OFF_AXIS_G 0.35f       // ... and the other two axes read < this
#define HS_ODR_TOLERANCE 0.01f         // measured rate within 1 % of 800 Hz
#define HS_RATE_TEST_SECONDS 10
#define HS_SHAKE_TEST_SECONDS 5
#define HS_WIFI_TIMEOUT_MS 20000UL
#define HS_NTP_TIMEOUT_MS 15000UL
#define HS_HTTP_TIMEOUT_MS 15000UL
#define HS_ENDURANCE_MIN_MINUTES 30

// Debug only: skip TLS certificate verification. Keep at 0.
#define HS_TLS_INSECURE_FOR_DEBUG 0
