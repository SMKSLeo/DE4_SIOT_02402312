# Datasheet: HonestSignal single-athlete monitoring data

Written in the format of *Datasheets for Datasets* (Gebru et al., Communications of
the ACM 64(12), 2021). `MANIFEST.json` lists the files in this release with their row
counts and SHA-256 hashes.

**Released:** `cmj_myjumplab_history.csv` only (55 jumps). The other tables below are
documented so the format is clear, but I kept them private: they hold my health data
(WHOOP, check-ins) or come from the private database, and the report gives the results
computed from them.

## Motivation

- **Purpose.** To let readers of the DESE71003 Sensing & IoT coursework report
  (Imperial College London, 2026–27) check and reproduce its numbers: the athlete's
  measurement noise, the agreement between the hip-worn IMU node and 120 fps video, the
  system's performance, and the relations between training load, wellbeing and
  countermovement-jump (CMJ) height.
- **Created by** the author of the report, who is also the only athlete in the data.
  No funding.

## Composition

- **Instances.** One athlete (pseudonymous code `A01`). Each file is one table; rows
  are jumps, test sets or days.
- **Period.** CMJ history from 2026-09-04; check-ins from 2026-08-29; WHOOP from the
  day the strap was first worn (13 Nov 2026); node sets from 28 Nov 2026. The data in
  the report end on 10 Dec 2026.
- **Files.**

| File | Released | One row per | Columns |
| --- | --- | --- | --- |
| `cmj_myjumplab_history.csv` | yes | CMJ labelled in My Jump Lab before the node existed | `athlete`, `date`, `jump` (order within the day), `flight_ms`, `height_cm`, `include` (0 = excluded from means), `flags` |
| `cmj_sessions.csv` | no | test set recorded by the node, or a video-only set | `athlete`, `date`, `session` (S01, S02, … in time order), `source`, `seq` (node's set counter), `duration_s`, `odr_measured_hz`, `fifo_overflows`, `calibration_sd_g`, `battery_pct_start`, `battery_pct_end`, `upload_latency_s` |
| `cmj_jumps.csv` | no | jump measured by the node or labelled from video | `athlete`, `date`, `session`, `source` (`node` or `video`), `jump`, `flight_ms`, `height_cm`, `ttt_ms`, `propulsion_peak_g`, `landing_peak_g`, `flags` |
| `checkins.csv` | no | morning check-in | `athlete`, `date`, `sleep`, `stress`, `fatigue`, `soreness` (1–5, 5 = worst), `sharpness` (1–5, 1 = worst), `rhr_bpm`, `rhr_source` |
| `training.csv` | no | training session | `athlete`, `date`, `kind`, `intent`, `duration_min`, `srpe` (CR-10), `load_au` (sRPE × minutes) |
| `whoop_daily.csv` | no | day | `athlete`, `date`, `recovery_pct`, `hrv_rmssd_ms`, `rhr_bpm`, `sleep_h`, `sleep_performance_pct`, `strain` |
| `coach_decisions.csv` | no | coach decision | `athlete`, `date`, `decision` (progress, maintain, adjust, deload) |

- **Pairing.** In `cmj_jumps.csv`, a video label and a node jump with the same
  `session` and `jump` are the same physical jump. A video label with `jump` ≥ 100 is
  a jump the node did not detect (`tools/attach_video.py`).
- **Flags.** `cmj_jumps.flags` is the node's quality bit mask
  (`firmware/node/src/hs_core/cmj_detector.h`); 512 = voided. In the history file,
  `suspect_frame_label` marks a jump more than three typical errors from its day's
  median (a likely mis-chosen video frame), kept but excluded from means.
- **Missing data.** Days without a check-in, a WHOOP score or a test simply have no
  row; completeness is reported in the report's evaluation section.
- **Not included, on purpose.** Names, team, device identifiers, clock times, time
  zones and places, body weight, pain location and every free-text field, raw
  check-in messages, video, raw IMU windows, WHOOP sleep and workout timestamps,
  OAuth and device tokens.
- **Confidentiality.** The data are pseudonymised, not anonymous: the report names
  its author, who is the athlete. Resting heart rate, heart-rate variability,
  recovery and sleep are health data (special category data under UK GDPR).

## Collection process

- **CMJ, node.** M5StickS3 (ESP32-S3, Bosch BMI270) worn on a belt over the right iliac crest; ±16 g,
  ±2000 °/s, 800 Hz nominal with the real rate measured per set; jumps detected on the
  device; uploaded over HTTPS. Protocol: `docs/protocol.md`.
- **CMJ, video.** iPhone slow motion, 1080p at 120 fps; take-off and landing frames
  chosen by hand in My Jump Lab; height = g·t²/8 with g = 9.81 m/s².
- **Check-ins.** Typed by the athlete each morning (PZP wellness scale).
- **Training.** Session RPE (CR-10) about 30 minutes after each session, with duration
  and intent.
- **WHOOP.** WHOOP API v2 through OAuth: signed webhooks plus a daily reconciliation
  job; day = the morning the sleep ended (Europe/London).
- **Ethics and consent.** Self-experimentation by the author, who consents to the
  release of these files for assessment and reproduction. The jump tests are part of
  the athlete's normal training. What was agreed with the module leader under the
  module's safety and ethics guidance: *pending (tutorial, 2026-11-27)*.

## Preprocessing, cleaning and labelling

- My Jump Lab history: local times converted to UTC per location, then reduced to
  dates; heights recomputed from flight times (all agree to 0.05 cm); within-day
  outlier rule as above (`analysis/honestsignal/myjumplab.py`).
- Node: flight time rescaled with the set's measured sample rate before upload.
- Every file is rebuilt from an allowlist and checked before it is written
  (`analysis/honestsignal/public.py`): exact column set, ISO dates, pseudonymous
  codes, and no value that looks like a clock time, e-mail address, UUID or URL.
- The raw data stay in the private database; `tools/export_public.py` regenerates
  these files from it.

## Uses

- **Intended.** Reproducing the report (`python tools/reproduce.py`), teaching
  measurement reliability (typical error, minimal detectable change, Bland–Altman).
- **Not suitable for.** Conclusions about other athletes or populations (n = 1, one
  sport, a few weeks), clinical decisions, or anything that singles out the athlete
  beyond the report's purpose.

## Distribution

- Shared with the markers through the code-and-data link on the report's cover.
  Each file is released only after the author has reviewed it; the manifest lists
  what is released.
- Terms: the data files may be used to assess and reproduce this coursework. They
  are personal data: do not redistribute them or combine them with other sources to
  learn more about the athlete. The code is MIT-licensed (see `LICENSE`).

## Maintenance

- Maintained by the author until the coursework is assessed. Corrections are made by
  re-running `tools/export_public.py` and committing the new files and manifest.
- Withdrawal: deleting a file here does not remove it from the git history; to
  withdraw a released file, the history has to be rewritten and the repository
  re-shared.
