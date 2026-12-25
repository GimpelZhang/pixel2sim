"""Phase 14 P1: geometric split materialisation and entity adjacency model."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest


def _box_mesh(lo, hi):
    (x0, y0, z0), (x1, y1, z1) = lo, hi
    verts = np.asarray([[x, y, z] for x in (x0, x1) for y in (y0, y1)
                        for z in (z0, z1)], dtype=float)
    faces = np.asarray([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5],
                        [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6],
                        [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]], dtype=int)
    return verts, faces


def test_slice_mesh_in_two_watertight_slabs(tmp_path):
    from p2s.physics_export.mesh_integrity import inspect_file
    from p2s.scene.entity_split import slice_mesh_slabs

    verts, faces = _box_mesh((0.0, 0.0, 0.0), (2.0, 0.6, 0.9))
    slabs = slice_mesh_slabs(verts, faces, axis=0, edges=[0.0, 1.0, 2.0])
    assert len(slabs) == 2
    total_vol = 0.0
    for i, (v, f) in enumerate(slabs):
        path = tmp_path / f"s{i}.obj"
        path.write_text(
            "\n".join([f"v {a:.6f} {b:.6f} {c:.6f}" for a, b, c in v]
                      + [f"f {a + 1} {b + 1} {c + 1}" for a, b, c in f]) + "\n",
            encoding="utf-8")
        report = inspect_file(path)
        assert report.closed is True, report
        total_vol += report.volume
    assert total_vol == pytest.approx(2.0 * 0.6 * 0.9, rel=1e-6)
    assert slabs[0][0][:, 0].max() == pytest.approx(1.0)
    assert slabs[1][0][:, 0].min() == pytest.approx(1.0)


def _tiny_run(tmp_path: Path) -> Path:
    run = tmp_path / "run"
    (run / "scene").mkdir(parents=True)
    obj = run / "objects" / "cab_a"
    (obj / "meshes" / "visual").mkdir(parents=True)
    verts, faces = _box_mesh((-1.0, -0.3, -0.45), (1.0, 0.3, 0.45))
    (obj / "meshes" / "visual" / "box.obj").write_text(
        "\n".join([f"v {a} {b} {c}" for a, b, c in verts]
                  + [f"f {a + 1} {b + 1} {c + 1}" for a, b, c in faces]) + "\n",
        encoding="utf-8")
    (obj / "object.xml").write_text(
        '<mujoco model="cab_a">\n'
        '  <compiler angle="radian" meshdir="meshes" autolimits="true"/>\n'
        '  <asset><mesh name="v_box" file="visual/box.obj"/></asset>\n'
        '  <worldbody><body name="body" pos="0 0 0">\n'
        '    <freejoint name="body_free"/>\n'
        '    <inertial pos="0 0 0" mass="10" fullinertia="1 1 1 0 0 0"/>\n'
        '    <geom name="v_box" type="mesh" mesh="v_box" contype="0" '
        'conaffinity="0" group="2" mass="0"/>\n'
        '    <geom name="c_box" type="box" pos="0 0 0" size="1.0 0.3 0.45" '
        'group="3" contype="1" conaffinity="1" friction="0.5 0.005 0.0001"/>\n'
        '  </body></worldbody>\n</mujoco>\n', encoding="utf-8")
    (obj / "object.json").write_text(json.dumps({
        "object_id": "cab_a", "category_name": "kitchen cabinets"}),
        encoding="utf-8")
    (obj / "fit.json").write_text(json.dumps({
        "pose": {"xyz": [2.0, 0.0, 0.45], "rpy": [0.0, 0.0, 0.0]},
        "placement_refine": {}}), encoding="utf-8")
    (obj / "facts.json").write_text(json.dumps({
        "object_id": "cab_a", "category": "kitchen cabinets",
        "bbox": {"min": [1.0, -0.3, 0.0], "max": [3.0, 0.3, 0.9],
                 "center": [2.0, 0.0, 0.45], "size": [2.0, 0.6, 0.9]},
        "confidence": {"untrusted": False},
        "notes": ["3D components=2"], "remeasure": {"clipped": False}}),
        encoding="utf-8")
    (obj / "program.py").write_text("# stub program\n", encoding="utf-8")
    (run / "scene" / "plan.json").write_text(json.dumps({
        "scene_id": "tiny", "objects": [{
            "object_id": "cab_a", "category": "kitchen cabinets",
            "dependencies": [], "free": False}]}), encoding="utf-8")
    decision = {
        "object_id": "cab_a", "accepted": True, "applied": False,
        "evidence": {"long_horizontal_axis": 0,
                     "long_horizontal_extent_m": 2.0, "untrusted": False,
                     "category": "kitchen cabinets"},
        "parts": [
            {"min": [1.0, -0.3, 0.0], "max": [2.0, 0.3, 0.9],
             "center": [1.5, 0.0, 0.45], "size": [1.0, 0.6, 0.9]},
            {"min": [2.0, -0.3, 0.0], "max": [3.0, 0.3, 0.9],
             "center": [2.5, 0.0, 0.45], "size": [1.0, 0.6, 0.9]},
        ],
        "n_parts": 2,
    }
    (run / "scene" / "entity_report.json").write_text(json.dumps({
        "scene_id": "tiny", "split_decisions": [decision],
        "groups": [], "member_to_group": {}}), encoding="utf-8")
    return run


def test_materialize_split_scene_integration(tmp_path):
    from tools.phase8.gap_closure_eval import predicted_object_boxes
    from p2s.scene.entity_split import materialize_splits

    run = _tiny_run(tmp_path)
    log = materialize_splits(run)
    assert log["n_proposals"] == 1
    assert log["n_materialized_objects"] == 1
    assert log["n_children"] == 2
    assert all(r["closed_part_mesh"] for r in log["records"])
    assert not (run / "objects" / "cab_a").exists()
    assert (run / "objects" / "cab_a_p0").is_dir()
    assert (run / "objects" / "cab_a_p1").is_dir()
    plan = json.loads((run / "scene" / "plan.json").read_text(encoding="utf-8"))
    ids = [e["object_id"] for e in plan["objects"]]
    assert ids == ["cab_a_p0", "cab_a_p1"]
    boxes = predicted_object_boxes(run / "scene" / "scene.xml")
    assert set(boxes) == {"cab_a_p0", "cab_a_p1"}
    # child boxes partition the parent box along axis 0
    c0 = np.asarray(boxes["cab_a_p0"]["center"])
    c1 = np.asarray(boxes["cab_a_p1"]["center"])
    assert c0[0] == pytest.approx(1.5, abs=1e-4)
    assert c1[0] == pytest.approx(2.5, abs=1e-4)
    report = json.loads((run / "scene" / "entity_report.json").read_text(
        encoding="utf-8"))
    dec = report["split_decisions"][0]
    assert dec["applied"] is True and dec["materialized"] is True
    assert dec["materialized_children"] == ["cab_a_p0", "cab_a_p1"]
    # idempotent second call makes no new children
    log2 = materialize_splits(run)
    assert log2["n_materialized_objects"] == 0


def test_adjacency_model_rules_and_upright_shift():
    from p2s.scene.entity_adjacency import category_family, plan_adjacency_adjustments

    assert category_family("kitchen cabinets") == "floor_fixture"
    assert category_family("upper_wall_cabinets") == "wall_cabinet"
    assert category_family("wall cabinets") == "wall_cabinet"
    assert category_family("sink") == "countertop_item"
    assert category_family("coffee machine") == "countertop_item"
    # tilted upright basis: up = [0, -0.9, -0.4] ~ normalized
    up = np.asarray([0.0, -0.9, -0.4])
    up = up / np.linalg.norm(up)
    right = np.asarray([1.0, 0.0, 0.0])
    fwd = np.cross(up, right)
    basis = np.stack([right, fwd, up])
    boxes = {
        "base1": {"min": [0.0, 0.0, 0.0], "max": [1.0, 0.6, 0.9]},
        "wall1": {"min": [4.0, 0.0, 0.0], "max": [5.0, 0.35, 0.1]},
    }
    plan_map = {
        "base1": {"category": "kitchen cabinets", "free": False},
        "wall1": {"category": "wall cabinets", "free": False},
    }
    facts = {
        "base1": {"category": "kitchen cabinets",
                  "remeasure": {"clipped": False}},
        "wall1": {"category": "wall cabinets", "remeasure": {"clipped": True}},
    }
    res = plan_adjacency_adjustments(boxes, plan_map, facts, basis)
    rules = {d["rule"] for d in res["decisions"]}
    assert "wall_cabinet_standard_height" in rules
    # upright-frame vertical shift is positive (lifted to standard height)
    du = [d for d in res["decisions"] if d["rule"] == "wall_cabinet_standard_height"][0]
    assert du["delta_upright"][2] > 0.5
    runtime_delta = np.asarray(res["shifts"]["wall1"])
    assert float(np.linalg.norm(runtime_delta)) > 0.5


def test_guardrail_no_tradeoff_and_guard():
    from tools.phase14.entity_eval import guardrail_passes

    base = {"full_obj_at_25": 0.40, "same_set_obj_at_25": 0.50,
            "full_pair_at_10cm": 0.10, "same_set_pair_at_10cm": 0.12,
            "full_ocd_cm": 60.0, "same_set_ocd_cm": 62.0}
    better = dict(base, full_obj_at_25=0.45)
    assert guardrail_passes(better, base) is True
    worse_pair = dict(base, full_obj_at_25=0.45, full_pair_at_10cm=0.09)
    assert guardrail_passes(worse_pair, base) is False
    worse_ocd = dict(base, same_set_ocd_cm=65.0)
    assert guardrail_passes(worse_ocd, base) is False
