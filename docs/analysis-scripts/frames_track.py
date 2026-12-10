"""Track the lowest point of each bare foot through the jump (per frame) in a slow-motion export.
Usage: track.py jN  -> writes data/private/frames/out/jN_trace.npz and a diagnostic mask image."""
import sys, cv2, numpy as np, os
name = sys.argv[1]; path = f'data/private/frames/{name}.mp4'; os.makedirs('data/private/frames/out', exist_ok=True)
Y0 = 640          # analyse rows Y0..1280
X0, X1 = 90, 700  # ignore the beige box at the left edge
def skin(bgr):
    ycc = cv2.cvtColor(bgr, cv2.COLOR_BGR2YCrCb); Y, Cr, Cb = cv2.split(ycc)
    m = ((Cr.astype(np.int16) - Cb.astype(np.int16) > 32) & (Cr > 144) & (Y > 60)).astype(np.uint8)
    return cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
cap = cv2.VideoCapture(path); n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
low = np.full(n, np.nan); pts = np.full(n, np.nan); prev = None; diff = np.zeros(n)
rows = []
i = 0
while True:
    ok, fr = cap.read()
    if not ok: break
    pts[i] = cap.get(cv2.CAP_PROP_POS_MSEC)
    roi = fr[Y0:, X0:X1]
    g = cv2.cvtColor(cv2.resize(roi, None, fx=0.25, fy=0.25), cv2.COLOR_BGR2GRAY).astype(np.int16)
    if prev is not None: diff[i] = np.abs(g - prev).mean()
    prev = g
    m = skin(roi)
    # per-column lowest skin row
    colmax = np.where(m.any(axis=0), m.shape[0] - 1 - np.argmax(m[::-1], axis=0), -1)
    rows.append(colmax.astype(np.int16))
    i += 1
cap.release(); n = i
rows = np.array(rows[:n]); np.savez_compressed(f'data/private/frames/out/{name}_cols.npz', rows=rows, pts=pts[:n], diff=diff[:n])
print(name, 'frames', n, 'pts step ms: median %.3f min %.3f max %.3f' % (np.median(np.diff(pts[:n])), np.diff(pts[:n]).min(), np.diff(pts[:n]).max()))
