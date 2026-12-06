#!/usr/bin/env python3
"""S1 spike: mj_geomDistance semantics for the T8 joint-sweep design.

Questions from T0:
  1. Does it return a NEGATIVE value when geoms interpenetrate?
  2. Does collision filtering (parent/child weld filter, `<contact><exclude>`,
     contype/conaffinity=0) affect the direct query?
  3. Must mj_forward run first (is a fresh mjData useless)?

Run inside the p2s env:  python tools/spikes/s1_geomdistance.py
"""

from __future__ import annotations

import json

import mujoco
import numpy as np

# Articulated parent/child, boxes overlapping by 2 cm in y.
ARTICULATED = """
<mujoco model="s1_articulated">
  <compiler angle="radian"/>
  <worldbody>
    <body name="frame" pos="0 0 0">
      <geom name="frame_geom" type="box" size="0.20 0.02 0.20" mass="1"/>
      <body name="leaf" pos="0 0.02 0">
        <joint name="hinge" type="hinge" axis="0 0 1" range="-1.57 0"/>
        <geom name="leaf_geom" type="box" size="0.10 0.02 0.10" mass="1"/>
      </body>
    </body>
  </worldbody>
</mujoco>
"""

# Welded child (no joint): MuJoCo's automatic parent/child filter applies.
WELDED = ARTICULATED.replace(
    '<joint name="hinge" type="hinge" axis="0 0 1" range="-1.57 0"/>', "")

# Explicit exclusion, exactly what T7 writes for non-adjacent links.
EXCLUDED = ARTICULATED.replace(
    "</mujoco>",
    '<contact><exclude body1="frame" body2="leaf"/></contact></mujoco>')


def load(xml: str) -> mujoco.MjModel:
    try:
        return mujoco.MjModel.from_xml_string(xml)
    except AttributeError:  # pragma: no cover - older bindings
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False) as fh:
            fh.write(xml)
            path = fh.name
        return mujoco.MjModel.from_xml_path(path)


def geom(model: mujoco.MjModel, name: str) -> int:
    return mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_GEOM, name)


def ncon_between(data: mujoco.MjData, a: int, b: int) -> int:
    return sum(1 for i in range(data.ncon)
               if {int(data.contact[i].geom1), int(data.contact[i].geom2)} == {a, b})


def distance(model: mujoco.MjModel, data: mujoco.MjData, a: int, b: int) -> float:
    return float(mujoco.mj_geomDistance(model, data, a, b, 1.0, np.zeros(6)))


def probe(xml: str, label: str, disable_collision: bool = False) -> dict:
    model = load(xml)
    data = mujoco.MjData(model)
    ga, gb = geom(model, "frame_geom"), geom(model, "leaf_geom")
    data.qpos[:] = 0.0

    before = distance(model, data, ga, gb)          # fresh mjData, no forward
    mujoco.mj_forward(model, data)
    after = distance(model, data, ga, gb)
    result = {
        "case": label,
        "distance_before_mj_forward": before,
        "distance_after_mj_forward": after,
        "collision_pass_contacts_for_pair": ncon_between(data, ga, gb),
    }
    if disable_collision:
        model.geom_contype[:] = 0
        model.geom_conaffinity[:] = 0
        mujoco.mj_forward(model, data)
        result["distance_with_contype_conaffinity_zero"] = distance(model, data, ga, gb)
        result["collision_pass_contacts_with_zero_affinity"] = ncon_between(data, ga, gb)
    return result


def main() -> int:
    cases = [probe(ARTICULATED, "articulated_parent_child"),
             probe(WELDED, "welded_parent_child"),
             probe(EXCLUDED, "explicit_contact_exclude"),
             probe(ARTICULATED, "contype_conaffinity_zero", disable_collision=True)]

    art = cases[0]
    weld = cases[1]
    excl = cases[2]
    zero = cases[3]
    summary = {
        "q1_negative_penetration": art["distance_after_mj_forward"] < 0,
        "q2_ignores_weld_filter": (weld["collision_pass_contacts_for_pair"] == 0
                                   and weld["distance_after_mj_forward"] < 0),
        "q2_ignores_exclude": (excl["collision_pass_contacts_for_pair"] == 0
                               and excl["distance_after_mj_forward"] < 0),
        "q2_ignores_contype_conaffinity": (zero["collision_pass_contacts_with_zero_affinity"] == 0
                                           and zero["distance_with_contype_conaffinity_zero"] < 0),
        "q3_needs_mj_forward": (art["distance_before_mj_forward"] == 0.0
                                and art["distance_after_mj_forward"] != 0.0),
    }
    print(json.dumps({"cases": cases, "summary": summary}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
