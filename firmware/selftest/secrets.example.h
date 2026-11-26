// SPDX-License-Identifier: MIT
// Template for secrets.h. Copy this file to secrets.h in the same folder and
// fill in your values. secrets.h is git-ignored and must never be committed.
// Without secrets.h the sketch still builds and the network checks report SKIP.
#pragma once

// iPhone hotspot: turn on "Maximise Compatibility" so it offers 2.4 GHz.
#define HS_WIFI_SSID "your-hotspot-name"
#define HS_WIFI_PASSWORD "your-hotspot-password"

// Supabase Edge Function that receives device events, for example
// https://<project-ref>.supabase.co/functions/v1/device-ingest
// Leave empty to skip the upload check.
#define HS_INGEST_URL ""

// Device identity. The token is created with tools/new_device_token.py;
// only its SHA-256 hash is stored in the database.
#define HS_DEVICE_ID "hs-node-01"
#define HS_DEVICE_TOKEN ""
