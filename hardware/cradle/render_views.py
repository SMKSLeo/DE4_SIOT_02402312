"""Clean renders of the printed cradle concept: worn, exploded and body side.

A small z-buffer rasteriser (orthographic camera, flat shading, crease and
silhouette lines), so parts that pass through each other are hidden correctly.
The node is a simplified solid with the StickS3's outline, screen, KEY1 and
USB-C port, which keeps the render free of the internal faces in M5Stack's
shell model.

Usage: python render_views.py out_dir [--belt 50]
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import trimesh
from manifold3d import CrossSection, JoinType, Manifold
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cradle as C  # noqa: E402

COL = {
    "cradle": (0.36, 0.39, 0.43),
    "node": (0.80, 0.82, 0.85),
    "screen": (0.07, 0.09, 0.11),
    "key": (0.24, 0.55, 0.91),
    "port": (0.15, 0.16, 0.18),
    "belt": (0.22, 0.24, 0.28),
    "washer": (0.68, 0.71, 0.75),
}


def tm(m: Manifold) -> trimesh.Trimesh:
    return C.to_trimesh(m)


def node_parts(p: C.P) -> dict[str, trimesh.Trimesh]:
    """Simplified StickS3: 24 x 48 x 14 mm body, screen, KEY1 bar, USB-C port."""
    r = 2.6
    core = CrossSection.square((p.dev_x - 2 * r, p.dev_y1 - p.dev_y0 - 2 * r)).translate((r, p.dev_y0 + r))
    plan = core.offset(r, JoinType.Round, circular_segments=40)
    body = plan.extrude(p.dev_front - p.dev_back).translate((0, 0, p.dev_back))
    screen_cut = C.box(4.6, 19.4, 19.0, 43.5, p.dev_front - 0.35, p.dev_front + 1)
    port_cut = C.box(8.0, 16.0, p.dev_y0 - 1, p.dev_y0 + 3, -5.6, -2.6)
    body = body - screen_cut - port_cut
    screen = C.box(4.6, 19.4, 19.0, 43.5, p.dev_front - 0.35, p.dev_front - 0.3)
    key = C.box(7.0, 17.0, 9.5, 11.9, p.dev_front - 0.2, p.dev_front + 0.9)
    port = C.box(8.0, 16.0, p.dev_y0 + 0.4, p.dev_y0 + 3, -5.6, -2.6)
    return {"node": tm(body), "screen": tm(screen), "key": tm(key), "port": tm(port)}


def rotation(az: float, el: float) -> np.ndarray:
    a, e = np.radians(az), np.radians(el)
    ry = np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])
    rx = np.array([[1, 0, 0], [0, np.cos(e), -np.sin(e)], [0, np.sin(e), np.cos(e)]])
    return rx @ ry


def render(items, az, el, size=1400, ss=2, pad=0.06, light=(-0.45, 0.65, 0.62)):
    """items: list of (trimesh, rgb). Returns an RGB PIL image on white."""
    R = rotation(az, el)
    tris, cols, ids = [], [], []
    for k, (m, c) in enumerate(items):
        v = m.vertices @ R.T
        tris.append(v[m.faces])
        cols.append(np.repeat([c], len(m.faces), axis=0))
        ids.append(np.full(len(m.faces), k))
    T = np.concatenate(tris)
    Cc = np.concatenate(cols)
    Id = np.concatenate(ids)
    lo, hi = T.reshape(-1, 3).min(0), T.reshape(-1, 3).max(0)
    W = size * ss
    span = (hi[:2] - lo[:2]).max() * (1 + 2 * pad)
    s = W / span
    off = (W - (hi[:2] - lo[:2]) * s) / 2
    X = (T[..., 0] - lo[0]) * s + off[0]
    Y = (hi[1] - T[..., 1]) * s + off[1]
    Z = T[..., 2]
    n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
    n[n[:, 2] < 0] *= -1  # two-sided
    L = np.asarray(light) / np.linalg.norm(light)
    shade = 0.38 + 0.55 * np.clip(n @ L, 0, 1) + 0.10 * np.clip(n[:, 2], 0, 1)
    rgb = np.clip(Cc * shade[:, None], 0, 1)

    depth = np.full((W, W), -np.inf)
    img = np.ones((W, W, 3))
    nbuf = np.zeros((W, W, 3))
    obj = np.full((W, W), -1)
    for t in range(len(T)):
        xs, ys, zs = X[t], Y[t], Z[t]
        x0, x1 = int(max(np.floor(xs.min()), 0)), int(min(np.ceil(xs.max()), W - 1))
        y0, y1 = int(max(np.floor(ys.min()), 0)), int(min(np.ceil(ys.max()), W - 1))
        if x1 < x0 or y1 < y0:
            continue
        px, py = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
        d = (ys[1] - ys[2]) * (xs[0] - xs[2]) + (xs[2] - xs[1]) * (ys[0] - ys[2])
        if abs(d) < 1e-12:
            continue
        w0 = ((ys[1] - ys[2]) * (px - xs[2]) + (xs[2] - xs[1]) * (py - ys[2])) / d
        w1 = ((ys[2] - ys[0]) * (px - xs[2]) + (xs[0] - xs[2]) * (py - ys[2])) / d
        w2 = 1 - w0 - w1
        inside = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6)
        if not inside.any():
            continue
        z = w0 * zs[0] + w1 * zs[1] + w2 * zs[2]
        sub = depth[y0:y1 + 1, x0:x1 + 1]
        win = inside & (z > sub)
        if not win.any():
            continue
        sub[win] = z[win]
        img[y0:y1 + 1, x0:x1 + 1][win] = rgb[t]
        nbuf[y0:y1 + 1, x0:x1 + 1][win] = n[t]
        obj[y0:y1 + 1, x0:x1 + 1][win] = Id[t]

    # crease, silhouette and part-boundary lines
    filled = np.isfinite(depth)
    edge = np.zeros((W, W), bool)
    for dy, dx in ((0, 1), (1, 0)):
        a = (slice(0, W - dy), slice(0, W - dx))
        b = (slice(dy, W), slice(dx, W))
        fa, fb = filled[a], filled[b]
        e = fa != fb
        both = fa & fb
        dz = np.abs(np.where(both, depth[a] - depth[b], 0))
        dn = np.linalg.norm(nbuf[a] - nbuf[b], axis=-1)
        e |= both & ((dz > 1.2) | (dn > 0.45) | (obj[a] != obj[b]))
        edge[a] |= e
    img[edge] = img[edge] * 0.25
    out = Image.fromarray((img * 255).astype(np.uint8)).resize((size, size), Image.LANCZOS)
    # trim white margins, keep a small border
    arr = np.asarray(out).min(axis=2)
    ys_, xs_ = np.nonzero(arr < 250)
    b = 12
    return out.crop((max(xs_.min() - b, 0), max(ys_.min() - b, 0),
                     min(xs_.max() + b, size), min(ys_.max() + b, size)))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out_dir")
    ap.add_argument("--belt", type=float, default=50.0)
    a = ap.parse_args()
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    p = replace(C.P(), belt_w=a.belt)
    parts = C.build(p)
    cradle = tm(parts["cradle"])
    washer = tm(parts["washer"])
    info = parts["info"]
    # belt sits between the ridge tops and the back wall, so nothing passes through it
    z_back_out = p.dev_back - p.c_back - p.t_back
    z_ridge_top = z_back_out - p.belt_gap + p.ridge_h
    y_c = (p.dev_y0 + p.dev_y1) / 2
    x_out0, x_out1 = -p.c_side - p.t_side, p.dev_x + p.c_side + p.t_side
    belt = tm(C.box(x_out0 - 14, x_out1 + 14, y_c - p.belt_w / 2, y_c + p.belt_w / 2,
                    z_ridge_top + 0.15, z_back_out - 0.15))
    node = node_parts(p)

    def node_items(dy=0.0):
        items = []
        for k, m in node.items():
            mm = m.copy()
            mm.apply_translation((0, dy, 0))
            items.append((mm, COL[k]))
        return items

    worn = [(cradle, COL["cradle"]), (washer, COL["washer"]), (belt, COL["belt"])] + node_items()
    render(worn, az=-32, el=16).save(out / "cradle_worn.png")
    w2 = washer.copy()
    w2.apply_translation((0, 0, 12))
    exploded = [(cradle, COL["cradle"]), (w2, COL["washer"])] + node_items(dy=40)
    render(exploded, az=-30, el=18).save(out / "cradle_exploded.png")
    render([(cradle, COL["cradle"])], az=148, el=16).save(out / "cradle_body_side.png")
    print("rendered", info)


if __name__ == "__main__":
    main()
