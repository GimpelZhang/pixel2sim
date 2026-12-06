"""NeoWorld importer tests on a synthetic asset (T3 step 5)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import trimesh

from p2s.data.neoworld_import import import_asset
from p2s.dsl import AssetSpec

# Final link-local boxes: name -> (extents, centre)
BOXES = {
    "base": ((0.20, 0.20, 0.20), (0.0, 0.0, 0.10)),
    "lid": ((0.15, 0.08, 0.04), (0.05, 0.0, 0.25)),
    "knob": ((0.02, 0.02, 0.02), (-0.06, 0.0, 0.22)),
    "foot": ((0.04, 0.04, 0.01), (0.0, 0.0, 0.005)),
    "dial": ((0.01, 0.03, 0.03), (0.05, 0.0, 0.28)),
}

URDF = """<?xml version="1.0"?>
<robot name="asset_demo">
{links}
  <joint name="hinge" type="revolute">
    <parent link="base"/><child link="lid"/>
    <origin xyz="0 -0.10 0.20" rpy="0 0 0"/>
    <axis xyz="1 0 0"/><limit lower="0.0" upper="1.5"/>
    <dynamics damping="0.1" friction="0.01"/>
  </joint>
  <joint name="slide" type="prismatic">
    <parent link="base"/><child link="knob"/>
    <origin xyz="-0.06 0.0 0.22" rpy="0 0 0"/>
    <axis xyz="0 0 1"/><limit lower="0.0" upper="0.05"/>
    <mimic joint="hinge" multiplier="0.5" offset="0.0"/>
  </joint>
  <joint name="fix" type="fixed">
    <parent link="base"/><child link="foot"/>
    <origin xyz="0 0 0.005" rpy="0 0 0"/>
  </joint>
  <joint name="spin" type="continuous">
    <parent link="lid"/><child link="dial"/>
    <origin xyz="0.06 0.0 0.27" rpy="0 0 0"/>
    <axis xyz="1 0 0"/>
  </joint>
</robot>
"""

LINK_TMPL = """  <link name="{name}">
    <inertial>
      <origin xyz="0 0 0"/><mass value="1.0"/>
      <inertia ixx="0.01" ixy="0" ixz="0" iyy="0.01" iyz="0" izz="0.01"/>
    </inertial>
    <visual>
      <origin xyz="0 0 0" rpy="1.5707963267948966 0 0"/>
      <geometry><mesh filename="parts/{name}.glb"/></geometry>
    </visual>
    <collision name="{name}_hull_0">
      <origin xyz="0 0 0" rpy="0 0 0"/>
      <geometry><mesh filename="collisions/{name}_00.obj"/></geometry>
    </collision>
  </link>
"""


def make_asset(tmp_path: Path) -> Path:
    asset = tmp_path / "asset_demo"
    for sub in ("parts", "collisions"):
        (asset / sub).mkdir(parents=True)
    for name, (extents, centre) in BOXES.items():
        mesh = trimesh.creation.box(extents=extents)
        mesh.apply_translation(centre)
        # Dataset GLBs are glTF Y-up; the URDF visual rpy (+90 deg about X)
        # brings them back to Z-up.  Pre-rotate so import recovers `mesh`.
        inverse = trimesh.transformations.rotation_matrix(-np.pi / 2, [1, 0, 0])
        glb = mesh.copy()
        glb.apply_transform(inverse)
        glb.export(asset / "parts" / f"{name}.glb")
        mesh.export(asset / "collisions" / f"{name}_00.obj")

    (asset / "object.urdf").write_text(
        URDF.format(links="".join(LINK_TMPL.format(name=n) for n in BOXES)),
        encoding="utf-8")
    articulation = {
        "format": "neoworld_object_dataset", "version": 2, "object_id": "asset_demo",
        "coordinates": {"handedness": "right", "up_axis": "+z",
                        "front_axis": "-y", "units": "m",
                        "rotation_rpy_convention": "extrinsic XYZ"},
        "links": [{"name": n, "mesh": f"parts/{n}.glb",
                   "mesh_to_link_rpy": [1.5707963267948966, 0, 0]} for n in BOXES],
        "joints": [{"name": "hinge", "joint_type": "revolute", "q0": 0.3},
                   {"name": "slide", "joint_type": "prismatic", "q0": 0.0},
                   {"name": "fix", "joint_type": "fixed", "q0": 0.0},
                   {"name": "spin", "joint_type": "continuous", "q0": 0.1}],
        "materials": {"wood": {"base_color_linear": [0.5, 0.4, 0.3, 1.0],
                               "metallic": 0.0, "roughness": 0.5}},
    }
    (asset / "articulation.json").write_text(json.dumps(articulation), encoding="utf-8")
    physics = {"collision_exclusions": [["base", "lid"], ["lid", "dial"]],
               "joint_profile_inference": {"hinge": {"behavior": "hold"}}}
    (asset / "physics.json").write_text(json.dumps(physics), encoding="utf-8")
    return asset


def test_import_structure_matches_source(tmp_path: Path) -> None:
    asset = make_asset(tmp_path)
    out = tmp_path / "run"
    spec = import_asset(asset, out)

    assert isinstance(spec, AssetSpec)
    assert len(spec.links) == len(BOXES) == 5
    assert len(spec.joints) == 4
    assert {l.name for l in spec.links} == set(BOXES)
    assert {j.name for j in spec.joints} == {"hinge", "slide", "fix", "spin"}
    assert spec.joint_by_name("hinge").type == "revolute"
    assert spec.joint_by_name("spin").type == "continuous"
    assert spec.joint_by_name("hinge").q0 == 0.3
    assert spec.joint_by_name("slide").mimic.joint == "hinge"
    assert spec.joint_by_name("slide").mimic.multiplier == 0.5
    assert spec.link_by_name("lid").parent_joint == "hinge"
    assert spec.contact_exclusions == [["base", "lid"], ["lid", "dial"]]
    assert spec.physics_override["links"]["base"]["mass"] == 1.0
    assert spec.source["kind"] == "neoworld"


def test_import_converts_y_up_to_z_up(tmp_path: Path) -> None:
    asset = make_asset(tmp_path)
    out = tmp_path / "run"
    spec = import_asset(asset, out)

    assert (out / "spec.json").exists()
    lid = spec.link_by_name("lid")
    assert lid.solids[0].primitive == "mesh_file"
    obj_path = out / lid.solids[0].params["path"]
    assert obj_path.exists()

    mesh = trimesh.load(obj_path, force="mesh")
    extents, centre = BOXES["lid"]
    expected_min = np.asarray(centre) - np.asarray(extents) / 2
    expected_max = np.asarray(centre) + np.asarray(extents) / 2
    assert np.allclose(mesh.bounds[0], expected_min, atol=1e-6)
    assert np.allclose(mesh.bounds[1], expected_max, atol=1e-6)

    # Collision hulls are copied into the run directory too.
    assert (out / lid.collision_override[0].params["path"]).exists()


def test_import_spec_roundtrip(tmp_path: Path) -> None:
    asset = make_asset(tmp_path)
    spec = import_asset(asset, tmp_path / "run")
    loaded = AssetSpec.from_json(tmp_path / "run" / "spec.json")
    assert loaded.to_dict() == spec.to_dict()
