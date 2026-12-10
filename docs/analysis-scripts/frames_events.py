"""Independent frame count of flight from the per-foot traces (one output frame = 1/120 s).
Take-off frame  = first frame in which BOTH feet are >= RISE px above their pre-jump level.
Landing frame   = first frame in which EITHER foot has stopped descending (it has reached the level it holds afterwards).
"""
import sys, numpy as np
sys.path.insert(0, 'docs/analysis-scripts')
from feet import traces
RISE = 4
def find_jump(L, R, all_=False):
    low = np.fmax(L, R); n = len(low); best = None; segs = []
    base = np.array([np.nanmedian(low[max(0, i - 150):i + 1]) for i in range(n)])
    air = (base - low) > 40
    i = 0
    while i < n:
        if air[i]:
            k = i
            while k < n and air[k]: k += 1
            if 40 <= k - i <= 90 and np.isfinite(L[i:k]).all() and np.isfinite(R[i:k]).all():
                h = np.nanmax(base[i:k] - low[i:k]); segs.append((i, k, h))
                if best is None or h > best[2]: best = (i, k, h)
            i = k
        else: i += 1
    return segs if all_ else best
def analyse(name, verbose=True, seg=None):
    L, R, pts, diff = traces(name); a, b, h = seg if seg else find_jump(L, R)
    out = {}
    for lab, y in (('L', L), ('R', R)):
        g0 = np.median(y[a - 40:a - 15])                       # pre-jump ground level
        i = a
        while y[i - 1] <= g0 - RISE: i -= 1                     # walk back to first frame above ground
        to = i
        # landing: walk forward from apex until the per-frame step drops below half the approach speed
        ap = a + int(np.argmin(y[a:b]))
        j = ap + 5
        while True:
            v = np.median(np.diff(y[j - 6:j + 1]))
            if y[j + 1] - y[j] < 0.5 * v and y[j + 2] - y[j] < 0.75 * v: break
            j += 1
        g1 = np.median(y[j + 1:j + 8]); v = np.median(np.diff(y[j - 6:j + 1]))
        out[lab] = dict(g0=g0, to=to, ld=j, g1=g1, v_to=np.median(-np.diff(y[to + 2:to + 8])), v_ld=v, y_ld=y[j], clipped=bool(g1 >= 638))
    to = max(out['L']['to'], out['R']['to']); ld = min(out['L']['ld'], out['R']['ld'])
    if verbose:
        print(f"{name}: jump frames {a}-{b}; take-off L {out['L']['to']} R {out['R']['to']} -> {to}; landing L {out['L']['ld']} R {out['R']['ld']} -> {ld}; "
              f"flight {ld - to} frames = {1000 * (ld - to) / 120:.1f} ms; L clipped at frame bottom: {out['L']['clipped']}, R: {out['R']['clipped']}")
    return to, ld, out, (L, R, pts)
if __name__ == '__main__':
    for nm in sys.argv[1:]:
        L, R, pts, diff = traces(nm)
        for sg_ in find_jump(L, R, True):
            if sg_[2] > 150: analyse(nm, seg=sg_)
