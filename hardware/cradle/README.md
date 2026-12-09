# Cradle v2: holding the node on the belt

**Status: concept, not built.** The node is now held by a magnetic clamp through the
belt instead (`docs/protocol.md`, section 2). This folder records the alternative that
was designed and set aside.

Version 1 held the node with a hook-and-loop pad on the outside of an elastic belt
(`docs/protocol.md`, section 2). The pad lets the node rock on the fabric, so the node
measures the movement of the pad as well as the movement of the pelvis. Version 2 is a
rigid cradle the belt threads through.

![Cradle v2 preview](cradle_v2_preview.png)

## What it has to do

| Need | How the cradle meets it |
| --- | --- |
| Move with the pelvis, not on top of it | Closed belt tunnel; eight ridges across the belt stop it sliding along; the StickS3's back magnet pulls the node onto a steel washer in the back wall, so there is no play between node and cradle |
| Same position and orientation every time | Node goes in one way only: it slides in from the top, screen out, USB-C down. Put in screen-first, the KEY1 bar (1 mm proud of the face) jams against the back wall. The stored gravity vector checks the rest |
| Survive landings | The floor takes the load: take-off and landing push the node down onto it; in flight it is weightless and the magnet holds it |
| Leave the interface free | Screen (sync flash), KEY1 and speaker on the front; both side buttons; USB-C and charge LED at the bottom, so the node charges in the cradle |
| Comfortable on the sacrum | Flat bridge against the body, edges chamfered 1 mm |

The fit was checked against M5Stack's own StickS3 model: 0 mm³ overlap, 0.25 mm
clearance each side, 0.20 mm behind, 0.15 mm under the rails.

## Files

| File | What |
| --- | --- |
| `cradle.py` | Parametric model (manifold3d). Every dimension is in the `P` dataclass |
| `cradle_belt38.stl`, `cradle_belt50.stl` | Cradles for 38 mm and 50 mm belts (28.1 × 49.0 × 23.9 mm and 28.1 × 55.4 × 23.9 mm) |
| `fit_test_belt38.stl` | An 8 mm slice of the cradle to check the fit and the belt before the full print. The two fit-test files are the same |
| `render.py` | The preview above |
| `render_views.py` | Clean renders of the 50 mm version: `cradle_worn.png`, `cradle_exploded.png`, `cradle_body_side.png` (z-buffer, so no part shows through another) |

Another belt width: `python cradle.py StickS3.stl . --belt 45`.

M5Stack's model is not in this repository. Get it from
[m5stack/M5_Hardware](https://github.com/m5stack/M5_Hardware), folder
`Products/K150_StickS3/Structures/StickS3.stl`.

## Printing

- PETG (PLA works too), 0.4 mm nozzle, 0.2 mm layers, 4 walls, 30 % infill.
- Stand it on its floor (USB-C end down), with a 5 mm brim and no supports. Every
  overhang is then a short bridge: the window tops, the tunnel roof and the washer
  pocket.
- Print the fit test first. The node should slide in under light finger force, and the
  belt should go through the tunnel with some effort. If the fit is wrong, change
  `c_side` or `belt_gap` and print again.

## Parts

- 1 × M8 flat washer, 16 mm × 1.6 mm (DIN 125), plain or zinc-plated steel. Not
  stainless: A2 stainless is barely magnetic.
- Superglue gel or two-part epoxy, to fix the washer in its pocket. Glue only joins
  the washer to the cradle; nothing is glued to the node or the belt.
- Optional: a 1 mm silicone sheet or anti-slip tape on the body side of the bridge.

## Fitting

1. Glue the washer into its pocket, flush, and leave it to cure.
2. Thread the belt through the tunnel, screen side facing away from the body.
3. Slide the node in from the top until it sits on the floor. You should feel the
   magnet pull it onto the back wall.
4. Put the cradle over the sacrum, between the dimples of the lower back, at the lower
   edge of the waistband. Tighten the belt to the marked position.
