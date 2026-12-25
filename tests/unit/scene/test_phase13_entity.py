"""Phase 13 P1: entity-level semantic assignment and merge/split reasoning."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from p2s.measurement.semantic_assign import (
    build_entity_groups, containment_fraction, group_coverage_accounting,
    horizontal_containment, resolve_prior_category_key, resolved_prior,
    upright_basis_from_cameras)
from p2s.scene.entity_merge import (
    containment_refinement, decide_merge, decide_split, parse_n_components)


def _tilted_cameras():
    # runtime world is rotated: camera up (-row1) should be the world up.
    R = np.array([[0.0, 0.42, -0.91],
                  [1.0, 0.0, 0.0],
                  [0.0, -0.91, -0.42]])
    T = np.eye(4)
    T[:3, :3] = R
    return {"views": [{"name": f"orbit{i:02d}", "T_world_to_cam": T.tolist()}
                      for i in range(4)]}


def test_upright_basis_from_tilted_cameras_points_up():
    basis = upright_basis_from_cameras(_tilted_cameras())
    np.testing.assert_allclose(basis @ basis.T, np.eye(3), atol=1e-6)
    # camera up (-row1) of the tilted rig is the runtime up direction
    expected_up = np.array([-1.0, 0.0, 0.0])
    assert float(basis[2] @ expected_up) > 0.99
    # runtime is genuinely not +z-up (basis differs from identity)
    assert abs(float(basis[2] @ np.array([0.0, 0.0, 1.0]))) < 0.1


def test_prior_category_key_repairs_wall_cabinets():
    priors = {"defaults": {"extent_m": [0.02, 2.5]},
              "categories": {"cabinet": {"extent_m": [0.1, 1.2]},
                             "counter": {"extent_m": [0.2, 8.0]},
                             "kitchen island": {"extent_m": [0.6, 4.0]}}}
    key, src = resolve_prior_category_key("wall cabinets", priors)
    assert key == "cabinet" and src == "keyword_containment"
    key, _ = resolve_prior_category_key("upper_wall_cabinets", priors)
    assert key == "cabinet"
    key, _ = resolve_prior_category_key("kitchen counter", priors)
    assert key == "counter"
    key, _ = resolve_prior_category_key("kitchen island", priors)
    assert key == "kitchen island"
    key, src = resolve_prior_category_key("wall", priors)
    assert key == "counter" and src == "flat_surface"
    assert resolved_prior("wall cabinets", priors)["matched"] is True


def test_build_entity_groups_containment_and_dependency():
    boxes = {
        "island": {"min": [0, 0, 0], "max": [2, 1, 1]},
        "sink": {"min": [0.6, 0.2, 0.9], "max": [1.2, 0.6, 1.0]},
        "fridge": {"min": [5, 5, 0], "max": [6, 6, 2]},
    }
    plan_map = {"island": {}, "sink": {"dependencies": ["island"]}, "fridge": {}}
    groups = build_entity_groups(boxes, plan_map)
    m2g = groups["member_to_group"]
    assert m2g["sink"] == m2g["island"]
    assert m2g["fridge"] != m2g["island"]
    assert groups["n_groups"] == 2
    assert containment_fraction(boxes["island"], boxes["sink"]) > 0.99
    # without dependency the small top-mounted sink still attaches by footprint
    groups2 = build_entity_groups(boxes, {"island": {}, "sink": {}, "fridge": {}})
    assert groups2["member_to_group"]["sink"] == groups2["member_to_group"]["island"]


def test_decide_split_gates():
    basis = np.eye(3)
    box = {"min": [0, 0, 0], "max": [2.4, 0.6, 0.9]}
    facts_ok = {"category": "kitchen cabinets", "notes": ["3D components=2"],
                "confidence": {"untrusted": False}}
    dec = decide_split("rear_base_cabinets", box, facts_ok,
                       "kitchen cabinets", basis)
    assert dec["accepted"] is True
    assert dec["applied"] is False and dec["withheld_reason"]
    assert dec["n_parts"] == 2 and len(dec["parts"]) == 2
    assert parse_n_components(facts_ok) == 2
    # untrusted / no component evidence / short box -> reject
    bad = dict(facts_ok, confidence={"untrusted": True})
    assert decide_split("x", box, bad, "kitchen cabinets", basis)["accepted"] is False
    short = {"min": [0, 0, 0], "max": [0.5, 0.5, 0.5]}
    assert decide_split("x", short, facts_ok, "kitchen cabinets", basis)["accepted"] is False
    one_comp = dict(facts_ok, notes=["3D components=1"])
    assert decide_split("x", box, one_comp, "kitchen cabinets", basis)["accepted"] is False
    assert decide_split("x", box, facts_ok, "refrigerator", basis)["accepted"] is False


def test_decide_merge_and_containment_refinement():
    boxes = {
        "island": {"min": [0, 0, 0], "max": [2, 1, 1]},
        "sink": {"min": [3.0, 0.2, 0.9], "max": [3.6, 0.6, 1.05]},
    }
    # sink is outside the island footprint; force grouping via dependency
    plan = {"island": {}, "sink": {"dependencies": ["island"]}}
    groups = build_entity_groups(boxes, plan)
    merges = decide_merge(groups)
    assert merges["n_merge_groups"] == 1 and merges["decisions"][0]["applied"]
    ref = containment_refinement(boxes, groups, np.eye(3))
    assert "sink" in ref["shifts"]
    delta = np.asarray(ref["shifts"]["sink"])
    moved = {k: (np.asarray(v["min"]) + delta if k == "sink" else np.asarray(v["min"]))
             for k, v in boxes.items()}
    moved_hi = {k: (np.asarray(v["max"]) + delta if k == "sink" else np.asarray(v["max"]))
                for k, v in boxes.items()}
    shifted = {k: {"min": moved[k].tolist(), "max": moved_hi[k].tolist()}
               for k in boxes}
    assert horizontal_containment(shifted["island"], shifted["sink"],
                                  np.eye(3), margin_m=0.0)


def test_group_coverage_accounting_fixed_denominator():
    boxes = {"a": {"min": [0, 0, 0], "max": [1, 1, 1]},
             "b": {"min": [0.2, 0.2, 1.0], "max": [0.4, 0.4, 1.1]}}
    groups = build_entity_groups(boxes, {"a": {}, "b": {"dependencies": ["a"]}})
    assignments = {"gt_a": ["a", "b"], "gt_b": []}
    out = group_coverage_accounting(
        assignments, mesh_area_by_object={"a": 3.0, "b": 1.0},
        part_area_by_object={"a": 1.0},
        groups=groups, gt_demands={"gt_a": 5.0, "gt_b": 4.0},
        structure_delivered=3.0, structure_demand=2.0)
    el = out["element_level"]
    assert el["object_numerator"] == pytest.approx(5.0)  # capped by gt demand
    assert el["structure_numerator"] == pytest.approx(2.0)
    assert el["denominator"] == pytest.approx(11.0)
    assert el["coverage_with_parts_percent"] == pytest.approx(700.0 / 11.0)
    assert el["coverage_without_parts_percent"] == pytest.approx(600.0 / 11.0)
    assert out["entity_group_level"]["n_groups"] == 1
    g = out["entity_group_level"]["groups"][0]
    assert g["delivered_closed_area_m2"] == pytest.approx(5.0)
    assert g["matched_gt_elements"] == ["gt_a"]


def test_apply_entity_layer_writes_report(tmp_path):
    from p2s.scene.entity_merge import apply_entity_layer

    scene = "s1"
    run = tmp_path / "src" / scene
    (run / "scene").mkdir(parents=True)
    (run / "objects" / "island").mkdir(parents=True)
    (run / "objects" / "sink").mkdir(parents=True)
    (run / "scene" / "scene.xml").write_text(
        '<mujoco model="t"><compiler angle="radian"/><asset></asset><worldbody>'
        '<body name="island__body" pos="0 0 0"><geom name="island__v" type="box" '
        'size="1 0.5 0.5" pos="0 0 0.5" group="2" contype="0" conaffinity="0"/></body>'
        '<body name="sink__body" pos="0.2 0 1.05"><geom name="sink__v" type="box" '
        'size="0.2 0.2 0.05" pos="0 0 0" group="2" contype="0" conaffinity="0"/></body>'
        '</worldbody></mujoco>', encoding="utf-8")
    (run / "scene" / "plan.json").write_text(json.dumps({"objects": [
        {"object_id": "island", "category": "kitchen island"},
        {"object_id": "sink", "category": "sink", "dependencies": ["island"]},
    ]}), encoding="utf-8")
    (run / "objects" / "island" / "facts.json").write_text(json.dumps({
        "category": "kitchen island", "bbox": {"min": [-1, -0.5, 0], "max": [1, 0.5, 1]},
        "notes": ["3D components=1"], "confidence": {"untrusted": False}}),
        encoding="utf-8")
    (run / "objects" / "sink" / "facts.json").write_text(json.dumps({
        "category": "sink", "bbox": {"min": [0, -0.2, 1.0], "max": [0.4, 0.2, 1.1]},
        "notes": ["3D components=1"], "confidence": {"untrusted": False}}),
        encoding="utf-8")
    (run / "cameras.json").write_text(json.dumps({"views": []}), encoding="utf-8")
    out = tmp_path / "out"
    summary = apply_entity_layer(tmp_path / "src", out, [scene])
    report = json.loads((out / scene / "scene" / "entity_report.json").read_text())
    assert report["n_objects"] == 2
    assert report["merge"]["n_merge_groups"] == 1
    assert summary["n_merge_groups_total"] == 1
    assert set(report["member_to_group"]) == {"island", "sink"}
