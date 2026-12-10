"""Test-set agreement, frozen v2 (commit 37e593d) vs My Jump Lab video at 120 fps.
Edit VIDEO_MS only: one entry per formal jump (seq 54..59), None = not labelled yet."""
import numpy as np, pandas as pd
from scipy import stats
G = 9.81
NODE_MS = {54: 534.80, 55: 530.34, 56: 558.56, 57: 555.38, 58: 614.72, 59: 598.07}   # on-device, node-0.2.0
V1_MS   = {54: 332.2, 55: 342.5, 56: 342.3, 57: 381.0, 58: 312.6, 59: 363.5}           # v1 rule, same windows
VIDEO_MS = {54: 533.0, 55: 517.0, 56: 558.0, 57: 550.0, 58: 609.0, 59: 608.0}           # MJL labels by Leo; 54 and 59 = second jump in their clips (relabelled 10 Dec 05:55)
h = lambda ms: G * (ms / 1000) ** 2 / 8 * 100
rows = [dict(seq=s, node_ms=NODE_MS[s], video_ms=VIDEO_MS[s], v1_ms=V1_MS[s]) for s in NODE_MS if VIDEO_MS[s] is not None]
d = pd.DataFrame(rows)
d["d_ms"] = d.node_ms - d.video_ms; d["d_cm"] = h(d.node_ms) - h(d.video_ms)
d["v1_d_ms"] = d.v1_ms - d.video_ms; d["v1_d_cm"] = h(d.v1_ms) - h(d.video_ms)
print(d.round(2).to_string(index=False)); n = len(d)
def summ(x, name, unit):
    m, sd = x.mean(), x.std(ddof=1); t = stats.t.ppf(0.975, n - 1)
    ci = (m - t * sd / np.sqrt(n), m + t * sd / np.sqrt(n))
    sd_ci = (sd * np.sqrt((n - 1) / stats.chi2.ppf(0.975, n - 1)), sd * np.sqrt((n - 1) / stats.chi2.ppf(0.025, n - 1)))
    print(f"{name}: n={n} bias {m:+.2f} {unit} (95% CI {ci[0]:+.2f} to {ci[1]:+.2f}); SD {sd:.2f} (95% CI {sd_ci[0]:.2f} to {sd_ci[1]:.2f}); LoA {m-1.96*sd:+.2f} to {m+1.96*sd:+.2f}")
summ(d.d_ms, "v2 flight", "ms"); summ(d.d_cm, "v2 height", "cm"); summ(d.v1_d_ms, "v1 flight", "ms"); summ(d.v1_d_cm, "v1 height", "cm")
print("r(node, video) flight:", round(np.corrcoef(d.node_ms, d.video_ms)[0, 1], 3))
def cp(k, n, a=0.05):
    lo = 0 if k == 0 else stats.beta.ppf(a / 2, k, n - k + 1); hi = 1 if k == n else stats.beta.ppf(1 - a / 2, k + 1, n - k)
    return lo, hi
for k, nn, lab in [(6, 8, "test recall"), (6, 6, "test precision")]:
    lo, hi = cp(k, nn); print(f"{lab}: {k}/{nn}, exact 95% CI {lo:.3f} to {hi:.3f}")
print("R2 (SD of height differences <= 2.0 cm):", "met" if d.d_cm.std(ddof=1) <= 2.0 else "NOT met", "| flight bias <= 10 ms:", "met" if abs(d.d_ms.mean()) <= 10 else "NOT met")
d.to_csv('data/private/testset/out/test_pairs.csv', index=False)
