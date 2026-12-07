"""T7 MJCF/URDF export tests on a handcrafted run directory."""

from __future__ import annotations

import json
from pathlib import Path

import mujoco
import numpy as np
import trimesh

from p2s.dsl import Program
from p2s.physics_export.export import export_asset
from p2s.physics_export.urdf_export import compare_fk


def make_run(tmp_path: Path, mimic: bool = False, q0: float = 0.05) -> Path:
    p = Program("drawer_demo")
    body = p.link("body", material="wood")
    body.box(size=(0.40, 0.35, 0.60), center=(0, 0, 0.30))
    drawer = p.link("drawer", material="wood")
    drawer.box(size=(0.36, 0.30, 0.15), center=(0, 0.30, 0.42))
    p.joint("slide", parent="body", child="drawer", type="prismatic",
            axis=(0, -1, 0), origin=(0, 0.15, 0.42), limits=(0.0, 0.25), q0=q0)
    if mimic:
        p.link("handle").box(size=(0.02, 0.02, 0.02), center=(0, 0.45, 0.42))
        p.joint("handle_turn", parent="drawer", child="handle", type="revolute",
                axis=(0, 0, 1), origin=(0, 0.45, 0.42), limits=(0.0, 1.0),
                q0=0.1, mimic_joint="slide", mimic_multiplier=-1.0)
    spec = p.build()
    run = tmp_path / "run"
    (run / "meshes" / "visual").mkdir(parents=True)
    spec.to_json(run / "spec.json")
    for link in spec.links:
        solid = link.solids[0]
        mesh = trimesh.creation.box(extents=solid.params["size"])
        mesh.apply_translation(solid.pose.xyz)
        mesh.export(run / "meshes" / "visual" / f"{link.name}.obj")
    return run


def test_export_writes_loadable_mjcf_and_urdf(tmp_path: Path) -> None:
    run = make_run(tmp_path)
    result = export_asset(run, workers=1)

    assert result.checks["loads_in_mujoco"] is True
    assert result.checks["fk"]["ok"], result.checks["fk"]
    for name in ("object.xml", "scene.xml", "object.urdf", "physics.json"):
        assert (run / name).exists()

    model = mujoco.MjModel.from_xml_path(str(run / "scene.xml"))
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    assert np.all(np.isfinite(data.qpos))

    object_xml = (run / "object.xml").read_text(encoding="utf-8")
    assert 'ref="0.05"' in object_xml
    assert "freejoint" in object_xml

    urdf = (run / "object.urdf").read_text(encoding="utf-8")
    assert 'lower="-0.05"' in urdf and 'upper="0.2"' in urdf

    physics = json.loads((run / "physics.json").read_text(encoding="utf-8"))
    assert physics["object_id"] == "drawer_demo"
    assert physics["links"]["body"]["mass"] > 0
    assert physics["joints"]["slide"]["q0"] == 0.05


def test_wrong_urdf_origin_is_caught_by_compare_fk(tmp_path: Path) -> None:
    run = make_run(tmp_path)
    export_asset(run, workers=1)
    from p2s.dsl import AssetSpec

    spec = AssetSpec.from_json(run / "spec.json")
    urdf_text = (run / "object.urdf").read_text(encoding="utf-8")
    broken = urdf_text.replace('<origin xyz="0 0.15 0.42" rpy="0 0 0"/>',
                               '<origin xyz="0 0.16 0.42" rpy="0 0 0"/>')
    assert broken != urdf_text
    broken_path = run / "object_broken.urdf"
    broken_path.write_text(broken, encoding="utf-8")

    fk = compare_fk(run / "object.xml", broken_path, spec)
    assert not fk["ok"]
    assert fk["max_position_error_m"] > 1e-6


def test_anchored_has_no_freejoint(tmp_path: Path) -> None:
    run = make_run(tmp_path)
    export_asset(run, anchored=True, workers=1)
    xml = (run / "object.xml").read_text(encoding="utf-8")
    assert "freejoint" not in xml
    mujoco.MjModel.from_xml_path(str(run / "scene.xml"))


def test_bad_inertia_is_reported_and_model_still_loads(tmp_path: Path) -> None:
    run = make_run(tmp_path)
    spec = json.loads((run / "spec.json").read_text(encoding="utf-8"))
    spec["physics_override"] = {"links": {"drawer": {
        "mass": 1.0, "com": [0, 0.3, 0.42],
        "inertia": {"ixx": 0.0, "ixy": 0, "ixz": 0, "iyy": 0.01, "iyz": 0, "izz": 0.01},
    }}, "joints": {}}
    (run / "spec.json").write_text(json.dumps(spec), encoding="utf-8")

    result = export_asset(run, workers=1)
    categories = [f["category"] for f in result.findings]
    assert "inertia_consistency_failed" in categories
    mujoco.MjModel.from_xml_path(str(run / "scene.xml"))


def test_mimic_equality_and_urdf_offset(tmp_path: Path) -> None:
    run = make_run(tmp_path, mimic=True, q0=0.05)
    result = export_asset(run, workers=1)
    xml = (run / "object.xml").read_text(encoding="utf-8")
    assert "<equality>" in xml
    assert 'joint1="handle_turn" joint2="slide"' in xml
    # MuJoCo equality works on qpos-ref, so the constant is shifted:
    # b + m*q0_master - q0_child = 0 + (-1)*0.05 - 0.1 = -0.15.
    assert 'polycoef="-0.15 -1 0 0 0"' in xml

    import mujoco

    model = mujoco.MjModel.from_xml_path(str(run / "object.xml"))
    data = mujoco.MjData(model)
    master = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, "slide")
    child = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, "handle_turn")
    value = 0.2  # master absolute
    data.qpos[model.jnt_qposadr[master]] = value
    data.qpos[model.jnt_qposadr[child]] = -1.0 * value  # b + m*value = -0.2
    mujoco.mj_forward(model, data)
    equality = [abs(float(data.efc_pos[i])) for i in range(data.nefc)
                if int(data.efc_type[i]) == int(mujoco.mjtConstraint.mjCNSTR_EQUALITY)]
    assert equality and max(equality) < 1e-8, equality

    urdf = (run / "object.urdf").read_text(encoding="utf-8")
    # b_urdf = b + m*q0_master - q0_child = 0 + (-1)*0.05 - 0.1 = -0.15
    assert 'joint="slide" multiplier="-1" offset="-0.15"' in urdf
    assert result.checks["fk"]["skipped_mimic_joints"] == ["handle_turn"]


def test_solimp_friction_and_mimic_solver_are_written(tmp_path: Path) -> None:
    run = make_run(tmp_path, mimic=True)
    spec = json.loads((run / "spec.json").read_text(encoding="utf-8"))
    spec["physics_override"] = {
        "links": {},
        "joints": {
            "slide": {"solimp_friction": [0.9999, 0.9999, 0.001, 0.5, 2.0]},
            "handle_turn": {"mimic_solver": {
                "solref": [0.002, 1.0],
                "solimp": [0.9999, 0.9999, 0.001, 0.5, 2.0]}},
        },
    }
    (run / "spec.json").write_text(json.dumps(spec), encoding="utf-8")
    export_asset(run, workers=1)
    xml = (run / "object.xml").read_text(encoding="utf-8")
    assert 'solimpfriction="0.9999 0.9999 0.001 0.5 2"' in xml
    assert 'solref="0.002 1"' in xml
    assert 'solimp="0.9999 0.9999 0.001 0.5 2"' in xml


def test_collision_friction_uses_priors_and_floor_is_configurable(tmp_path: Path) -> None:
    run = make_run(tmp_path)
    export_asset(run, workers=1)
    xml = (run / "object.xml").read_text(encoding="utf-8")
    # wood is an assumed prior (0.5 sliding friction) in physics_priors.yaml.
    assert 'friction="0.5 0.005 0.0001"' in xml
    scene = (run / "scene.xml").read_text(encoding="utf-8")
    assert 'friction="0.6 0.005 0.0001"' in scene
