# Measurement protocol

The same procedure every time: a measurement is only comparable with the athlete's
history if the context is the same. Times are London local time.

## 1. Day-one self-test (new or re-flashed node)

Flash `firmware/selftest` and run its eight checks (`firmware/README.md`). Pass
criteria: BMI270 read-back exact; gravity 1.00 ± 0.05 g; all six faces ±1 g; sample
rate 8,000 ± 1 % frames in 10 s with no FIFO overflow; no clipping when shaken;
hotspot and NTP; HTTPS upload; endurance ≥ 30 min. Keep the summary photo and the
`HS_SELFTEST_JSON` line.

## 2. Wearing and calibration

| Item | Rule |
| --- | --- |
| Position | Side of the pelvis, over the iliac crest (the bony top of the hip bone, where the belt sits), the same side every time, within reach of the hand for KEY1. Of the trunk sites compared with a force plate, the sacrum estimated ground reaction force best (Kerns et al. 2023); that study did not include the iliac crest, so this placement is tested against video. |
| Orientation | Screen facing out, KEY1 end up, every time |
| Fixing | Magnetic. The phone clamp of a DJI gimbal sits behind the belt with its jaws hooked over both edges; the node's back magnet holds it to the clamp through the belt. Belt loops either side stop it sliding. Changed on 9 Dec 2026 from a hook-and-loop pad on the belt, which let the node rock on the fabric. |
| Marking | Mark the belt position over the iliac crest and the belt tension; use the same each time |
| Calibration | 3 s still after KEY1 (automatic). The session stores the gravity vector in sensor axes, so a change in how the node was worn shows up in the data. |

## 3. Test session (CMJ, before training)

About 15 minutes on top of the warm-up, in the gym, before the session. If tests are
also done before basketball, keep location, warm-up and time of day fixed for that
context and record the context; contexts are analysed separately.

Before leaving
1. Charge the node. Free space on the phone.
2. iPhone: Settings → Camera → Record Slo-mo → 1080p at 120 fps.

At the gym

3. Personal hotspot on, with *Maximise Compatibility* (2.4 GHz). Do not use gym Wi-Fi
   that needs a web login.
4. PZP RAMP warm-up.
5. Belt and node on (section 2).
6. Tripod: lens at foot height, same distance and angle each time; tape marks for feet
   and tripod; whole body in frame; good light.
7. Start the video first, then press KEY1, so the beep and the flash are on the video.
8. Stand still for 3 s.
9. Six CMJ (2 × 3), hands on hips (or as the PZP protocol says; the point is the same
   every time). Stand still about 2 s before each jump and after landing: the detector
   uses that stillness as its baseline. Rest between sets as the protocol says.
10. Glance at the screen after each jump. A "?" means a quality check failed: add one
    jump at the end. KEY2 voids the last jump (for example after a stumble).
11. KEY1 to end the set; wait for "uploaded" or "queued", then stop the video.
12. After training, fill the training log (sRPE, minutes, intent, contacts).

At home, the same day

13. In My Jump Lab, label the six jumps in the order they were jumped: take-off = first
    frame with both feet off the ground; landing = first frame with a foot touching.
    Also note the frame where the countermovement starts (for time to take-off).
14. Export the CSV and attach the labels to the node's set of that day:
    `python tools/attach_video.py export.csv --date YYYY-MM-DD` prints the pairing
    (a jump the node missed is shown as such); check it against what you saw, then add
    `--push`. Do not import validation days with `tools/import_myjumplab.py`, which is
    for the history only. The original video stays on the phone and is never uploaded
    anywhere public.
15. For the waveform figure, note three frame numbers of one jump: the node's white
    flash at the start of the set, take-off and landing. Download the set's raw file
    from Storage (bucket raw-imu) into `data/private/` and run
    `python tools/plot_jump.py data/private/<set>.hsr --jump N --video <take-off> <landing> --flash <flash>`.

A rest day is logged as a training row of 0 minutes (load 0), so that "rest" and
"not recorded" can be told apart in the completeness table (`tools/coverage.py`).

## 4. Daily check-in (morning)

Paste the usual message into the check-in form, or use the form directly. Resting
heart rate: lying down, 5 minutes after waking, the lowest value (PZP), or WHOOP's
overnight value — the source is recorded because the two differ.

## 5. How much data

| Phase | Sessions | Each | Video |
| --- | --- | --- | --- |
| Validation (by 2026-11-30) | at least 2 on different days, ideally 3 | 6 jumps | every jump, node and video on the same jump |
| Monitoring (2026-12-01 to 12-05) | each test day | 6 jumps | as many as possible; at least every other session, to check for drift |

Target by 2026-12-05: 6–8 sessions (36–48 jumps), minimum 4.

## 6. Go / no-go for the node (2026-11-30)

- the node detects at least 5 of 6 jumps automatically, and
- the SD of node-minus-video height differences is at most 2 cm
  (`hs-validate pairs.csv`, see [validation.md](validation.md)).

The mean difference (bias) is a calibration constant, not a failure. If the node
fails, the project continues with video CMJ plus the context layer.
