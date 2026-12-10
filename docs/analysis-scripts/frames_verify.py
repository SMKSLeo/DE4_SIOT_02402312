import sys, cv2, numpy as np
def rows_for(v, frames):
    d = np.load(f'data/private/frames/out/{v}_cols.npz'); rows = d['rows'].astype(float)
    cap = cv2.VideoCapture(f'data/private/frames/{v}.mp4'); tiles = []
    # common crop for the whole strip
    xs = []; lows = []
    for n in frames:
        c = rows[n]; ok = c >= 0
        if ok.sum() == 0: continue
        low = c[ok].max(); near = np.where(ok & (c > low - 150))[0] + 90
        xs += [near.min(), near.max()]; lows.append(low + 640)
    x0 = max(0, int(min(xs)) - 40); x1 = min(720, int(max(xs)) + 40)
    if x1 - x0 < 400: m = (x0 + x1) // 2; x0 = max(0, m - 200); x1 = min(720, x0 + 400)
    yb = min(1280, int(max(lows)) + 50); yt = yb - 260
    for n in frames:
        cap.set(cv2.CAP_PROP_POS_FRAMES, n); ok, fr = cap.read()
        c = cv2.resize(fr[yt:yb, x0:x1], (400, int(260 * 400 / (x1 - x0))), interpolation=cv2.INTER_CUBIC)
        c = c[:260] if c.shape[0] >= 260 else cv2.copyMakeBorder(c, 0, 260 - c.shape[0], 0, 0, cv2.BORDER_CONSTANT)
        cv2.putText(c, f'{v} {n}', (6, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 255, 255), 2); tiles.append(c)
    cap.release(); return np.hstack(tiles)
if __name__ == '__main__':
    out = sys.argv[1]; strips = []
    for spec in sys.argv[2:]:
        v, a, b = spec.split(':'); strips.append(rows_for(v, range(int(a), int(b) + 1)))
    cv2.imwrite(out, np.vstack(strips), [cv2.IMWRITE_JPEG_QUALITY, 90]); print(np.vstack(strips).shape)
