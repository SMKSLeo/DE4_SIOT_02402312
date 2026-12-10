# HonestSignal

A hip-worn jump sensor and a small data pipeline that help my coach tell a real change
in my fatigue from ordinary day-to-day noise.

Coursework for **DESE71003 Sensing and Internet of Things**, MEng Design Engineering,
Imperial College London, by Ziheng (Leo) Liu.

Video (5 minutes): <https://youtu.be/t2PmlIL5t_Q>. The report was submitted as a PDF.

[![firmware](https://github.com/SMKSLeo/DE4_SIoT_02402312/actions/workflows/firmware.yml/badge.svg)](.github/workflows/firmware.yml)
[![analysis](https://github.com/SMKSLeo/DE4_SIoT_02402312/actions/workflows/analysis.yml/badge.svg)](.github/workflows/analysis.yml)
[![server](https://github.com/SMKSLeo/DE4_SIoT_02402312/actions/workflows/server.yml/badge.svg)](.github/workflows/server.yml)

## Why

I train to jump higher. The sessions mix heavy strength work, loaded jumps and
plyometrics, and I cannot take the same load every day. So before each session my coach
decides whether to progress, maintain, adjust or deload. He looks at a countermovement
jump (CMJ) test, a short wellness check-in I fill in every morning, my training log and
my WHOOP data.

The problem is that one number on its own says very little. My jump height varies by
about 1.7 cm from one jump to the next, so a 1 cm drop is just noise. HonestSignal
measures the jumps with an IMU node on a belt over my hip, puts them next to the other
data, and compares each change with my own measured noise. My coach still makes the
call. The system only shows which changes are big enough to be worth a look.

## System

<p align="center">
  <img src="docs/img/architecture.png" alt="HonestSignal architecture: sensing, transport, storage and API, analysis and decision" width="900">
</p>

The same diagram as Fig. 1 of the report. Two sources arrive without anyone typing
anything: the hip node (blue) detects each jump itself and keeps the set in flash until
the server confirms it, and WHOOP data come in by signed webhook, with a daily pull as a
fallback. The forms are filled in by hand. Video (orange, dashed) is used only to check
the node. More on the design in [`docs/architecture.md`](docs/architecture.md), and the
reasons behind each choice in [`docs/decisions/`](docs/decisions/).

## Hardware

<p align="center">
  <img src="docs/img/node_on_belt.jpg" alt="The node held to the elastic belt by a magnetic clamp" height="300">
  &nbsp;
  <img src="docs/img/node_worn.jpg" alt="The node worn on the belt over the right iliac crest" height="300">
</p>

An M5StickS3 (ESP32-S3 with a BMI270 IMU, a screen, a speaker and buttons) held to an
elastic belt by the magnetic phone clamp from a DJI gimbal, worn over the right iliac
crest. The clamp sits behind the belt with its jaws over both edges, and the node's own
back magnet holds it through the belt, so it can be lifted off to read a set and put back.
I spent £40 on the node and the belt. I already owned the clamp.

## What is in the repository

| Path | Contents | Checked by |
| --- | --- | --- |
| [`firmware/selftest/`](firmware/selftest/) | Bring-up sketch for a new node: eight pass/fail checks (IMU set-up, gravity, six faces, sample rate, clipping, Wi-Fi and NTP, HTTPS upload, battery) | compiled for `m5stack:esp32:m5stack_sticks3` in CI |
| [`firmware/node/`](firmware/node/) | The node itself: 800 Hz FIFO capture, jump detection as the data arrive, measured sample rate, raw capture in PSRAM, a queue in flash, upload over verified TLS | compiled in CI; tested against video on 9 and 10 Dec 2026 (results below) |
| [`firmware/node/src/hs_core/`](firmware/node/src/hs_core/) | Portable C++ core: BMI270 register map, detector, HSR1 raw format, JSON writer | 21 unit tests on the host (`-Werror -Wconversion`) |
| [`server/supabase/`](server/supabase/) | Database schema with constraints and row-level security; Edge Functions for the node and WHOOP | Deno type-check and tests; migrations and a smoke test on PostgreSQL |
| [`analysis/`](analysis/) | The `honestsignal` Python package: reference detector, jump phases, simulator, reliability, Bland–Altman, node–video pairing, baselines, fusion, de-identification | 85 pytest tests, including a check that the C++ and Python detectors agree |
| [`dashboard/`](dashboard/) | Streamlit app for the coach and the athlete, with a demo mode on synthetic data | rendered headless in CI |
| [`tools/`](tools/) | Device tokens, WHOOP link, My Jump Lab import, pairing video labels with node jumps, daily job, public-data export, report reproduction, CA header | |
| [`data/public/`](data/public/) | The de-identified data released with the report, with a datasheet and a manifest | every file passes an allowlist check before it is written |
| [`hardware/cradle/`](hardware/cradle/) | A printed cradle for the node that I designed but did not build: CAD script, STL files and renders | |
| [`docs/`](docs/) | Architecture, protocol, data formats, validation, security and privacy, and the analysis scripts as I ran them for the report ([`docs/analysis-scripts/`](docs/analysis-scripts/)) | |
| [`report/`](report/) | The numbers and figures that `tools/reproduce.py` generates, and an early outline of the report | |

## Results

| | Value | Source |
| --- | --- | --- |
| My typical error between jumps (video) | 1.69 cm (CV 3.2 %) | 55 earlier jumps, Hopkins (2000) |
| Smallest real change in a 6-jump mean (video) | 1.9 cm | 1.96·√2·TE/√6 |
| First detector (magnitude only), 9 Dec | read 22.7 cm low, because the node rocked on the belt | 6 development jumps against video |
| Second detector (vertical component), 10 Dec | 6 of 8 jumps registered; on those six, bias +0.4 cm, limits of agreement −1.7 to 2.4 cm | 6 test jumps; the detector was committed before the test (`37e593d`) |
| Smallest real change in a 6-jump mean with the node | 2.3 cm (upper estimate) | √(TE² + 1.1²) |
| Sample rate | 805.2 Hz measured, 1.24 ms per sample, about 0.2 cm of height | 18 sets |
| Video timing resolution | 8.3 ms, about 1.2 cm of height near 40 cm | 120 fps |
| Upload when online | median 4.7 s after the set ends | 11 sets |
| Sets held offline and sent later | 19 of 19 delivered, after 7 to 104 minutes | 28 Nov, 9 and 10 Dec |
| WHOOP mornings with data | 25 of 27 | 13 Nov to 9 Dec |

The targets were set before testing: at least 5 of 6 jumps detected and SD(node − video)
≤ 2 cm ([`docs/validation.md`](docs/validation.md)). The agreement target was met. The
detection target was not: the node missed 2 of 8 jumps.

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
