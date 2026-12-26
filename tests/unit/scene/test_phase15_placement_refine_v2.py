"""Phase 15 P2: bounded placement refinement v2 (recheck + support contact)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest


def _facts(lo, hi, object_id="o1"):
    lo_a, hi_a = np.asarray(lo, float), np.asarray(hi, float)
    return {"object_id": object_id,
            "bbox": {"min": lo_a.tolist(), "max": hi_a.tolist(),
                     "center": ((lo_a + hi_a) / 2.0).tolist(),
                     "size": (hi_a - lo_a).tolist()}}


def _write_object(run: Path, oid: str, facts: dict):
    od = run / "objects" / oid
    od.mkdir(parents=True, exist_ok=True)
    (od / "facts.json").write_text(json.dumps(facts))
    (od / "fit.json").write_text(json.dumps(
        {"pose": {"xyz": facts["bbox"]["center"], "rpy": [0, 0, 0]}}))
    (od / "object.json").write_text(json.dumps(
        {"object_id": oid, "category_name": "box"}))
    (od / "object.xml").write_text(
        '<mujoco model="o"><compiler angle="radian"/>'
        '<worldbody><body name="body" pos="0 0 0"><freejoint/>'
        '<geom name="v" type="box" size="0.05 0.05 0.05" contype="0" '
        'conaffinity="0" group="2"/></body></worldbody></mujoco>')
    return od


def test_support_gap_signed_and_upright_axis():
    from p2s.scene.placement_refine_v2 import support_gap_m
    basis = np.eye(3)
    obj = _facts([0, 0, 0.80], [0.2, 0.2, 0.90])       # bottom z=0.80
    sup = _facts([-1, -1, 0.40], [1, 1, 0.85])         # top z=0.85
    assert support_gap_m(obj, sup, basis) == pytest.approx(-0.05)
    obj2 = _facts([0, 0, 0.90], [0.2, 0.2, 1.0])
    assert support_gap_m(obj2, sup, basis) == pytest.approx(0.05)
    # rotated upright basis: up = +x world; gap is measured along that axis
    rot = np.array([[0, 1, 0], [0, 0, 1], [1, 0, 0]], dtype=float)
    obj_x = _facts([0.80, 0, 0], [0.90, 0.2, 0.2])
    sup_x = _facts([0.40, -1, -1], [0.85, 1, 1])
    assert support_gap_m(obj_x, sup_x, rot) == pytest.approx(-0.05)


def _patch_refit(monkeypatch, result):
    import p2s.measurement.precision as prec

    monkeypatch.setattr(prec, "refit_object_precise",
                        lambda *a, **k: result)


def test_recheck_adoption_bounds(tmp_path, monkeypatch):
    from p2s.scene.placement_refine_v2 import recheck_object
    od = tmp_path / "objects" / "o1"
    od.mkdir(parents=True)
    (od / "facts.json").write_text(json.dumps(_facts([0, 0, 0], [0.2, 0.2, 0.2])))
    base = {"n_views": 4, "score": 100.0, "selected_mode": "median",
            "bbox": {"min": [0.02, 0, 0], "max": [0.22, 0.2, 0.2],
                     "center": [0.12, 0.10, 0.10], "size": [0.2, 0.2, 0.2]}}
    _patch_refit(monkeypatch, base)
    ok = recheck_object(od, max_shift_m=0.10)
    assert ok["adopted"] is True and ok["shift_m"] == pytest.approx(0.02)
    # shift exceeds bound -> rejected
    big = dict(base, bbox={"min": [0.5, 0, 0], "max": [0.7, 0.2, 0.2],
                           "center": [0.6, 0.1, 0.1], "size": [0.2, 0.2, 0.2]})
    _patch_refit(monkeypatch, big)
    assert recheck_object(od, max_shift_m=0.10)["adopted"] is False
    # insufficient consensus / score -> rejected
    _patch_refit(monkeypatch, dict(base, n_views=2))
    assert recheck_object(od)["reason"] == "insufficient_view_consensus"
    _patch_refit(monkeypatch, dict(base, score=10.0))
    assert recheck_object(od)["reason"] == "insufficient_recheck_score"
    _patch_refit(monkeypatch, dict(base, bbox=base["bbox"],
                                   n_views=0, score=0.0,
                                   ) | {"bbox": {"min": [0, 0, 0],
                                                 "max": [0.2, 0.2, 0.2],
                                                 "center": [0.1, 0.1, 0.1]}})
    out = recheck_object(od)
    assert out["adopted"] is False


def test_refine_scene_support_contact_applies_bounded_shift(tmp_path,
                                                            monkeypatch):
    from p2s.scene.placement_refine_v2 import refine_scene
    run = tmp_path / "run"
    (run / "scene").mkdir(parents=True)
    plan = {"objects": [
        {"object_id": "support", "category": "cabinet", "dependencies": []},
        {"object_id": "item", "category": "box", "dependencies": ["support"]},
    ]}
    (run / "scene" / "plan.json").write_text(json.dumps(plan))
    _write_object(run, "support", _facts([-1, -1, 0.0], [1, 1, 0.40], "support"))
    _write_object(run, "item", _facts([-0.05, -0.05, 0.45], [0.05, 0.05, 0.55],
                                       "item"))
    _patch_refit(monkeypatch, None)
    # cameras.json for upright basis (z up): identity view
    cameras = {"resolution": [16, 16], "views": [{
        "name": "v0", "K": [[10, 0, 8], [0, 10, 8], [0, 0, 1]],
        "T_world_to_cam": [[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0],
                           [0, 0, 0, 1]]}]}
    (run / "objects" / "item" / "cameras.json").write_text(json.dumps(cameras))
    report = refine_scene(run, None, enable_recheck=True, enable_support=True,
                          max_gap_m=0.10, apply=True)
    assert report["applied"] is True
    item = report["objects"]["item"]
    support_decision = [d for d in item
                        if d["mechanism"] == "support_contact"][0]
    assert support_decision["adopted"] is True
    facts = json.loads((run / "objects" / "item" / "facts.json").read_text())
    # gap 0.45-0.40=0.05 -> item bottom moves down to 0.40
    assert facts["bbox"]["min"][2] == pytest.approx(0.40, abs=1e-6)
    assert (run / "scene" / "placement_refine_v2_report.json").exists()
    # large gap beyond bound is left as residual
    _write_object(run, "item", _facts([-0.05, -0.05, 0.80], [0.05, 0.05, 0.90],
                                       "item"))
    report2 = refine_scene(run, None, enable_recheck=False,
                           enable_support=True, max_gap_m=0.10, apply=True)
    dec = [d for d in report2["objects"]["item"]
           if d["mechanism"] == "support_contact"][0]
    assert dec["adopted"] is False and dec["reason"] == "gap_exceeds_bound"


def test_support_gap_uses_all_eight_corners_under_tilted_upright():
    from p2s.scene.placement_refine_v2 import support_gap_m
    up = np.asarray([-0.087, 0.02, 0.996], dtype=float)
    up = up / np.linalg.norm(up)
    right = np.asarray([1.0, 0.0, 0.087], dtype=float)
    right = right - (right @ up) * up
    right = right / np.linalg.norm(right)
    forward = np.cross(up, right)
    basis = np.stack([right, forward, up])
    obj = _facts([0.0, 0.0, 0.0], [1.0, 0.5, 0.5])
    sup = _facts([-1.0, -1.0, -0.5], [2.0, 1.0, 0.0])
    # brute force: min over obj corners minus max over support corners
    def corners(lo, hi):
        return np.asarray([[x, y, z] for x in (lo[0], hi[0])
                           for y in (lo[1], hi[1]) for z in (lo[2], hi[2])],
                          dtype=float)
    obj_lo = np.min(corners(obj["bbox"]["min"], obj["bbox"]["max"]) @ up)
    sup_hi = np.max(corners(sup["bbox"]["min"], sup["bbox"]["max"]) @ up)
    expected = float(obj_lo - sup_hi)
    got = support_gap_m(obj, sup, basis)
    assert got == pytest.approx(expected, abs=1e-9)
    # the old 2-corner formula would have produced a different (wrong) value
    old = float(np.min(np.stack([np.asarray(obj["bbox"]["min"]),
                                 np.asarray(obj["bbox"]["max"])]) @ up)
                - np.max(np.stack([np.asarray(sup["bbox"]["min"]),
                                   np.asarray(sup["bbox"]["max"])]) @ up))
    assert abs(got - old) > 1e-3


def test_refine_scene_orders_rechecks_before_topological_support(tmp_path,
                                                                 monkeypatch):
    from p2s.scene.placement_refine_v2 import refine_scene
    run = tmp_path / "run"
    (run / "scene").mkdir(parents=True)
    # 'a_item' sorts before 'z_support': the old single pass aligned a_item
    # against z_support's pre-recheck top and left a gap after support moved.
    plan = {"objects": [
        {"object_id": "a_item", "category": "box",
         "dependencies": ["z_support"]},
        {"object_id": "z_support", "category": "cabinet", "dependencies": []},
    ]}
    (run / "scene" / "plan.json").write_text(json.dumps(plan))
    _write_object(run, "z_support",
                  _facts([-1, -1, 0.0], [1, 1, 0.40], "z_support"))
    _write_object(run, "a_item",
                  _facts([-0.05, -0.05, 0.45], [0.05, 0.05, 0.55], "a_item"))
    cameras = {"resolution": [16, 16], "views": [{
        "name": "v0", "K": [[10, 0, 8], [0, 10, 8], [0, 0, 1]],
        "T_world_to_cam": [[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0],
                           [0, 0, 0, 1]]}]}
    (run / "cameras.json").write_text(json.dumps(cameras))

    def fake_recheck(object_dir, *, cameras_path=None, **kwargs):
        if object_dir.name == "z_support":
            return {"adopted": True, "reason": "adopted_bounded_consensus",
                    "delta": [0.0, 0.0, 0.08],
                    "shift_m": 0.08, "n_views": 4, "score": 100.0,
                    "selected_mode": "median",
                    "new_bbox": {"min": [-1, -1, 0.08],
                                 "max": [1, 1, 0.48],
                                 "center": [0, 0, 0.28],
                                 "size": [2, 2, 0.40]}}
        return {"adopted": False, "reason": "zero_shift", "shift_m": 0.0,
                "n_views": 4, "score": 100.0, "delta": [0.0, 0.0, 0.0]}

    import p2s.scene.placement_refine_v2 as v2
    monkeypatch.setattr(v2, "recheck_object", fake_recheck)
    report = refine_scene(run, None, enable_recheck=True, enable_support=True,
                          max_gap_m=0.10, apply=True)
    assert report["objects"]["z_support"][0]["adopted"] is True
    item_dec = [d for d in report["objects"]["a_item"]
                if d["mechanism"] == "support_contact"][0]
    assert item_dec["adopted"] is True
    sup = json.loads((run / "objects" / "z_support" / "facts.json").read_text())
    item = json.loads((run / "objects" / "a_item" / "facts.json").read_text())
    assert item["bbox"]["min"][2] == pytest.approx(sup["bbox"]["max"][2],
                                                    abs=1e-6)


def test_three_view_consensus_can_pass_min_score(tmp_path, monkeypatch):
    from p2s.scene.placement_refine_v2 import recheck_object
    od = tmp_path / "objects" / "o1"
    od.mkdir(parents=True)
    (od / "facts.json").write_text(json.dumps(_facts([0, 0, 0], [0.2, 0.2, 0.2])))
    _patch_refit(monkeypatch, {
        "n_views": 3, "score": 30.0, "selected_mode": "median",
        "bbox": {"min": [0.01, 0, 0], "max": [0.21, 0.2, 0.2],
                 "center": [0.11, 0.10, 0.10], "size": [0.2, 0.2, 0.2]}})
    out = recheck_object(od)
    assert out["adopted"] is True
    assert out["n_views"] == 3 and out["score"] == 30.0
