#!/usr/bin/env python3
"""Generate the P4 collider-strategy experiment programs (design session).

For five cavity objects, emit two DSL programs each:
  wallboard_<name>.py  — hollow body assembled from wall boxes (guide §2 style)
  solid_<name>.py      — the same body as one extruded shell with a cavity hole
                         (the "整壳减内腔" style the guide warns about)

The moving links and joints are identical in both variants, so any difference in
penetration findings is attributable to the body construction alone.  Run:

    python tools/phase3_collider_exp/make_programs.py

then `p2s validate` each output; see README.md for the comparison protocol.
"""

from pathlib import Path

OUT = Path(__file__).resolve().parent

# name -> dict(W, D, H, t, movers=[(link, kind, params)], note)
OBJECTS = {
    "cabinet_bifold": dict(
        source="fur_bifold_storage_cabinet-bc38310f49--00002",
        W=1.40, D=0.54, H=0.86, t=0.02, front="open",
        movers=[
            ("door_left", "panel_zhinge", dict(w=0.65, h=0.66, th=0.035, side=1,
                                               origin=(-0.70, -0.27, 0.43), axis=(0, 0, 1),
                                               limits=(-1.66, 0.0))),
            ("door_right", "panel_zhinge", dict(w=0.65, h=0.66, th=0.035, side=-1,
                                                origin=(0.70, -0.27, 0.43), axis=(0, 0, 1),
                                                limits=(0.0, 1.66))),
            ("inner_drawer", "box_fixed", dict(size=(0.62, 0.46, 0.15),
                                               center=(0.0, 0.02, 0.25))),
        ],
    ),
    "safe": dict(
        source="safety_compact_security_safe-05e3dffd1c--00001",
        W=0.50, D=0.44, H=0.358, t=0.02, front="open",
        movers=[
            ("door", "panel_zhinge", dict(w=0.45, h=0.32, th=0.035, side=-1,
                                          origin=(0.25, -0.22, 0.183), axis=(0, 0, 1),
                                          limits=(0.0, 1.57))),
            ("shelf", "box_fixed", dict(size=(0.44, 0.37, 0.03),
                                        center=(0.0, 0.0, 0.12))),
        ],
    ),
    "caddy": dict(
        source="bath_movable_shower_caddy-4127b550a8--00002",
        W=0.34, D=0.23, H=0.181, t=0.015, front="open",
        movers=[
            ("tray", "box_slide", dict(size=(0.30, 0.15, 0.08), center_z=0.027,
                                       origin=(0.0, -0.115, 0.03), axis=(0, -1, 0),
                                       limits=(0.0, 0.15))),
        ],
    ),
    "organizer": dict(
        source="fur_swivel_drawer_organizer-82a2c987bc--00001",
        W=0.396, D=0.226, H=0.319, t=0.015, front="open",
        movers=[
            ("drawer_low", "box_slide", dict(size=(0.28, 0.15, 0.062),
                                             origin=(0.0, -0.113, 0.076),
                                             axis=(0, -1, 0), limits=(0.0, 0.15))),
            ("drawer_mid", "box_slide", dict(size=(0.28, 0.15, 0.062),
                                             origin=(0.0, -0.113, 0.160),
                                             axis=(0, -1, 0), limits=(0.0, 0.15))),
        ],
    ),
    "speaker": dict(
        source="aud_stationary_powered_speaker_rigid_controls-5127652201--00004",
        W=0.26, D=0.257, H=0.363, t=0.02, front="panel",
        movers=[
            ("knob", "cyl_xhinge", dict(r=0.037, h=0.019,
                                        origin=(0.1415, -0.06, 0.235), axis=(-1, 0, 0),
                                        limits=(-2.36, 2.36))),
        ],
    ),
}


def wallboard_body(W, D, H, t, front):
    """Five wall boxes (+ front panel for the speaker), 1 mm seams."""
    s = 0.001
    boards = [
        f'body.box(size=({t}, {D}, {H}), center=({-W/2 + t/2}, 0, {H/2}))',
        f'body.box(size=({t}, {D}, {H}), center=({W/2 - t/2}, 0, {H/2}))',
        f'body.box(size=({W - 2*t}, {t}, {H}), center=(0, {D/2 - t/2}, {H/2}))',
        f'body.box(size=({W - 2*t}, {D - 2*t}, {t}), center=(0, 0, {H - t/2}))',
        f'body.box(size=({W - 2*t}, {D - 2*t}, {t}), center=(0, 0, {t/2}))',
    ]
    if front == "panel":
        boards.append(f'body.box(size=({W - 2*t}, {t}, {H - 2*t}), center=(0, {-D/2 + t/2}, {H/2}))')
    # front=="open": no front wall — the movers exit through the opening
    return "\n".join(boards)


def solid_body(W, D, H, t):
    """One C-shaped shell extruded along z: a single mesh with a cavity that is
    open at the front, matching the wallboard variant's opening."""
    prof = [(-W/2, -D/2), (-W/2 + t, -D/2), (-W/2 + t, D/2 - t),
            (W/2 - t, D/2 - t), (W/2 - t, -D/2), (W/2, -D/2),
            (W/2, D/2), (-W/2, D/2)]
    pts = ", ".join(f"({x:.4f}, {y:.4f})" for x, y in prof)
    return (f'body.solid("extrude", {{\n'
            f'    "profile": [{pts}],\n'
            f'    "height": {H},\n'
            f'}}, center=(0, 0, {H/2}))')


def mover_code(link, kind, p):
    if kind == "panel_zhinge":
        # panel hangs outside the front face: local x extends from the hinge, y clears the wall
        side = p.get("side", 1)
        cx = side * (p["w"] / 2 + 0.006)
        cy = -(p["th"] / 2 + 0.002)
        return (f'{link} = p.link("{link}", material="default")\n'
                f'{link}.box(size=({p["w"]}, {p["th"]}, {p["h"]}), center=({cx}, {cy}, 0))')
    if kind == "box_slide":
        sx, sy, sz = p["size"]
        # tray/drawer sits inside the cavity and slides out along -y
        cz = p.get("center_z", 0.0)
        return (f'{link} = p.link("{link}", material="default")\n'
                f'{link}.box(size=({sx}, {sy}, {sz}), center=(0, 0.10, {cz}))')
    if kind == "box_swivel":
        sx, sy, sz = p["size"]
        # drawer hangs inside the frame from its swivel hinge with 5 mm clearance
        return (f'{link} = p.link("{link}", material="default")\n'
                f'{link}.box(size=({sx}, {sy}, {sz}), center=({sx/2 + 0.005}, 0, 0))')
    if kind == "box_fixed":
        sx, sy, sz = p["size"]
        cx, cy, cz = p["center"]
        return (f'{link} = p.link("{link}", material="default")\n'
                f'{link}.box(size=({sx}, {sy}, {sz}), center=(0, 0, 0))')
    if kind == "cyl_xhinge":
        # side-mounted knob: cylinder axis along x, centred on its own joint axis
        return (f'{link} = p.link("{link}", material="default")\n'
                f'{link}.cylinder(radius={p["r"]}, height={p["h"]}, center=(0, 0, 0), rpy=(0, 1.5708, 0))')
    raise ValueError(kind)


def joint_code(link, kind, p, index):
    if kind == "panel_zhinge":
        return (f'p.joint("{link}_swing", parent="body", child="{link}", type="revolute",\n'
                f'        axis={p["axis"]}, origin={p["origin"]}, limits={p["limits"]}, q0=0.0)')
    if kind == "box_slide":
        return (f'p.joint("{link}_slide", parent="body", child="{link}", type="prismatic",\n'
                f'        axis={p["axis"]}, origin={p["origin"]}, limits={p["limits"]}, q0=0.0)')
    if kind == "box_swivel":
        return (f'p.joint("{link}_swivel", parent="body", child="{link}", type="revolute",\n'
                f'        axis={p["axis"]}, origin={p["origin"]}, limits={p["limits"]}, q0=0.0)')
    if kind == "cyl_xhinge":
        return (f'p.joint("{link}_turn", parent="body", child="{link}", type="revolute",\n'
                f'        axis={p["axis"]}, origin={p["origin"]}, limits={p["limits"]}, q0=0.0)')
    if kind == "box_fixed":
        cx, cy, cz = p["center"]
        return (f'p.joint("{link}_fix", parent="body", child="{link}", type="fixed",\n'
                f'        axis=(0, 0, 1), origin=({cx}, {cy}, {cz}))')
    raise ValueError(kind)


def program_text(name, obj, variant):
    W, D, H, t = obj["W"], obj["D"], obj["H"], obj["t"]
    lines = [f'"""{name} ({variant} body) — P4 collider experiment, source {obj["source"]}."""',
             "from p2s.dsl import Program", "",
             f'p = Program("{name}_{variant}")',
             "body = p.link(\"body\", material=\"default\")",
             wallboard_body(W, D, H, t, obj["front"]) if variant == "wallboard"
             else (solid_body(W, D, H, t) if variant == "solid"
                   else f'body.box(size=({W}, {D}, {H}), center=(0, 0, {H/2}))'), ""]
    for i, (link, kind, p_) in enumerate(obj["movers"]):
        lines.append(mover_code(link, kind, p_))
        lines.append("")
    for i, (link, kind, p_) in enumerate(obj["movers"]):
        lines.append(joint_code(link, kind, p_, i))
    lines += ["p.build()", ""]
    return "\n".join(lines)


def main() -> int:
    for name, obj in OBJECTS.items():
        for variant in ("wallboard", "solid", "convex"):
            path = OUT / f"{variant}_{name}.py"
            path.write_text(program_text(name, obj, variant), encoding="utf-8")
            print("wrote", path.name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
