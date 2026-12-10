# Validation and measurement science

Sections 1 to 6 are the plan as I wrote it before the co-test, and I have left them as
they were. The results of the co-test are in section 7 at the end.

The question is not whether the node is *accurate* but whether it is *stable*:
a constant offset can be calibrated away; random error decides the smallest change
the coach can trust.

## 1. The athlete's own noise (historical video data)

From 55 My Jump Lab jumps (2026-09-04 to 11-17, 240 fps, manual frame labelling),
sessions with at least three jumps, one suspected labelling error (69.82 cm, 14 frames
longer than the next-best jump of that session) excluded:

| Quantity | Value | Method |
| --- | --- | --- |
| Typical error between jumps (TE) | **1.69 cm** (CV 3.2 %) | pooled within-session SD, 10 sessions, 38 df (Hopkins 2000) |
| One video frame | 0.66 cm | g·t·Δt/4 at the median flight time, Δt = 1/240 s |
| MDC, single jump | 4.7 cm | 1.96·√2·TE |
| MDC, mean of 6 jumps | **1.9 cm** | 1.96·√2·TE/√6 |

Reproduce: `python tools/reproduce.py` recomputes the table from the released history
`data/public/cmj_myjumplab_history.csv` (55 jumps, 15 days, the 69.82 cm jump flagged and
excluded; dates only) and gives the pooled SD above (1.688 cm, 38 df). That file was made
from the app's export with `python tools/import_myjumplab.py export.csv --athlete A01
--away 2026-08-29..2026-09-23=Asia/Shanghai --away-assumed 2026-09-24..2026-09-27=Asia/Shanghai`
and `python tools/export_public.py --myjumplab data/private/myjumplab_clean.csv`; the
cleaned file with clock times and places stays in `data/private/`, not in git.

Why the *mean* of six and not the best: the mean is more sensitive to neuromuscular
fatigue than the peak (Claudino et al. 2017), and it shrinks the error by √6.

## 2. What the node adds

The node's height error (SD of node − video, σ) adds to the athlete's own variation:
per-jump error √(TE² + σ²).

| σ (node) | Per-jump error | 6-jump MDC |
| --- | --- | --- |
| 0 (video only) | 1.69 cm | 1.9 cm |
| 2.0 cm (go/no-go limit) | 2.62 cm | 3.0 cm |
| 2.3 cm (Rantalainen et al. 2020, waist IMU) | 2.85 cm | 3.2 cm |

These numbers are tested in `analysis/tests/test_reliability.py`.

## 3. Agreement study (node vs video)

- Same jumps, both methods, at least two different days and ten pairs.
- Pairing: video labels are attached to the node's set with `tools/attach_video.py`,
  an order-preserving alignment on flight time (`honestsignal.pairing`), so a missed
  jump or a false trigger does not shift later pairs; the start beep and flash on the
  video confirm the order.
- Compared: flight time (both measured directly), height, time to take-off.
- Bland–Altman (1986): bias, SD of differences, 95 % limits of agreement with
  confidence intervals; regression of difference on mean to test for proportional bias.
- **Day split, no leakage.** The bias is estimated on other days and applied to the
  held-out day (`agreement.day_split_calibration`). Jumps from one day are never on
  both sides — the mistake that inflated the course's tennis example.
- Historical data set the rules and thresholds; data from 2026-11-26 onwards only test
  them.

Run: the *Jumps & validation* page, `hs-validate pairs.csv`, or `python tools/reproduce.py`
after `tools/export_public.py` (the report's numbers, including the detection rate and
the go/no-go).

## 4. Detector behaviour on synthetic jumps

`analysis/honestsignal/simulate.py` generates physics-consistent jumps (force profile
with impulse-momentum-matched take-off velocity, pelvic tilt 15–35°, mounting
rotation, sensor noise, strap wobble). This verifies the implementation, not the
physiology. On 60 simulated jumps:

| Estimate | Bias | SD |
| --- | --- | --- |
| Flight time, threshold crossings (node) | +21 ms | 3.5 ms |
| → height | +3.4 cm | 0.58 cm |
| Flight time, ballistic apex + landing (offline) | −0.4 ms | 6.1 ms |
| Take-off velocity, gyro-aided integration (offline) | −0.1 % | 0.9 % |

The threshold method is biased (|a| falls below 0.35 g a little before the feet leave
the ground) but stable; the apex method is unbiased but noisier. Because bias is
calibrated against video and only the spread limits what can be detected, the node
uses the threshold method. The size of the real bias depends on how fast ground force
falls at take-off, which is why it is measured against video rather than assumed.

Without orientation tracking, a 30° forward tilt underestimates take-off velocity by
about 15 %; tracking the tilt with the gyroscope brings it within 1 %
(`tests/test_phases.py`).

The C++ detector on the node and the Python reference agree to 0.001 samples on
take-off and landing times (`tests/test_cross_check.py`, three simulated sets).

## 5. Sample rate

At 800 Hz one sample is 1.25 ms: 0.2 cm of height at a 650 ms flight, a third of one
video frame. A sensor clock off by 1 % changes flight time by 1 % and height by 2 %
(h ∝ t²), about 1 cm — larger than the resolution — so each set measures its own rate
against the ESP32 crystal and uses it. The self-test's rate check reports the clock
error. Planned: re-run the detector on recorded raw windows decimated to 400, 200 and
100 Hz to show how the height error grows as the rate falls. (Done on 10 Dec, see
section 7.)

## 6. Limits of this design

- My Jump Lab is a reference, not a gold standard (validated against force plates:
  r = 0.995, bias −1.1 to −1.3 cm, Balsalobre-Fernández et al. 2015).
- Both methods use the flight-time model, which assumes the same body position at
  take-off and landing; agreement does not test that assumption.
- Data come only from days the coach judged fit to train (selection bias); a
  single athlete; weeks, not seasons.
- CMJ height can be maintained by changing strategy; time to take-off is more
  sensitive (Gathercole et al. 2015; Rebelo et al. 2026), so it is recorded too.

## Analysis fixed before the co-test (8 Dec 2026)

Written before any co-test data were collected, so the criteria cannot be
tuned to the result.

- **R1, revised.** Every set has at least 5 of its 6 video jumps detected and at
  most one false trigger. Recall and precision are reported with exact
  (Clopper-Pearson) 95 % intervals. A claim of recall >= 95 % is not made: with
  every jump detected it needs about 72 jumps before the lower bound reaches 95 %.
- **Data.** Two sets of six jumps on each of two days (24 pairs). With 24 pairs
  and an SD of differences near 2 cm, each limit of agreement carries a 95 %
  interval of about +/- 1.4 cm (Bland & Altman, 1999); with 12 pairs, about
  +/- 2 cm.
- **Steps.** Order-preserving pairing (`honestsignal.pairing`); detection counts
  and exact intervals; Bland-Altman bias and limits with intervals and the
  proportional-bias slope; leave-one-day-out bias correction; go/no-go
  (`honestsignal.agreement`, `hs-validate`).
- **Dry run (S3).** `tools/sim_experiments.py` runs these steps on a simulated
  two-day co-test with one planted miss and one planted false trigger. The
  pipeline finds both and links every jump to its own video label (macros
  `\HsSimDry...`, labelled as simulation). The dry run tests the code; its
  agreement numbers say nothing about the node on real jumps.

## 7. Results of the co-test (9 and 10 Dec 2026)

- **9 Dec, development.** Six jumps with the node and 120 fps video. The first detector
  (magnitude of acceleration only) read the flight 200 ms short (SD 15 ms), which is
  22.7 cm low. The stored raw windows showed the node rocking on the belt after take-off
  and before landing, which kept the magnitude above the threshold. I wrote a second
  detector that times take-off and landing on the vertical component and subtracts a
  constant 28 ms, and committed it (`37e593d`) before recording anything else. These six
  jumps chose the method, so they are not a test of it.
- **10 Dec, test.** Eight jumps, one per set, detector unchanged. The node registered six
  and missed two (recall 6/8, exact 95 % interval 0.35 to 0.97; no false trigger). On the
  six: bias +0.4 cm (95 % CI −0.8 to 1.5), SD of differences 1.1 cm, limits of agreement
  −1.7 to 2.4 cm. The agreement target (SD ≤ 2 cm) was met. The detection target (5 of 6
  in every set) was not, and the six-jump sets of the plan were not run.
- **Reference error.** A second, automatic frame count differed from my hand labels by
  an SD of 1.4 frames, about 1.7 cm, so this video cannot show agreement much tighter
  than that.
- **Sample rate.** Re-running the detector on 22 stored jumps after averaging down to
  402, 201, 101 and 50 Hz changed the flight time by a median of 0.2, 0.8, 1.8 and
  5.2 ms. At every lower rate one to four jumps moved by more than 20 ms, because the
  smoothing changed which threshold crossing was picked.
- **Limits.** One athlete, one node, two nights, six test jumps, one rater who had seen
  the node's readings. The scripts are in `docs/analysis-scripts/`.
