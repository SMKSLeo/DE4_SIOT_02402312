# HonestSignal

**Separating real change from noise in single-athlete readiness monitoring.**

DESE71003 Sensing and Internet of Things · MEng Design Engineering · Imperial College London ·
Ziheng (Leo) Liu

[![firmware](https://github.com/SMKSLeo/DE4_SIoT_02402312/actions/workflows/firmware.yml/badge.svg)](.github/workflows/firmware.yml)
[![analysis](https://github.com/SMKSLeo/DE4_SIoT_02402312/actions/workflows/analysis.yml/badge.svg)](.github/workflows/analysis.yml)
[![server](https://github.com/SMKSLeo/DE4_SIoT_02402312/actions/workflows/server.yml/badge.svg)](.github/workflows/server.yml)

A coach decides every day whether an athlete should progress, maintain, adjust or
deload. Single readings mislead: the athlete's own countermovement-jump (CMJ) height
varies by 1.7 cm from jump to jump, so a 1 cm dip means nothing and a 3 cm dip after an
easy week means a lot. HonestSignal measures CMJ with a waist-worn IMU node, combines it
with a daily check-in, the training log and WHOOP data, and judges every change against
the athlete's measured noise and the training plan, so the coach sees which changes are
real and whether they were expected.

## System

```mermaid
flowchart LR
  N["M5StickS3 node<br/>BMI270 · 800 Hz · on-device CMJ detection"] -- "HTTPS · device token<br/>store-and-forward" --> S["Supabase<br/>Edge Functions · Postgres + RLS · Storage"]
  W["WHOOP API v2"] -- "signed webhooks + daily pull" --> S
  V["240 fps video<br/>(My Jump Lab)"] --> S
  F["Check-in and<br/>training-log forms"] --> S
  S --> A["honestsignal (Python)<br/>noise model · baselines · fusion"] --> D["Streamlit dashboard<br/>coach decision log"]
  S --> R["REST API<br/>published daily CMJ"]
```

Details and design decisions: [`docs/architecture.md`](docs/architecture.md) and
[`docs/decisions/`](docs/decisions/).

## What is in the repository

| Path | Contents | Verified by |
| --- | --- | --- |
| [`firmware/selftest/`](firmware/selftest/) | Day-one bring-up: eight pass/fail checks (IMU config, gravity, six faces, sample rate, clipping, Wi-Fi + NTP, HTTPS upload, battery) | compiled for `m5stack:esp32:m5stack_sticks3` in CI |
| [`firmware/node/`](firmware/node/) | Sensing node: FIFO capture at 800 Hz, streaming CMJ detector, measured sample rate, PSRAM raw capture, flash queue, verified-TLS upload | compiled in CI; awaiting hardware validation |
| [`firmware/node/src/hs_core/`](firmware/node/src/hs_core/) | Portable C++ core: BMI270 map, detector, HSR1 format, JSON writer | 19 host unit tests (`-Werror -Wconversion`) |
| [`server/supabase/`](server/supabase/) | Schema with constraints and row-level security; Edge Functions for the node and WHOOP | Deno type-check and tests; migrations + smoke test on PostgreSQL |
| [`analysis/`](analysis/) | `honestsignal` package: detector reference, phase analysis, simulator, reliability, Bland–Altman, node–video pairing, baselines, fusion, de-identification | 73 pytest tests, including a C++ ↔ Python detector cross-check |
| [`dashboard/`](dashboard/) | Coach and athlete interface (Streamlit), demo mode on synthetic data | rendered headless in CI |
| [`tools/`](tools/) | Device tokens, WHOOP link, My Jump Lab import, video-label pairing, daily job, public-data export, report reproduction, CA header | |
| [`data/public/`](data/public/) | De-identified data released for the report, with a datasheet and manifest | every file passes an allowlist check before it is written |
| [`docs/`](docs/) | Architecture, protocol, data formats, validation, security and privacy | |
| [`report/`](report/) | LaTeX source of the report (IEEE format) | |

## Key numbers

| | Value | Source |
| --- | --- | --- |
| Athlete's typical error between jumps (video) | 1.69 cm (CV 3.2 %) | 55 historical jumps, Hopkins (2000) |
| Smallest real change in a 6-jump mean (video) | 1.9 cm | 1.96·√2·TE/√6 |
| Same with a node whose error SD is 2.0 cm | 3.0 cm | √(TE² + σ²) |
| Node timing resolution | 1.25 ms ≈ 0.2 cm of height | 800 Hz |
| Go/no-go for the node (2026-11-30) | ≥ 5/6 jumps detected; SD(node − video) ≤ 2 cm | [`docs/validation.md`](docs/validation.md) |

## Quick start

**Flash and check a node** — [`firmware/README.md`](firmware/README.md): Arduino IDE 2,
M5Stack board package, M5Unified; open `firmware/selftest/selftest.ino`, upload, follow
the screens.

**Run the analysis and the dashboard on synthetic data**

```bash
pip install -e "analysis[dev]" streamlit altair
make -C firmware/test test tools      # C++ unit tests + detector CLI
pytest analysis/tests                 # Python tests (includes the C++ cross-check)
streamlit run dashboard/app.py        # demo mode without credentials
```

**Reproduce the report's numbers and figures** from the released data:

```bash
pip install -e "analysis[plots]"
python tools/reproduce.py             # writes report/generated/numbers.tex and report/figures/
python tools/coverage.py              # which source has data on which day of the monitoring week
python tools/plot_jump.py data/private/<set>.hsr --video <take-off> <landing> --flash <frame>
                                      # one jump's waveform, phases, node and video events
```

The report quotes numbers through the macros in `numbers.tex`, so text, tables and
figures come from the same computation.

**Set up the backend** — [`server/README.md`](server/README.md).

## Measurement protocol

Six CMJ (2 × 3) after the RAMP warm-up, before training, node on the sacrum, filmed at
240 fps for validation; daily morning check-in; training log after each session.
Full procedure: [`docs/protocol.md`](docs/protocol.md).

## Data, privacy and security

The full data live in Supabase under a pseudonymous athlete code with row-level
security; video stays on the athlete's phone. The repository holds code, documentation,
synthetic data and, in [`data/public/`](data/public/), only what the athlete (the author)
has chosen to release for the report: dates without clock times, no free text, no body
weight, no identifiers, each file rebuilt from an allowlist and checked before it is
written ([datasheet](data/public/DATASHEET.md)). Device tokens are stored as hashes, TLS
certificates are verified on the node, WHOOP webhooks are HMAC-checked. The anon API key
can read only the published daily CMJ means. See
[`docs/security-privacy.md`](docs/security-privacy.md).

Imperial College brand fonts and logos are not redistributed here.

## Use of AI

This repository was built with substantial help from Claude (Anthropic), an AI
assistant: code, tests and documentation were drafted with it under the author's
direction, and commits made with it are marked as such. The author set the goals, made
the final design decisions, collects and validates the data, and writes the report.
The AI-use declaration in the report gives the details.

## Licence

Code and documentation: MIT ([LICENSE](LICENSE)).
