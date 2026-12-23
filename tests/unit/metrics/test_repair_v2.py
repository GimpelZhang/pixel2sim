"""Phase 8 P5: repair_v2 driven by manifold3d penetrating pairs (smoke test)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest


def _box_obj(path: Path, extents=(1.0, 1.0, 1.0)):
    import trimesh

    path.parent.mkdir(parents=True, exist_ok=True)
    trimesh.creation.box(extents=extents).export(path)


def _object_xml(root: Path, object_id: str, pose, mesh_name="box.obj"):
    directory = root / "objects" / object_id
    (directory / "meshes").mkdir(parents=True, exist_ok=True)
    _box_obj(directory / "meshes" / mesh_name)
    xml = f'''<mujoco model="{object_id}">
  <compiler angle="radian" meshdir="meshes"/>
  <asset><mesh name="v_mesh" file="{mesh_name}"/></asset>
  <worldbody>
    <body name="{object_id}__body" pos="0 0 0">
      <freejoint name="{object_id}_free"/>
      <inertial pos="0 0 0" mass="1" diaginertia="0.1 0.1 0.1"/>
      <geom name="{object_id}_v" type="mesh" mesh="v_mesh" group="2" contype="0" conaffinity="0" mass="0"/>
      <geom name="{object_id}_col" type="box" size="0.5 0.5 0.5" contype="1" conaffinity="1"/>
    </body>
  </worldbody>
</mujoco>
'''
    (directory / "object.xml").write_text(xml, encoding="utf-8")
    (directory / "fit.json").write_text(json.dumps({
        "pose": {"xyz": list(pose), "rpy": [0.0, 0.0, 0.0]},
        "source": "test_fixture"}), encoding="utf-8")
    facts = {"object_id": object_id, "bbox": {
        "min": [pose[0] - 0.5, pose[1] - 0.5, pose[2] - 0.5],
        "max": [pose[0] + 0.5, pose[1] + 0.5, pose[2] + 0.5],
        "size": [1.0, 1.0, 1.0],
        "center": list(pose)}}
    (directory / "facts.json").write_text(json.dumps(facts), encoding="utf-8")


def _make_run(root: Path, centers):
    (root / "scene").mkdir(parents=True, exist_ok=True)
    objects = []
    for index, center in enumerate(centers):
        oid = chr(ord("a") + index)
        _object_xml(root, oid, center)
        objects.append({"object_id": oid, "category": "box", "free": True})
    plan = {"scene_id": root.name, "objects": objects}
    (root / "scene" / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    (root / "scene" / "free_objects.json").write_text(
        json.dumps({"free_objects": [o["object_id"] for o in objects]}),
        encoding="utf-8")


def test_repair_v2_separates_penetrating_pair_and_no_op_negative(tmp_path):
    from tools.phase8.repair_v2 import repair_run

    overlapping = tmp_path / "overlap"
    _make_run(overlapping, [[0.0, 0.0, 0.0], [0.5, 0.0, 0.0]])
    ledger = repair_run(overlapping, tmp_path / "overlap_fixed",
                        max_iterations=12)
    assert ledger["before"]["ppen_percent"] > 0
    assert ledger["after"]["ppen_percent"] < ledger["before"]["ppen_percent"]
    assert ledger["moves"], "expected at least one trust-interval move"
    for move in ledger["moves"]:
        assert abs(move["delta_m"]) <= move["allowance_m"] + 1e-9
    assert (tmp_path / "overlap_fixed" / "repair_v2_ledger.json").exists()

    separated = tmp_path / "separated"
    _make_run(separated, [[0.0, 0.0, 0.0], [3.0, 0.0, 0.0]])
    neg = repair_run(separated, tmp_path / "separated_fixed", max_iterations=4)
    assert neg["before"]["ppen_percent"] == 0.0
    assert neg["moves"] == []
