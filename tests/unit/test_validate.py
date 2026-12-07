"""T9 validation, determinism, and run-all tests."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import trimesh

from p2s.dsl import Program
from p2s.eval_benchmark.run_all import run_all
from p2s.physics_export.export import export_asset
from p2s.physics_export.validate import validate_asset


def make_run(tmp_path: Path, overlap: bool = False, name: str = "rigid") -> Path:
    p = Program(name)
    p.link("base", material="wood").box(size=(0.2, 0.2, 0.2), center=(0, 0, 0.1))
    if overlap:
        p.link("lid", material="wood").box(size=(0.2, 0.2, 0.2), center=(0, 0, 0.1))
        p.joint("weld", parent="base", child="lid", type="fixed")
    spec = p.build()
    run = tmp_path / name
    (run / "meshes" / "visual").mkdir(parents=True)
    spec.to_json(run / "spec.json")
    for link in spec.links:
        mesh = trimesh.creation.box(extents=link.solids[0].params["size"])
        mesh.apply_translation(link.solids[0].pose.xyz)
        mesh.export(run / "meshes" / "visual" / f"{link.name}.obj")
    export_asset(run, workers=1)
    return run


def test_rigid_object_passes_validation(tmp_path: Path) -> None:
    run = make_run(tmp_path)
    report = validate_asset(run)
    assert report["passed"] is True, report["findings"]
    for key in ("asset_id", "timestamp", "duration_s", "findings", "checks",
                "thresholds", "passed"):
        assert key in report
    assert (run / "report.json").exists() and (run / "report.md").exists()
    assert report["checks"]["steady"]["nan_detected"] is False


def test_overlapping_fixed_child_reports_rest_overlap(tmp_path: Path) -> None:
    run = make_run(tmp_path, overlap=True)
    report = validate_asset(run)
    assert report["passed"] is False
    categories = {f["category"] for f in report["findings"]}
    assert "rest_overlap" in categories


def test_report_is_deterministic_except_timestamp_and_duration(tmp_path: Path) -> None:
    run = make_run(tmp_path)
    first = validate_asset(run)
    second = validate_asset(run)
    for report in (first, second):
        report.pop("timestamp")
        report.pop("duration_s")
    assert first == second


def _rigid_asset(tmp_path: Path, overlap: bool = False, name: str = "asset") -> Path:
    asset = tmp_path / name
    (asset / "parts").mkdir(parents=True)
    (asset / "collisions").mkdir()
    names = ["base", "lid"] if overlap else ["base"]
    for i, link_name in enumerate(names):
        mesh = trimesh.creation.box(extents=(0.2, 0.2, 0.2))
        centre = (0, 0, 0.1) if not overlap else (0, 0, 0.1)
        mesh.apply_translation(centre)
        inverse = trimesh.transformations.rotation_matrix(-np.pi / 2, [1, 0, 0])
        glb = mesh.copy()
        glb.apply_transform(inverse)
        glb.export(asset / "parts" / f"{link_name}.glb")
        mesh.export(asset / "collisions" / f"{link_name}_00.obj")

    links = "\n".join(
        f"""  <link name="{n}">
    <inertial><origin xyz="0 0 0"/><mass value="1.0"/>
      <inertia ixx=".01" ixy="0" ixz="0" iyy=".01" iyz="0" izz=".01"/></inertial>
    <visual><origin xyz="0 0 0" rpy="1.5707963267948966 0 0"/>
      <geometry><mesh filename="parts/{n}.glb"/></geometry></visual>
    <collision><origin xyz="0 0 0"/>
      <geometry><mesh filename="collisions/{n}_00.obj"/></geometry></collision>
  </link>""" for n in names)
    joint = ("""  <joint name="weld" type="fixed"><parent link="base"/><child link="lid"/>
    <origin xyz="0 0 0" rpy="0 0 0"/></joint>""" if overlap else "")
    (asset / "object.urdf").write_text(
        f'<?xml version="1.0"?><robot name="{name}">{links}\n{joint}\n</robot>',
        encoding="utf-8")
    articulation = {
        "object_id": name,
        "links": [{"name": n, "mesh": f"parts/{n}.glb",
                   "mesh_to_link_rpy": [1.5707963267948966, 0, 0]} for n in names],
        "joints": ([{"name": "weld", "joint_type": "fixed", "q0": 0.0}]
                   if overlap else []),
        "coordinates": {"up_axis": "+z", "front_axis": "-y", "handedness": "right",
                        "units": "m"},
    }
    (asset / "articulation.json").write_text(json.dumps(articulation), encoding="utf-8")
    (asset / "physics.json").write_text(json.dumps(
        {"collision_exclusions": [], "joints": {}}), encoding="utf-8")
    return asset


def test_run_all_positive_and_negative(tmp_path: Path) -> None:
    positive = _rigid_asset(tmp_path / "src", name="ok")
    negative = _rigid_asset(tmp_path / "src", overlap=True, name="bad")
    (negative / "expect.yaml").write_text(
        "expect_fail:\n  - rest_overlap\n", encoding="utf-8")

    entries = [("ok", "neoworld", positive), ("bad", "neoworld", negative)]
    summary = run_all(entries, tmp_path / "runs", workers=1)
    assert summary["total"] == 2
    assert summary["passed"] == 2, summary["entries"]
    assert (tmp_path / "runs" / "summary.json").exists()
    by_name = {e["name"]: e for e in summary["entries"]}
    assert by_name["ok"]["passed"] and by_name["bad"]["passed"]


def test_collider_fallback_is_carried_into_report(tmp_path: Path) -> None:
    run = make_run(tmp_path)
    export_asset(run, workers=1)
    path = run / "export_findings.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["findings"].append({"category": "collider_fallback", "link": "base",
                                "reason": "probe"})
    path.write_text(json.dumps(payload), encoding="utf-8")
    report = validate_asset(run)
    assert any(f["category"] == "collider_fallback" for f in report["findings"])
