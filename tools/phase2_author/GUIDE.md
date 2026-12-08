# Phase 2 benchmark programs: authoring guide

This guide is for whoever refines the parametric programs of the Phase 2
benchmark objects (task P4 step 4 / P8 step 3 of
`~/robot/pixel2sim_phase2_plan.md`). Work through one object at a time.

## Goal

For each object, write `program_refined.py` so that the program's silhouette
matches the ground truth in **all four views**. The target is a mean IoU of at
least 0.90 with no view below 0.85. A later GPU fit adjusts the numbers, but it
cannot fix a wrong structure, so the structure has to be right.

## Hard rules

- **CPU only.** Use only the tool below. Do not run `p2s fit`,
  `p2s benchmark ...`, Blender renders, or anything that needs the GPU: another
  session is running timed jobs on it.
- Do not modify `program.py`, anything else under the object directory, or any
  other file in the repository. Write only `program_refined.py` in the object
  directory. Do not commit.
- Keep every link of the object, with the same link names, and keep the joint
  lines of the existing `program.py` unchanged (names, parents, children,
  types, axes, origins, limits, mimic values).

## The tool

```
tools/run.sh python tools/phase2_author/author_view.py --object <object_id> \
        [--program /mnt/E/pixel2sim/benchmark_p2/<object_id>/program_refined.py] \
        [--profile link_a,link_b] [--bands 12]
```

Run it from the repository root. It takes about half a minute. It prints:

- per link: the link frame's origin in object coordinates, the link's bounding
  box in object coordinates, and the largest shells of the link mesh with their
  local centre, dimensions and fill ratio (volume / bounding-box volume; near 1
  means a solid box, near 0 means a thin shell);
- with `--profile`: the horizontal extents of the named links in height bands;
- with `--program`: the mean IoU, the IoU of each view, and the IoU of each
  link against the visible ground-truth part mask.

It also writes `author_sheet.png` in the object directory. Open it with the
Read tool. It has three rows of four views (front, side, top-front, isometric):

1. the rendered object;
2. the same views with each link's ground-truth mask tinted (legend at the
   bottom);
3. with `--program`: overlap of the predicted and target silhouettes.
   Yellow is overlap, red is predicted but missing in the target, green is
   target but missing in the prediction.

First run the tool without `--program` and study rows 1 and 2 to understand the
object's structure. Then write the program and iterate with `--program`.

## Program conventions

- Units are metres, `+Z` is up, `-Y` is the front. See the humidifier example:
  `/mnt/E/pixel2sim/benchmark_p2/hh_room_humidifier-e3830e45d6--00003/program_refined.py`.
- Start with `from p2s.dsl import Program` and `p = Program("<object_id>")`,
  and end with `p.build()`.
- Each link is created with `name = p.link("<link name>", material="default")`.
  **Geometry is written in the link's own frame.** For a child link, that frame
  has its origin at the joint origin and is rotated by the joint's `rpy`. The
  tool prints each link frame's origin in object coordinates; a point at local
  `(x, y, z)` of a link with an unrotated frame sits at `origin + (x, y, z)` in
  object coordinates. Do not add the joint origin to the child's geometry a
  second time.
- Declare 4 to 20 named constants with `v = p.param("name", value)` and use
  them in the geometry. A declared constant may only take part in arithmetic.
  Fixed numbers (centres that will not be fitted) can be written as literals.
- Primitives (all take `center=(x, y, z)` and, except `sphere`, `rpy=(r, p, y)`
  in radians):
  - `box(size=(x, y, z))`: full edge lengths.
  - `rounded_box(size=(x, y, z), radius=r)`.
  - `cylinder(radius=r, height=h)`: axis along local `+Z` before `rpy`.
  - `sphere(radius=r)`.
  - `extrude(profile=[(x, y), ...], height=h, holes=[...])`: an XY polygon
    (counter-clockwise) extruded along `+Z` from the centre plane.
  - `revolve(profile=[(r, z), ...])`: an (r, z) profile revolved around `+Z`.
  - `loft(profiles=[[(x, y), ...], ...], z_positions=[...])`: sections with the
    same vertex count stacked along `+Z`.
  - `tube(path=[(x, y, z), ...], radius=r)`.
- Several solids in one link may overlap; they are not merged.
- To tilt a cylinder so its axis points along a unit vector
  `(0, -sin t, cos t)`, use `rpy=(t, 0, 0)`.

## How to choose primitives

- Fill ratio near 0.9 or above with three different dimensions: a box.
- Round objects: `cylinder` or `revolve`. Use `--profile` to read the radius at
  several heights and build the profile from it.
- Flat parts with a non-rectangular outline: `extrude`.
- Thin frames, rings, handles: thin boxes or `tube`.
- Ignore details that do not change the silhouette (small feet, slots, screws).
  Tiny carrier links (a 1 mm box in the draft) can stay as they are.

## When the object cannot be modelled

Some objects are made of thin, curved or irregular parts that no combination
of the primitives can approximate (for example a thin ring on a wire stand). If
after three iterations the mean IoU is still below 0.70, stop, keep your best
`program_refined.py`, and report the object as "replace" with the reason.

## Report

For each object report: the object id, the mean IoU and the four per-view
values of your final program, and either "done" or "replace" with the reason.
