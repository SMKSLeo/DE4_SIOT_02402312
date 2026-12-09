# HonestSignal

A hip-worn jump sensor and a small data pipeline that help my coach tell a real change
in my readiness from ordinary day-to-day noise.

Coursework for **DESE71003 Sensing and Internet of Things**, MEng Design Engineering,
Imperial College London, by Ziheng (Leo) Liu.

[![firmware](https://github.com/SMKSLeo/DE4_SIoT_02402312/actions/workflows/firmware.yml/badge.svg)](.github/workflows/firmware.yml)
[![analysis](https://github.com/SMKSLeo/DE4_SIoT_02402312/actions/workflows/analysis.yml/badge.svg)](.github/workflows/analysis.yml)
[![server](https://github.com/SMKSLeo/DE4_SIoT_02402312/actions/workflows/server.yml/badge.svg)](.github/workflows/server.yml)

## Why

I play basketball, and my coach adjusts every session: progress, maintain, adjust or
deload. Before training I do six countermovement jumps (CMJ); the coach also gets my
morning check-in, my training log and my WHOOP data. The difficulty is that one number
on its own says little. My jump height varies by about 1.7 cm from one jump to the
next, so a 1 cm drop is within that noise, while a 3 cm drop after an easy week is worth
a question.

HonestSignal measures the jumps with an IMU node on a belt over my hip, brings them
together with the other data, and compares each change with my own measured noise and
with what the training plan would lead you to expect. The coach still makes the call;
the system shows which changes are worth a look.

## System

```mermaid
flowchart LR
  subgraph SENSE["1 · Sensing, on the body"]
    N["Hip node<br/>M5StickS3, BMI270 IMU, 805 Hz<br/>detects each CMJ on the device"]
    W["WHOOP strap"]
    F["Morning check-in<br/>and training log"]
    V["120 fps video<br/>validation only"]
  end
  subgraph MOVE["2 · Transport"]
    T1["Phone hotspot, HTTPS<br/>device token, store and forward"]
    T2["WHOOP cloud<br/>signed webhook + daily pull"]
    T3["HTTPS form"]
    T4["My Jump Lab<br/>frames labelled by hand"]
  end
  subgraph STORE["3 · Storage, Supabase"]
    E["Edge Functions<br/>check the token and the data,<br/>store each set once"]
    B["Private bucket<br/>raw IMU signal of every set"]
    DB["Postgres, row-level security<br/>sets, jumps, WHOOP,<br/>check-ins, decisions"]
    P["Public view<br/>daily mean height only"]
  end
  subgraph DECIDE["4 · Analysis and decision"]
    A["Python analysis<br/>personal baselines,<br/>noise bands, fusion"]
    D["Dashboard<br/>today, jumps, data quality"]
    C["Coach decides<br/>progress, maintain,<br/>adjust or deload"]
  end
  N --> T1 --> E --> B
  E --> DB
  W --> T2 --> DB
  F --> T3 --> DB
  V -.-> T4 -.-> DB
  DB --> A --> D --> C
  DB --> P
  C -. sets the next session .-> SENSE
```

The node and WHOOP are read automatically; the forms are filled in by hand; video is used
only to check the node. More on the design in [`docs/architecture.md`](docs/architecture.md)
and the reasons behind each choice in [`docs/decisions/`](docs/decisions/).

## What is in the repository

| Path | Contents | Checked by |
| --- | --- | --- |
| [`firmware/selftest/`](firmware/selftest/) | Bring-up sketch for a new node: eight pass/fail checks (IMU set-up, gravity, six faces, sample rate, clipping, Wi-Fi and NTP, HTTPS upload, battery) | compiled for `m5stack:esp32:m5stack_sticks3` in CI |
| [`firmware/node/`](firmware/node/) | The node itself: 800 Hz FIFO capture, jump detection as the data arrive, measured sample rate, raw capture in PSRAM, a queue in flash, upload over verified TLS | compiled in CI; worn against video on 9 Dec 2026 (results in the report) |
| [`firmware/node/src/hs_core/`](firmware/node/src/hs_core/) | Portable C++ core: BMI270 register map, detector, HSR1 raw format, JSON writer | 19 unit tests on the host (`-Werror -Wconversion`) |
| [`server/supabase/`](server/supabase/) | Database schema with constraints and row-level security; Edge Functions for the node and WHOOP | Deno type-check and tests; migrations and a smoke test on PostgreSQL |
| [`analysis/`](analysis/) | The `honestsignal` Python package: reference detector, jump phases, simulator, reliability, Bland–Altman, node–video pairing, baselines, fusion, de-identification | 85 pytest tests, including a check that the C++ and Python detectors agree |
| [`dashboard/`](dashboard/) | Streamlit app for the coach and the athlete, with a demo mode on synthetic data | rendered headless in CI |
| [`tools/`](tools/) | Device tokens, WHOOP link, My Jump Lab import, pairing video labels with node jumps, daily job, public-data export, report reproduction, CA header | |
| [`data/public/`](data/public/) | The de-identified data released with the report, with a datasheet and a manifest | every file passes an allowlist check before it is written |
| [`docs/`](docs/) | Architecture, protocol, data formats, validation, security and privacy | |
| [`report/`](report/) | LaTeX source of the report (IEEE format) | |

## Key numbers

| | Value | Source |
| --- | --- | --- |
| My typical error between jumps (video) | 1.69 cm (CV 3.2 %) | 55 earlier jumps, Hopkins (2000) |
| Smallest real change in a 6-jump mean (video) | 1.9 cm | 1.96·√2·TE/√6 |
| The same with a node whose error SD is 2.0 cm | 3.0 cm | √(TE² + σ²) |
| Node timing resolution | 1.25 ms, about 0.2 cm of height | 800 Hz |
| Video timing resolution | 8.3 ms, about 1.2 cm of height near 40 cm | 120 fps |
| Go/no-go set for the node before testing (2026-11-30) | at least 5 of 6 jumps detected; SD(node − video) ≤ 2 cm | [`docs/validation.md`](docs/validation.md) |

## Quick start

**Flash and check a node**: see [`firmware/README.md`](firmware/README.md). Arduino IDE 2,
the M5Stack board package and M5Unified; open `firmware/selftest/selftest.ino`, upload it
and follow the screens.

**Run the analysis and the dashboard on synthetic data**

```bash
pip install -e "analysis[dev]" streamlit altair
make -C firmware/test test tools      # C++ unit tests + detector CLI
pytest analysis/tests                 # Python tests (includes the C++ cross-check)
streamlit run dashboard/app.py        # demo mode, no credentials needed
```

**Reproduce the report's numbers and figures** from the released data:

```bash
pip install -e "analysis[plots]"
python tools/reproduce.py             # writes report/generated/numbers.tex and report/figures/
python tools/coverage.py              # which source has data on which day of the monitoring week
python tools/plot_jump.py data/private/<set>.hsr --video <take-off> <landing> --flash <frame>
                                      # one jump's waveform, phases, node and video events
```

The report takes its numbers from the macros in `numbers.tex`, so the text, tables and
figures all come from the same run.

**Set up the backend**: see [`server/README.md`](server/README.md).

## How the measurements are taken

After the usual RAMP warm-up and before training: six CMJs with hands on hips, standing
still for a moment before each jump. The node sits on a belt over the right iliac crest.
On validation days the jumps are also filmed in slow motion at 120 fps and labelled frame
by frame in My Jump Lab. A short check-in every morning; PRS, session-RPE and duration
after each session. The full procedure is in [`docs/protocol.md`](docs/protocol.md).

## Data, privacy and security

All the data sit in Supabase under a pseudonymous athlete code, behind row-level
security; video stays on my phone. This repository holds code, documentation, synthetic
data and, in [`data/public/`](data/public/), only what I chose to release with the
report: dates without clock times, no free text, no body weight and no identifiers. Each
of those files is rebuilt from an allowlist and checked before it is written
([datasheet](data/public/DATASHEET.md)). Device tokens are stored only as hashes, the node
verifies the server's TLS certificate, and WHOOP webhooks are checked with HMAC. The
public API key can read nothing but the daily CMJ means. Details in
[`docs/security-privacy.md`](docs/security-privacy.md).

Imperial College brand fonts and logos are not redistributed here.

## Use of AI

I built this with a lot of help from Claude (Anthropic). It drafted much of the code,
the tests and the documentation from my instructions; I reviewed, ran and changed what
it produced. I set the goals, made the design decisions, collected and checked the data,
and I am responsible for everything in the report, whose AI-use declaration says where AI
was used.

## Licence

Code and documentation: MIT ([LICENSE](LICENSE)).
