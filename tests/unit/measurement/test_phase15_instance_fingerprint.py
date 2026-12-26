"""Phase 15 P1: instance fingerprint (observation-only assignment features)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest


def _view(view: str, color: float, center: list[float], n: int = 200):
    return {
        "view": view,
        "n_pixels": n,
        "hist": ([1.0 if i == int(color * 63) else 0.0 for i in range(64)]),
        "mean_rgb": [color * 255.0] * 3,
        "texture": {"hf_ratio": 0.1, "grad_mean": 1.0},
        "observation_center": center,
    }


def test_color_histogram_and_texture_statistics():
    from p2s.measurement.instance_fingerprint import (
        color_histogram, histogram_intersection, texture_statistics)
    pixels = np.asarray([[10, 20, 30], [10, 20, 30], [250, 250, 250]])
    hist = color_histogram(pixels)
    assert hist is not None and len(hist) == 64
    assert sum(hist) == pytest.approx(1.0)
    assert histogram_intersection(hist, hist) == pytest.approx(1.0)
    other = color_histogram(np.asarray([[250, 250, 250]]))
    assert histogram_intersection(hist, other) < 1.0
    tex = texture_statistics(pixels.astype(float), (4, 4))
    assert tex["lum_mean"] > 0 and tex["hf_ratio"] >= 0.0


def test_view_fingerprint_requires_min_pixels_and_mask():
    from p2s.measurement.instance_fingerprint import (
        MIN_PIXELS_PER_VIEW, view_fingerprint)
    img = np.zeros((8, 8, 3), dtype=np.uint8)
    mask = np.zeros((8, 8), dtype=bool)
    mask[0, :5] = True
    assert view_fingerprint(img, mask) is None
    assert MIN_PIXELS_PER_VIEW == 50
    mask[0, :] = True
    # 8 masked pixels < 50 -> must be rejected (no vacuous or-clauses)
    assert view_fingerprint(img, mask) is None
    mask[:, :] = True
    fp = view_fingerprint(img, mask)
    assert fp is not None and fp["n_pixels"] == 64


def test_cluster_views_and_plan_disambiguation():
    from p2s.measurement.instance_fingerprint import (
        cluster_view_fingerprints, plan_object_disambiguation)
    # one instance: same appearance, same spatial centre
    same = [_view("v0", 0.1, [0.0, 0.0, 0.5]),
            _view("v1", 0.1, [0.02, 0.0, 0.5]),
            _view("v2", 0.1, [0.0, -0.03, 0.5])]
    clusters = cluster_view_fingerprints(same)
    assert len(clusters) == 1 and clusters[0]["n_views"] == 3
    dec = plan_object_disambiguation("obj", same)
    assert dec["disambiguated"] is False and dec["materialize"] == []
    # two distinguishable appearance groups at different locations
    mixed_two = same + [
        _view("v3", 0.8, [1.2, 0.0, 0.5]),
        _view("v4", 0.8, [1.22, 0.0, 0.5]),
    ]
    # a 2-view secondary cluster lacks multi-view consensus (>=3) -> no split
    assert plan_object_disambiguation("obj", mixed_two)["disambiguated"] is False
    mixed = mixed_two + [_view("v5", 0.8, [1.18, 0.0, 0.5])]
    dec2 = plan_object_disambiguation("obj", mixed)
    assert dec2["disambiguated"] is True
    assert len(dec2["materialize"]) == 1
    rec = dec2["materialize"][0]
    assert rec["kind"] == "secondary_appearance_instance"
    assert rec["n_views"] == 3
    assert rec["separation_from_primary_m"] > 0.4
    # appearance-distinct but spatially close views are one physical instance
    close = same + [_view("v3", 0.8, [0.1, 0.0, 0.5]),
                    _view("v4", 0.8, [0.1, 0.02, 0.5])]
    dec3 = plan_object_disambiguation("obj", close)
    assert dec3["disambiguated"] is False


def test_disambiguate_scene_skips_free_objects_and_is_gt_free(tmp_path):
    from p2s.measurement.instance_fingerprint import disambiguate_scene
    run = tmp_path / "run"
    (run / "scene").mkdir(parents=True)
    (run / "objects" / "probe").mkdir(parents=True)
    (run / "scene" / "plan.json").write_text(json.dumps({
        "objects": [{"object_id": "probe", "category": "box",
                     "free": True, "dependencies": []}]}))
    (run / "objects" / "probe" / "facts.json").write_text(json.dumps({
        "object_id": "probe",
        "bbox": {"min": [0, 0, 0], "max": [0.1, 0.1, 0.1],
                 "center": [0.05, 0.05, 0.05], "size": [0.1, 0.1, 0.1]}}))
    report = disambiguate_scene(run, tmp_path / "p2", apply=True, enable=True)
    assert report["model_calls"] == 0
    assert report["n_extra_instances"] == 0
    assert report["objects"]["probe"] == {"skipped": "free_object"}
    out = run / "scene" / "instance_fingerprint_report.json"
    assert out.exists()
    payload = json.loads(out.read_text())
    assert payload["boundary"].startswith("observation statistics only")


def test_disambiguate_scene_materializes_child_and_is_idempotent(tmp_path,
                                                                 monkeypatch):
    import p2s.measurement.instance_fingerprint as fp_mod
    from p2s.measurement.instance_fingerprint import disambiguate_scene
    run = tmp_path / "run"
    (run / "scene").mkdir(parents=True)
    (run / "objects" / "cab").mkdir(parents=True)
    (run / "scene" / "plan.json").write_text(json.dumps({
        "objects": [{"object_id": "cab", "category": "kitchen cabinets",
                     "dependencies": ["support"], "free": False}]}))
    (run / "objects" / "cab" / "facts.json").write_text(json.dumps({
        "object_id": "cab",
        "bbox": {"min": [0, 0, 0], "max": [0.2, 0.2, 0.2],
                 "center": [0.1, 0.1, 0.1], "size": [0.2, 0.2, 0.2]}}))
    (run / "objects" / "cab" / "fit.json").write_text(json.dumps({
        "pose": {"xyz": [0.0, 0.0, 0.0], "rpy": [0.0, 0.0, 0.0]}}))
    (run / "objects" / "cab" / "object.json").write_text(json.dumps(
        {"object_id": "cab", "category_name": "kitchen cabinets"}))
    (run / "objects" / "cab" / "object.xml").write_text(
        '<mujoco model="cab"><compiler angle="radian" autolimits="true"/>'
        '<worldbody><body name="body" pos="0 0 0"><freejoint name="f"/>'
        '<geom name="v" type="box" size="0.1 0.1 0.1" contype="0" '
        'conaffinity="0" group="2"/></body></worldbody></mujoco>')

    def fake_fps(run_dir, object_id, p2_dir):
        return [_view("v0", 0.1, [0.1, 0.1, 0.1]),
                 _view("v1", 0.1, [0.11, 0.1, 0.1]),
                 _view("v2", 0.1, [0.1, 0.11, 0.1]),
                 _view("v3", 0.8, [0.8, 0.1, 0.1]),
                 _view("v4", 0.8, [0.81, 0.1, 0.1]),
                 _view("v5", 0.8, [0.8, 0.11, 0.1])]
    monkeypatch.setattr(fp_mod, "extract_object_view_fingerprints", fake_fps)
    report = disambiguate_scene(run, tmp_path / "p2", apply=True, enable=True)
    assert report["n_extra_instances"] == 1
    assert report["objects"]["cab"]["materialized"][0]["child_object_id"] == "cab_inst1"
    plan = json.loads((run / "scene" / "plan.json").read_text())
    child = [o for o in plan["objects"] if o["object_id"] == "cab_inst1"][0]
    assert child["instance_of"] == "cab"
    assert child["dependencies"] == []  # child does not inherit parent support
    child_facts = json.loads((run / "objects" / "cab_inst1" / "facts.json").read_text())
    assert child_facts["bbox"]["center"][0] == pytest.approx(0.8, abs=1e-6)
    assert (run / "scene" / "scene.xml").exists()
    # re-run: child already exists -> skipped, counted as 0 new instances
    report2 = disambiguate_scene(run, tmp_path / "p2", apply=True, enable=True)
    assert report2["n_extra_instances"] == 0
    assert report2["objects"]["cab"]["materialized"] == []
    assert report2["objects"]["cab"]["skipped_attempts"]
