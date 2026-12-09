"""HonestSignal pod cradle v2: a belt holster for the M5StickS3.

Builds the cradle around M5Stack's own StickS3 model (M5_Hardware, K150_StickS3/Structures)
and writes printable STL files. All lengths in mm, in the device's frame:
x across the device (0..24), y along it (USB-C end at y = 0), z out of the screen
(front face at z = -0.08, back at z = -14.08).

Design intent
- Rigid coupling: a closed tunnel the belt threads through, ridges against sliding along
  the belt, and a steel washer that the StickS3's back magnet pulls against, so the
  node has no free play in the cradle.
- One way in: the node slides in from the top between two front rails, screen out,
  USB-C down; the floor takes the landing loads.
- Nothing covered that the node needs: screen, KEY1 and speaker on the front, both side
  buttons, USB-C and the charge LED at the bottom.

Usage: python cradle.py StickS3.stl out_dir [--belt 38 50 ...]
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
import trimesh
from manifold3d import CrossSection, FillRule, JoinType, Manifold, OpType

BIG = 200.0


@dataclass(frozen=True)
class P:
    # device envelope, measured from M5Stack's model
    dev_x: float = 24.0
    dev_y0: float = 0.06
    dev_y1: float = 48.06
    dev_front: float = -0.08
    dev_back: float = -14.08
    # fit
    c_side: float = 0.25    # per side, across the node
    c_back: float = 0.20    # behind the node (taken up by the magnet)
    c_lip: float = 0.15     # between the screen face and the rails
    # walls
    t_side: float = 1.8
    t_back: float = 2.4
    t_floor: float = 2.0
    lip_over: float = 1.4   # how far the rails reach over the front face
    t_lip: float = 1.4
    wall_top: float = 47.0  # side walls stop just short of the node's top end
    r_plan: float = 3.0
    # belt tunnel
    belt_w: float = 38.0
    belt_gap: float = 3.6
    t_bridge: float = 2.2
    t_cap: float = 2.2
    ridge_h: float = 0.6
    ridge_pitch: float = 3.0
    chamfer_body: float = 1.0
    # steel washer (M8 form A: 16 mm x 1.6 mm, plain or zinc-plated steel)
    washer_d: float = 16.4
    washer_t: float = 1.7
    washer_xy: tuple = (12.0, 24.2)
    # openings, from the model
    win_left_y: tuple = (5.0, 12.6)     # side button at x = 0
    win_right_y: tuple = (18.0, 30.4)   # side button at x = 24
    win_z: tuple = (-11.9, -1.9)
    usb_x: tuple = (5.4, 18.8)
    led_x: tuple = (20.2, 22.4)
    led_z: tuple = (-10.0, -5.4)
    # engraving
    text: str = "HONESTSIGNAL \u25ba"
    text_h: float = 3.4
    text_depth: float = 0.45


def box(x0, x1, y0, y1, z0, z1) -> Manifold:
    return Manifold.cube((x1 - x0, y1 - y0, z1 - z0)).translate((x0, y0, z0))


def rrect(x0, x1, y0, y1, r) -> CrossSection:
    r = min(r, (x1 - x0) / 2 - 0.01, (y1 - y0) / 2 - 0.01)
    core = CrossSection.square((x1 - x0 - 2 * r, y1 - y0 - 2 * r)).translate((x0 + r, y0 + r))
    return core.offset(r, JoinType.Round, circular_segments=48)


def prism(cs: CrossSection, z0: float, z1: float) -> Manifold:
    return cs.extrude(z1 - z0).translate((0, 0, z0))


def text_cut(p: P, x_face: float, y_start: float, z_mid: float) -> Manifold:
    """Text engraved into the side face at x = x_face, reading up the node (+y).

    Text frame (u along the baseline, v up the letters, w out of the readable side) maps to
    u -> +y, v -> -z, w -> -x, a proper rotation, so it reads correctly from outside.
    """
    from matplotlib.font_manager import FontProperties
    from matplotlib.textpath import TextPath

    tp = TextPath((0, 0), p.text, size=p.text_h, prop=FontProperties(family="DejaVu Sans", weight="bold"))
    polys = [np.asarray(q, dtype=float).tolist() for q in tp.to_polygons() if len(q) >= 3]
    cs = CrossSection(polys, FillRule.EvenOdd)
    u0, v0, u1, v1 = cs.bounds()
    cs = cs.translate((-u0, -(v0 + v1) / 2))
    slab = cs.extrude(p.text_depth + 0.6)
    tx = x_face + p.text_depth
    return slab.transform([[0, 0, -1, tx], [1, 0, 0, y_start], [0, -1, 0, z_mid]])


def build(p: P) -> dict[str, Manifold]:
    x_in0, x_in1 = -p.c_side, p.dev_x + p.c_side
    x_out0, x_out1 = x_in0 - p.t_side, x_in1 + p.t_side
    y_floor_top = p.dev_y0 - 0.06
    y_floor_bot = y_floor_top - p.t_floor
    z_lip_bot = p.dev_front + p.c_lip
    z_lip_top = z_lip_bot + p.t_lip
    z_back_in = p.dev_back - p.c_back
    z_back_out = z_back_in - p.t_back
    z_tun_back = z_back_out - p.belt_gap
    z_body = z_tun_back - p.t_bridge

    y_c = (p.dev_y0 + p.dev_y1) / 2
    h_t = p.belt_w + 1.0
    y_t0, y_t1 = y_c - h_t / 2, y_c + h_t / 2
    yb0 = min(y_floor_bot, y_t0 - p.t_cap)
    yb1 = max(p.wall_top, y_t1 + p.t_cap)

    # floor reaches the bed even when a wide belt makes the back taller than the node
    channel_part = prism(rrect(x_out0, x_out1, yb0, p.wall_top, p.r_plan), z_back_out, z_lip_top)
    back_cs = rrect(x_out0, x_out1, yb0, yb1, p.r_plan)
    back_inset = rrect(x_out0 + p.chamfer_body, x_out1 - p.chamfer_body,
                       yb0 + p.chamfer_body, yb1 - p.chamfer_body, p.r_plan - p.chamfer_body)
    back_part = Manifold.batch_hull([
        prism(back_inset, z_body, z_body + 0.01),
        prism(back_cs, z_body + p.chamfer_body, z_back_in - 0.5),
    ]) + prism(back_cs, z_back_out - 0.5, z_back_in - 0.5)
    shell = channel_part + back_part

    cuts = [
        box(-BIG, BIG, y_t0, y_t1, z_tun_back, z_back_out),                    # belt tunnel
        box(x_in0, x_in1, y_floor_top, BIG, z_back_in, z_lip_bot),             # node channel
        box(x_in0 + p.lip_over, x_in1 - p.lip_over, y_floor_top, BIG, z_lip_bot - 0.01, BIG),  # front slot
        box(x_out0 - 1, x_in0 + 0.01, *p.win_left_y, *p.win_z),               # side button, x = 0
        box(x_in1 - 0.01, x_out1 + 1, *p.win_right_y, *p.win_z),              # side button, x = 24
        box(*p.usb_x, yb0 - 1, y_floor_top + 0.01, z_back_in, BIG),   # USB-C and port
        box(*p.led_x, yb0 - 1, y_floor_top + 0.01, *p.led_z),          # charge LED
        Manifold.cylinder(p.washer_t + 0.01, p.washer_d / 2, circular_segments=72)
        .translate((p.washer_xy[0], p.washer_xy[1], z_back_in - p.washer_t)),  # washer pocket
    ]
    if p.text:
        cuts.append(text_cut(p, x_out0, y_start=13.3, z_mid=(z_back_in + z_lip_bot) / 2))
    cradle = shell - Manifold.batch_boolean(cuts, OpType.Add)

    ridges = []
    n = int((x_out1 - x_out0 - 4) // p.ridge_pitch)
    xs = np.linspace(x_out0 + 2.5, x_out1 - 2.5, n)
    tri = CrossSection([[(-0.6, 0.0), (0.6, 0.0), (0.0, p.ridge_h)]])
    for x in xs:  # ridges on the bridge, across the belt, so it cannot slide along x
        r = tri.extrude(h_t).rotate((90, 0, 0)).translate((x, y_t1, z_tun_back))
        ridges.append(r)
    cradle = cradle + Manifold.batch_boolean(ridges, OpType.Add)

    washer = Manifold.cylinder(1.6, 8.0, circular_segments=72) - Manifold.cylinder(
        1.6, 4.2, circular_segments=48)
    washer = washer.translate((p.washer_xy[0], p.washer_xy[1], z_back_in - 1.6))
    belt = box(x_out0 - 25, x_out1 + 25, y_c - p.belt_w / 2, y_c + p.belt_w / 2,
               z_tun_back + 0.3, z_back_out - 0.3)
    fit = cradle ^ box(-BIG, BIG, 31.0, 39.0, -BIG, BIG)
    return {"cradle": cradle, "washer": washer, "belt": belt, "fit_test": fit,
            "info": dict(depth=z_lip_top - z_body, width=x_out1 - x_out0, height=yb1 - yb0,
                         z_body=z_body, z_lip_top=z_lip_top)}


def to_trimesh(m: Manifold) -> trimesh.Trimesh:
    mesh = m.to_mesh()
    return trimesh.Trimesh(np.asarray(mesh.vert_properties)[:, :3], np.asarray(mesh.tri_verts), process=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("device_stl")
    ap.add_argument("out_dir")
    ap.add_argument("--belt", type=float, nargs="+", default=[38.0, 50.0])
    a = ap.parse_args()
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for w in a.belt:
        parts = build(replace(P(), belt_w=w))
        tag = f"belt{w:g}"
        for name in ("cradle", "fit_test"):
            to_trimesh(parts[name]).export(out / f"{name}_{tag}.stl")
        info = parts["info"]
        print(f"{tag}: {info['width']:.1f} x {info['height']:.1f} x {info['depth']:.1f} mm, "
              f"cradle {parts['cradle'].volume() / 1000:.2f} cm3, "
              f"fit test {parts['fit_test'].volume() / 1000:.2f} cm3")


if __name__ == "__main__":
    main()
