"""T8 joint-sweep tests (door overlap, travel leaving parent)."""

from __future__ import annotations

from pathlib import Path

import trimesh

from p2s.dsl import Program
from p2s.physics_export.export import export_asset
from p2s.physics_export.joint_sweep import SweepOptions, sweep


def _export(program: Program, tmp_path: Path) -> Path:
    spec = program.build()
    run = tmp_path / program.spec.asset_id
    (run / "meshes" / "visual").mkdir(parents=True)
    spec.to_json(run / "spec.json")
    for link in spec.links:
        solid = link.solids[0]
        mesh = trimesh.creation.box(extents=solid.params["size"])
        mesh.apply_translation(solid.pose.xyz)
        mesh.export(run / "meshes" / "visual" / f"{link.name}.obj")
    export_asset(run, workers=1)
    return run


def _door(overlap_m: float) -> Program:
    # Frame front face is y=+0.03; door half-thickness is 0.01, so
    # hinge_y = 0.04 - penetration gives exactly `penetration` overlap.
    hinge_y = 0.04 - overlap_m
    p = Program("door")
    body = p.link("frame", material="wood")
    body.box(size=(0.5, 0.06, 0.5), center=(0, 0, 0.25))
    door = p.link("door", material="wood")
    door.box(size=(0.4, 0.02, 0.4), center=(0.2, 0.0, 0.0))
    p.joint("hinge", parent="frame", child="door", type="revolute",
            axis=(0, 0, 1), origin=(-0.2, hinge_y, 0.25),
            limits=(0.0, 1.5707963267948966), q0=0.0)
    return p


def _drawer(travel: float) -> Program:
    p = Program("drawer")
    body = p.link("cabinet", material="wood")
    body.box(size=(0.4, 0.10, 0.4), center=(0, -0.10, 0.2))
    drawer = p.link("drawer", material="wood")
    drawer.box(size=(0.3, 0.30, 0.2), center=(0, 0.15, 0.0))
    p.joint("slide", parent="cabinet", child="drawer", type="prismatic",
            axis=(0, 1, 0), origin=(0, -0.05, 0.2),
            limits=(0.0, travel), q0=0.0)
    return p


def test_normal_door_has_no_findings(tmp_path: Path) -> None:
    run = _export(_door(overlap_m=0.0), tmp_path)
    findings, _stats = sweep(run / "object.xml", _load_spec(run))
    assert findings == [], findings


def test_door_embedded_1cm_reports_rest_overlap(tmp_path: Path) -> None:
    run = _export(_door(overlap_m=0.01), tmp_path)
    findings, _stats = sweep(run / "object.xml", _load_spec(run))
    overlaps = [f for f in findings if f["category"] == "rest_overlap"]
    assert overlaps, findings
    depth = max(f["penetration_m"] for f in overlaps)
    assert abs(depth - 0.01) <= 0.001, depth


def test_long_travel_drawer_leaves_parent(tmp_path: Path) -> None:
    run = _export(_drawer(travel=0.5), tmp_path)
    findings, _stats = sweep(run / "object.xml", _load_spec(run))
    assert any(f["category"] == "travel_leaves_parent" for f in findings), findings


def _load_spec(run: Path):
    from p2s.dsl import AssetSpec
    return AssetSpec.from_json(run / "spec.json")
