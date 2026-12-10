"""Per-foot lowest point around the jump, from the per-column traces saved by track.py."""
import sys, numpy as np
from scipy.ndimage import median_filter
def load(name):
    d = np.load(f'data/private/frames/out/{name}_cols.npz'); return d['rows'].astype(float), d['pts'], d['diff']
def feet(colmax):
    """Return (left_bottom, right_bottom, split_x) for one frame; NaN if not found."""
    c = median_filter(colmax, size=5, mode='nearest'); ok = c >= 0
    if ok.sum() < 20: return np.nan, np.nan, np.nan
    low = c[ok].max(); near = ok & (c > low - 220)
    xs = np.where(near)[0]
    # contiguous runs (gaps <= 6 px)
    runs = []; s = xs[0]; p = xs[0]
    for x in xs[1:]:
        if x - p > 6: runs.append((s, p)); s = x
        p = x
    runs.append((s, p)); runs = [r for r in runs if r[1] - r[0] >= 12]
    if len(runs) < 2:
        r = runs[0] if runs else (xs[0], xs[-1]); mid = (r[0] + r[1]) // 2
        return c[r[0]:mid].max(), c[mid:r[1] + 1].max(), mid
    runs = sorted(sorted(runs, key=lambda r: r[0] - r[1])[:2])
    (a0, a1), (b0, b1) = runs
    return c[a0:a1 + 1].max(), c[b0:b1 + 1].max(), (a1 + b0) // 2
def traces(name):
    rows, pts, diff = load(name); n = len(rows)
    L = np.full(n, np.nan); R = np.full(n, np.nan)
    for i in range(n): L[i], R[i], _ = feet(rows[i])
    return L, R, pts, diff
if __name__ == '__main__':
    name = sys.argv[1]; L, R, pts, diff = traces(name)
    low = np.fmax(L, R)
    # jump = longest excursion where both feet are > 60 px above their running baseline
    base = np.nanmedian(low); up = (np.nanmax(low) - np.fmax(L, R)) if False else None
    # apex: frame where the lower foot is highest, searched where both feet valid
    cand = np.where(np.isfinite(L) & np.isfinite(R))[0]
    apex = cand[np.argmin(np.fmax(L, R)[cand])]
    print(name, 'apex frame', apex, 't=%.2f s' % (pts[apex] / 1000), 'L', L[apex], 'R', R[apex])
    a, b = apex - 50, apex + 50
    print('frames', a, '..', b)
    print('L:', ' '.join('%d' % x if np.isfinite(x) else 'nan' for x in L[a:b]))
    print('R:', ' '.join('%d' % x if np.isfinite(x) else 'nan' for x in R[a:b]))
    dp = np.diff(pts); bad = np.where(np.abs(dp - 33.333) > 1)[0]
    print('irregular pts at frames:', bad.tolist()[:10])
    np.savez(f'data/private/frames/out/{name}_feet.npz', L=L, R=R, pts=pts, apex=apex)
