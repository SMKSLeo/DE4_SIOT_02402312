// SPDX-License-Identifier: MIT
// Node settings. Nothing here is secret; secrets go in secrets.h.
#pragma once

#define HS_NODE_VERSION "node-0.2.0"  // 0.2.0: detector v2 (vertical refinement)

// Bus and sensor
#define HS_I2C_FREQ_HZ 400000UL
#define HS_FIFO_CHUNK_FRAMES 16      // frames per I2C burst (192 bytes)

// Recording
#define HS_MAX_SET_SECONDS 360       // raw capture limit per set (PSRAM: 3.5 MB at 800 Hz)
#define HS_MAX_JUMPS_PER_SET 24
#define HS_ODR_FALLBACK_HZ 805.3f     // this node's rate in overflow-free sets (9 Dec 2026)
#define HS_CALIBRATION_SECONDS 3     // quiet stance after KEY1
#define HS_CALIBRATION_SD_MAX_G 0.05f
#define HS_WINDOW_BEFORE_ONSET_S 1.0f   // raw kept before movement onset
#define HS_WINDOW_BEFORE_TAKEOFF_S 2.5f // used when no onset was found
#define HS_WINDOW_AFTER_LANDING_S 1.0f  // raw kept after landing

// Network
#define HS_WIFI_CONNECT_TIMEOUT_MS 15000UL
#define HS_HTTP_TIMEOUT_MS 20000UL
#define HS_RETRY_INTERVAL_MS 60000UL // queued uploads retried this often when idle
#define HS_RAW_MAX_BYTES (4UL * 1024UL * 1024UL)

// User interface
#define HS_SPEAKER_VOLUME 64          // keep low on battery
#define HS_DIM_AFTER_MS 60000UL
#define HS_BRIGHTNESS_ON 160
#define HS_BRIGHTNESS_DIM 30
#define HS_LOW_BATTERY_PCT 15

// Debug only: skip TLS certificate verification. Keep at 0.
#define HS_TLS_INSECURE_FOR_DEBUG 0
