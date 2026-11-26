# honestsignal (analysis package)

```bash
pip install -e "analysis[dev]"
pytest analysis/tests
```

| Module | What it does |
| --- | --- |
| `detector` | Python reference of the node's CMJ detector, cross-checked against the C++ build |
| `phases` | gyro-aided orientation, impulse-momentum velocity, unweighting / braking / propulsion, ballistic-apex take-off |
| `simulate` | physics-consistent synthetic CMJ sets as raw BMI270 frames (`hs-simulate`) |
| `rawfile` | HSR1 reader and writer |
| `reliability` | typical error, minimal detectable change, combined error |
| `agreement` | Bland–Altman with confidence intervals, leave-one-day-out calibration, go/no-go (`hs-validate`) |
| `pairing` | order-preserving pairing of video labels with node jumps (copes with misses and false triggers) |
| `myjumplab` | parse and clean My Jump Lab exports (time zone per place, recomputed heights, outlier flag) |
| `public` | allowlist-based de-identified tables for `data/public/`, with a gate that refuses identifying values |
| `baseline` | warm-up rule, count-based baseline, EWMA, Kalman level, change calls |
| `readiness` | per-domain daily summary against personal noise and training intent |
| `checkin` | parse and validate the pasted morning check-in |
| `whoop` | webhook signature check, API v2 pagination, daily metrics |
| `store` | Supabase REST client |

Every number the report quotes from this package is covered by a test
(`tests/test_reliability.py` reproduces TE → MDC, `tests/test_detector.py` the
detector's bias and spread, `tests/test_phases.py` the effect of orientation tracking).
