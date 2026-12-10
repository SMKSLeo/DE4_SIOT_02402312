# Analysis scripts as run for the report

These are the scripts that produced the co-test, test-set, frame-count, fusion and replay results and
Figures 3 and 4 of the report. They are kept here as a record of the method.

Run them from the repository root. They read private exports that are not in this repository: raw
`.hsr` windows from the private bucket, the test videos, and the WHOOP and check-in exports, expected
under `data/private/` (git-ignored). They therefore do not run from a clean clone.
`python tools/reproduce.py` regenerates the reliability statistics from the public jump history.

| File | What it does |
| --- | --- |
| `load.py`, `v2.py`, `run_v2.py` | read raw windows; second detector (vertical component) run offline |
| `rock.py` | size and timing of the node's rocking on the belt |
| `dev_agree.py`, `final_dev.py` | development set: node against video, choice of the 28 ms offset |
| `test_agree.py` | test set (sets 54 to 59): Bland-Altman statistics and intervals |
| `rate_exp.py` | sampling-rate experiment: detector re-run on decimated windows |
| `frames_track.py`, `frames_feet.py`, `frames_events.py`, `frames_verify.py` | independent frame count of flight time in the test videos |
| `replay.py` | daily replay of the alert rules on the history |
| `fig_validation.py`, `fig_daily.py` | Figures 3 and 4 |

File names beginning `frames_` were `track.py`, `feet.py`, `events.py` and `verify.py` when run, and import each other under those names.
