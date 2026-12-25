"""Phase 13 P3: plan spacing, collision solve and real photometric helpers."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from p2s.agents.plan_spacing import enforce_plan_spacing
from p2s.scene.collision_solve import (penetration_score, solve_scene,
                                       world_box)


def test_plan_spacing_merges_duplicate_stacked_instances():
    plan = {"objects": [
        {"object_id": "can_a", "category": "metal can", "region": "tr",
         "segmentation_prompt": "a red tomato soup can", "free": True},
        {"object_id": "can_b", "category": "metal  can", "region": "tr",
         "segmentation_prompt": "a red tomato soup can", "free": True},
        {"object_id": "box", "category": "cardboard box", "region": "tl",
         "segmentation_prompt": "a tall package box", "free": True},
    ]}
    clean, rep = enforce_plan_spacing(plan)
    assert rep["n_input"] == 3
    assert rep["n_merged"] == 1
    assert rep["duplicate_or_stacking_new"] == 0
    assert len(clean["objects"]) == 2
    assert clean["plan_stability"]["duplicate_or_stacking_new"] == 0
    # idempotent on the governed plan
    clean2, rep2 = enforce_plan_spacing(clean)
    assert rep2["n_merged"] == 0 and rep2["duplicate_or_stacking_new"] == 0


def test_world_box_and_penetration_score():
    lo = np.array([-0.1, -0.1, 0.0])
    hi = np.array([0.1, 0.1, 0.2])
    a = world_box(lo, hi, {"xyz": [0, 0, 0], "rpy": [0, 0, 0]})
    b = world_box(lo, hi, {"xyz": [0.15, 0, 0], "rpy": [0, 0, 0]})
    score, pairs = penetration_score({"a": a, "b": b})
    assert len(pairs) == 1
    assert pairs[0]["depth_m"] == pytest.approx(0.05, abs=1e-6)
    assert score > 0
    c = world_box(lo, hi, {"xyz": [0.3, 0, 0], "rpy": [0, 0, 0]})
    _, pairs2 = penetration_score({"a": a, "b": c})
    assert pairs2 == []


def _box_object(run: Path, oid: str, pose: dict):
    obj = run / "objects" / oid
    obj.mkdir(parents=True, exist_ok=True)
    (obj / "object.xml").write_text(
        '<mujoco model="x"><compiler angle="radian" autolimits="true"/>'
        '<worldbody><body name="b">'
        '<geom name="v" type="box" size="0.1 0.1 0.1" pos="0 0 0.1" '
        'group="2" contype="0" conaffinity="0"/></body></worldbody></mujoco>',
        encoding="utf-8")
    (obj / "fit.json").write_text(json.dumps({"pose": pose}), encoding="utf-8")
    (obj / "facts.json").write_text(json.dumps({
        "category": "box", "bbox": {
            "min": [pose["xyz"][0] - 0.1, pose["xyz"][1] - 0.1, 0.0],
            "max": [pose["xyz"][0] + 0.1, pose["xyz"][1] + 0.1, 0.2],
            "center": [pose["xyz"][0], pose["xyz"][1], 0.1],
            "size": [0.2, 0.2, 0.2]}}), encoding="utf-8")


def _scene_run(tmp_path: Path):
    run = tmp_path / "scene"
    (run / "scene").mkdir(parents=True)
    _box_object(run, "a", {"xyz": [0.0, 0.0, 0.0], "rpy": [0, 0, 0]})
    _box_object(run, "b", {"xyz": [0.15, 0.0, 0.0], "rpy": [0, 0, 0]})
    (run / "scene" / "plan.json").write_text(json.dumps({"objects": [
        {"object_id": "a", "category": "box", "free": True},
        {"object_id": "b", "category": "box", "free": True}]}), encoding="utf-8")
    return run


def test_collision_solve_separates_overlapping_boxes(tmp_path):
    run = _scene_run(tmp_path)
    report = solve_scene(run, apply=True)
    assert report["before"]["n_pairs"] == 1
    assert report["after"]["n_pairs"] == 0
    assert report["apply"] is True
    fit = json.loads((run / "objects" / "a" / "fit.json").read_text())
    assert "phase13_collision_solve" in (fit.get("placement_refine") or {})
    assert (run / "scene" / "collision_solve_report.json").exists()


def test_transfer_material_prior_blends_and_is_bounded(tmp_path):
    from p2s.appearance.real_photometric import transfer_material_prior

    run = tmp_path / "run"
    (run / "scene").mkdir(parents=True)
    (run / "scene" / "plan.json").write_text(json.dumps({"objects": [
        {"object_id": "o1", "category": "cardboard box"}]}), encoding="utf-8")
    (run / "appearance_params.json").write_text(json.dumps({
        "materials": {"o1__v": {"rgba": [0.2, 0.2, 0.2, 1.0]}}}),
        encoding="utf-8")
    lib = {"categories": {"stone": {"fit_params": {"mean_rgb": [0.5, 0.5, 0.5]}}}}
    rep = transfer_material_prior(run, lib, weight=0.1)
    assert rep["n_updated"] == 1
    params = json.loads((run / "appearance_params.json").read_text())
    rgba = params["materials"]["o1__v"]["rgba"]
    prior_lin = 0.5 / 12.92 if 0.5 <= 0.04045 else ((0.5 + 0.055) / 1.055) ** 2.4
    assert rgba[0] == pytest.approx(0.9 * 0.2 + 0.1 * prior_lin, abs=1e-6)
    # weight is clamped to <= 0.3
    rep2 = transfer_material_prior(run, lib, weight=5.0)
    assert rep2["weight"] == 0.3
    # weight 0 leaves params untouched
    rep3 = transfer_material_prior(run, lib, weight=0.0)
    assert rep3["applied"] is False
