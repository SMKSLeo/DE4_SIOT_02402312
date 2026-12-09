"""Preview renders of the HonestSignal cradle v2 (assembly, exploded, body side, sections).

Usage: python render.py StickS3.stl cradle_v2_preview.png
"""

import sys
from pathlib import Path

import matplotlib
import numpy as np
import trimesh

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from mpl_toolkits.mplot3d.art3d import Poly3DCollection  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import cradle as C  # noqa: E402

DEVICE_STL = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "StickS3.stl"
OUT_PNG = Path(sys.argv[2]) if len(sys.argv) > 2 else HERE / "cradle_v2_preview.png"

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10})
CRADLE, DEVICE, WASHER, BELT, ACCENT = "#2E3238", "#E4E6EA", "#A9B1BA", "#59606B", "#257DE0"
LIGHT = np.array([0.35, -0.75, 0.55]) / np.linalg.norm([0.35, -0.75, 0.55])

parts = C.build(C.P())
cradle = C.to_trimesh(parts["cradle"])
washer = C.to_trimesh(parts["washer"])
belt = C.to_trimesh(parts["belt"])
_full = trimesh.load(DEVICE_STL)  # M5Stack's file holds the node plus an exploded copy
device = trimesh.util.concatenate([b for b in _full.split(only_watertight=False) if b.bounds[1][0] < 30])


def to_plot(v):  # (x, y, z) device frame -> plot frame: y is up, screen faces the viewer
    return np.c_[v[:, 0], -v[:, 2], v[:, 1]]


def shade(mesh, color, offset=(0, 0, 0), alpha=1.0):
    m = mesh.copy()
    m.apply_translation(offset)
    tri = to_plot(m.vertices)[m.faces]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
    k = 0.40 + 0.60 * np.clip(n @ LIGHT, 0, 1)
    base = np.array(matplotlib.colors.to_rgb(color))
    cols = np.clip(base[None, :] * k[:, None] + 0.05 * (1 - k[:, None]), 0, 1)
    return tri, np.c_[cols, np.full(len(cols), alpha)]


def draw(ax, items):
    """One collection for every mesh, so faces are depth-sorted together."""
    tris, cols = zip(*[shade(*it) for it in items], strict=True)
    tri, col = np.concatenate(tris), np.concatenate(cols)
    ax.add_collection3d(Poly3DCollection(tri, facecolors=col, edgecolors="none", linewidths=0))
    return tri.reshape(-1, 3)


screen = trimesh.creation.box(extents=(14.6, 24.2, 0.5))
screen.apply_translation((12.0, 31.3, -0.4))
dev_items = [(device, DEVICE), (screen, "#111418")]


def frame(ax, pts, elev, azim, title):
    lo, hi = pts.min(0), pts.max(0)
    c, r = (lo + hi) / 2, (hi - lo).max() / 2
    ax.set_xlim(c[0] - r, c[0] + r)
    ax.set_ylim(c[1] - r, c[1] + r)
    ax.set_zlim(c[2] - r, c[2] + r)
    ax.set_box_aspect((1, 1, 1))
    ax.view_init(elev=elev, azim=azim)
    ax.set_axis_off()
    ax.set_title(title, loc="left", fontsize=11, fontweight="bold")


fig = plt.figure(figsize=(16, 10), dpi=130)
fig.patch.set_facecolor("white")

ax = fig.add_subplot(2, 3, 1, projection="3d")
draw(ax, [(belt, BELT), (cradle, CRADLE)] + dev_items)
frame(ax, np.vstack([to_plot(cradle.vertices), to_plot(device.vertices)]), 18, -58,
      "a  Worn: node in cradle, belt threaded")

ax = fig.add_subplot(2, 3, 2, projection="3d")
pts = draw(ax, [(cradle, CRADLE), (washer, WASHER, (0, 0, 9))] + [(m, c, (0, 34, 0)) for m, c in dev_items])
frame(ax, pts, 16, -52, "b  Exploded: slides in from the top")

ax = fig.add_subplot(2, 3, 3, projection="3d")
draw(ax, [(cradle, CRADLE), (belt, BELT, (0, 0, 0), 0.35)])
frame(ax, to_plot(cradle.vertices), 14, 128, "c  Body side: tunnel, ridges, chamfered edges")

from matplotlib.patches import PathPatch  # noqa: E402
from matplotlib.path import Path as MPath  # noqa: E402


def fill_section(ax, mesh, origin, normal, axes, color, label=None, flip=(1, 1)):
    """Fill a planar section; rings are re-oriented by nesting depth so holes stay open."""
    s = mesh.section(plane_origin=origin, plane_normal=normal)
    if s is None:
        return
    rings = [ent[:, axes] * np.array(flip) for ent in s.discrete if len(ent) >= 3]
    paths = [MPath(r) for r in rings]
    verts, codes = [], []
    for i, r in enumerate(rings):
        depth = sum(paths[j].contains_point(r[0]) for j in range(len(rings)) if j != i)
        area = 0.5 * np.sum(r[:-1, 0] * r[1:, 1] - r[1:, 0] * r[:-1, 1])
        ccw = area > 0
        if (depth % 2 == 0) != ccw:
            r = r[::-1]
        verts += r.tolist() + [r[0].tolist()]
        codes += [MPath.MOVETO] + [MPath.LINETO] * (len(r) - 1) + [MPath.CLOSEPOLY]
    ax.add_patch(PathPatch(MPath(verts, codes), facecolor=color, edgecolor="none", label=label))


def evenodd(ax):
    for p in ax.patches:
        p.get_path().should_simplify = False


ax = fig.add_subplot(2, 2, 3)
ax.set_title("d  Plan section 13 mm below the top (y = 35 mm), screen side up", loc="left",
             fontsize=11, fontweight="bold")
o, nrm = [0, 35.0, 0], [0, 1, 0]
fill_section(ax, belt, o, nrm, [0, 2], BELT, "belt")
fill_section(ax, cradle, o, nrm, [0, 2], CRADLE, "cradle, PETG")
for b in device.split(only_watertight=False):
    fill_section(ax, b, o, nrm, [0, 2], "#C9CDD3")
ax.fill([], [], color="#C9CDD3", label="StickS3 housing (M5Stack model)")
ax.set_aspect("equal")
ax.set_xlim(-8, 44)
ax.set_ylim(-25, 4)
ax.set_xlabel("x (mm)")
ax.set_ylabel("z (mm), body side down")
ax.legend(loc="upper left", bbox_to_anchor=(0.80, 1.0), frameon=False, fontsize=9)
kw = dict(fontsize=9, color="black", arrowprops=dict(arrowstyle="-", color=ACCENT, lw=1.0))
ax.annotate("rails reach 1.4 mm over\nthe screen face", xy=(0.4, 1.2), xytext=(-7.6, -4.5), **kw)
ax.annotate("back wall, node pulled\nonto it by its magnet", xy=(12, -15.5), xytext=(27, -9), **kw)
ax.annotate("belt tunnel with ridges", xy=(20, -18.5), xytext=(26.5, -15.5), **kw)
ax.annotate("bridge, against the sacrum", xy=(5, -22.0), xytext=(-7.5, -24.5), **kw)
ax.spines[["top", "right"]].set_visible(False)

ax = fig.add_subplot(2, 2, 4)
ax.set_title("e  Side section through a floor pad (x = 3 mm)", loc="left", fontsize=11, fontweight="bold")
o, nrm = [3.0, 0, 0], [1, 0, 0]
fill_section(ax, belt, o, nrm, [2, 1], BELT)
fill_section(ax, cradle, o, nrm, [2, 1], CRADLE)
for b in device.split(only_watertight=False):
    fill_section(ax, b, o, nrm, [2, 1], "#C9CDD3")
ax.set_aspect("equal")
ax.set_xlim(-34, 12)
ax.set_ylim(-6, 52)
ax.set_xlabel("z (mm), body side left")
ax.set_ylabel("y (mm), up")
ax.annotate("floor pad takes the landing load", xy=(-7, -1.0), xytext=(-33, -4.5), **kw)
ax.annotate("open top: the node\nslides in here", xy=(-7, 47.5), xytext=(-33, 46), **kw)
ax.annotate("tunnel, 38 mm belt", xy=(-18.5, 24), xytext=(-33, 30), **kw)
ax.spines[["top", "right"]].set_visible(False)

fig.text(0.01, 0.005, "Render of the parametric model (cradle.py) around M5Stack's StickS3 model; "
         "fit check: 0 mm³ overlap with the node.", fontsize=9, color="#555")
fig.subplots_adjust(left=0.05, right=0.98, top=0.95, bottom=0.07, wspace=0.12, hspace=0.18)
fig.savefig(OUT_PNG, dpi=130)
print("saved")
