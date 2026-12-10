# Architecture

HonestSignal has four layers. Each one has a single job and a defined interface,
so each can be tested on its own.

```mermaid
flowchart LR
  subgraph Sense["1 · Sensing (edge)"]
    IMU["BMI270 IMU<br/>±16 g · ±2000 °/s · 800 Hz<br/>2 KB FIFO"] --> MCU["ESP32-S3 (M5StickS3)<br/>CMJ detector · quality flags<br/>store-and-forward (LittleFS)"]
    MCU -. screen + beep .-> ATH(("Athlete"))
  end
  subgraph Net["2 · Transport"]
    HOT["iPhone hotspot<br/>2.4 GHz"]
  end
  subgraph Cloud["3 · Storage and API (Supabase)"]
    EF["Edge Functions<br/>device-ingest · device-raw<br/>whoop-webhook · whoop-oauth"]
    PG[("Postgres + RLS")]
    ST[("Storage: raw-imu")]
    REST["REST API<br/>published_cmj_daily"]
  end
  subgraph Ctx["Context sources"]
    WH["WHOOP API v2<br/>webhooks + daily pull"]
    VID["My Jump Lab<br/>120 fps video labels"]
    FORM["Check-in and<br/>training-log forms"]
  end
  subgraph App["4 · Analysis and decision"]
    PY["honestsignal (Python)<br/>noise model · baselines · fusion"]
    DASH["Streamlit dashboard<br/>coach decision log"]
    COACH(("Coach"))
  end
  MCU -- "HTTPS (TLS verified)<br/>device token" --> HOT --> EF
  EF --> PG
  EF --> ST
  WH -- "HMAC-signed webhook" --> EF
  VID --> PG
  FORM --> PG
  PG --> PY --> DASH --> COACH
  PG --> REST
  GH["GitHub Actions<br/>daily 09:30"] --> WH
```

## Data flow for one test session

1. **Capture.** KEY1 starts a set: beep and white flash (the video sync marker), then
   3 s of quiet stance. The BMI270 fills its FIFO at 800 Hz; the ESP32 reads it every
   few milliseconds, so sample timing never depends on Wi-Fi or the display.
2. **Edge processing.** Each frame goes to the PSRAM recorder and to the streaming CMJ
   detector (`firmware/node/src/hs_core/cmj_detector.cpp`). A detected jump gives an
   immediate height and time to take-off on screen, with quality flags.
3. **Persist first.** KEY1 ends the set. The node measures the set's real sample rate
   against its crystal, rescales every flight time, and writes the session JSON and
   the raw windows (HSR1, `docs/data-format.md`) to flash before any upload.
4. **Upload.** Over the phone hotspot, HTTPS with server-certificate verification
   against pinned public roots, authenticated by a per-device token. Failed uploads
   stay queued and are retried; the server upserts by the node-generated session UUID,
   so retries never duplicate data.
5. **Context.** The athlete pastes the usual morning check-in into a form; the training
   log is filled after each session; WHOOP pushes signed webhooks and a daily job
   re-pulls the last three days (webhooks can be missed or duplicated).
6. **Decision support.** The dashboard compares each domain with the athlete's own
   noise and the training plan, and records the coach's decision with what was on screen.

## Why these choices

| Decision | Choice | Reason |
| --- | --- | --- |
| Sensor range | ±16 g, ±2000 °/s | Landing impacts at the hip reach several g; the course's tennis example kept the ±2 g power-on default and clipped about a quarter of its windows. |
| Sample rate | 800 Hz | 1.25 ms per sample ≈ 0.2 cm of jump height at a 650 ms flight, much finer than one frame of the 120 fps video (about 1.2 cm). See [ADR 0002](decisions/0002-imu-configuration.md). |
| Read-out | FIFO, headerless gyro+accel frames | The sensor clock times every sample; the CPU only has to empty a 2 KB buffer within about 200 ms. |
| Time base | Measured rate per set + NTP/RTC | A 1 % clock error would bias height by 2 % (h ∝ t²); each set measures its own rate. |
| Edge vs cloud | Height, time to take-off, flags on the node; phases and re-analysis in the cloud | Immediate feedback must not depend on the network; raw windows let the analysis improve without re-flashing. [ADR 0003](decisions/0003-edge-cloud-split.md) |
| Transport | HTTPS, not MQTT | Uploads are bursty (one set ≈ 200 kB of raw windows, a few times a week), not a continuous stream; a request/response with an explicit acknowledgement fits store-and-forward. [ADR 0001](decisions/0001-https-over-mqtt.md) |
| Backend | Supabase (Postgres, Storage, Edge Functions, REST) | Relational data with constraints and row-level security, a REST API for publishing, serverless endpoints for devices and webhooks, free tier. [ADR 0004](decisions/0004-supabase-and-streamlit.md) |
| WHOOP link | Single-use 8-character OAuth state stored server-side; one token refresher at a time | WHOOP requires an 8-character state and rotates refresh tokens on every refresh. [ADR 0005](decisions/0005-whoop-oauth-state-and-token-refresh.md) |
| Interface | Node screen; phone forms; coach dashboard | Three touchpoints, each where its user already is. |

## Interfaces

| Interface | Spec | Tests |
| --- | --- | --- |
| BMI270 registers and FIFO | `firmware/node/src/hs_core/bmi270.h` | `firmware/test/test_formats.cpp` |
| Node → server JSON | [`data-format.md`](data-format.md#session-json) | `server/supabase/functions/_shared/validate_test.ts` |
| Node → server raw (HSR1) | [`data-format.md`](data-format.md#hsr1-raw-file) | C++, Python and TypeScript implementations each tested |
| Database | `server/supabase/migrations/` | `server/supabase/tests/smoke.sql` (constraints, views, RLS, erasure) |
| C++ detector ≡ Python detector | `analysis/honestsignal/detector.py` | `analysis/tests/test_cross_check.py` |

## Scaling

One athlete and one node today. The schema keys everything by athlete and device, the
device token is per node, and the ingest path is stateless, so more athletes means
more rows, not a different design. The limits that would bind first are the free-tier
database size (500 MB; one athlete produces well under 50 MB a year of rows plus raw
files in Storage) and Streamlit Community Cloud's one-private-app rule.
