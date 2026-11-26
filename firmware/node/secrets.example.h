// SPDX-License-Identifier: MIT
// Template for secrets.h. Copy this file to secrets.h in the same folder and
// fill in your values. secrets.h is git-ignored and must never be committed.
// The self-test uses the same names, so one secrets.h can be copied into both
// sketch folders.
#pragma once

// iPhone hotspot: turn on "Maximise Compatibility" so it offers 2.4 GHz.
#define HS_WIFI_SSID "your-hotspot-name"
#define HS_WIFI_PASSWORD "your-hotspot-password"

// Supabase Edge Functions (see server/README.md):
//   https://<project-ref>.supabase.co/functions/v1/device-ingest
//   https://<project-ref>.supabase.co/functions/v1/device-raw
// Leave empty to keep every set queued on the node.
#define HS_INGEST_URL ""
#define HS_RAW_URL ""

// Device identity. Create the token with tools/new_device_token.py; the
// database stores only its SHA-256 hash.
#define HS_DEVICE_ID "hs-node-01"
#define HS_DEVICE_TOKEN ""
