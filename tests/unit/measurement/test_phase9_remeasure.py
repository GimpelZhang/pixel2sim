"""Phase 9 P1: measurement recheck + upgraded multi-view association."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from p2s.measurement.association import (associate_measure,
                                         mask_color_feature,
                                         points_in_box_fraction)
from p2s.measurement.recheck import (is_fallback_facts, needs_remeasure,
                                     point_cloud_scale, queue_remeasure,
                                     remeasure_from_evidence,
                                     remeasure_object_dir)

ROOT = Path(__file__).resolve().parents[3]
import sys
sys.path.insert(0, str(ROOT / "tools" / "phase9"))
import measure_loop_injection as injection  # noqa: E402


def test_queue_and_needs_remeasure_lifecycle():
    low = {"source": {"method": "depth_region_cluster"},
           "confidence": {"kind": "low"}}
    assert is_fallback_facts(low) and needs_remeasure(low)
    queued = queue_remeasure(low)
    assert queued["confidence"]["remeasure_queued"] is True
    assert needs_remeasure(queued)
    rechecked = {"source": {"method": "remeasure_masked_union"},
                 "confidence": {"kind": "high", "rechecked": True}}
    assert not needs_remeasure(rechecked)
    healthy = {"source": {"method": "multi_view_instance_association"},
               "confidence": {"kind": "high"}}
    assert not needs_remeasure(healthy)


def test_point_cloud_scale_is_robust_to_outliers():
    rng = np.random.default_rng(0)
    cloud = rng.uniform(0.0, [0.6, 0.4, 0.8], size=(500, 3))
    cloud = np.vstack([cloud, [[8.0, 8.0, 8.0]]])
    result = point_cloud_scale(cloud)
    assert 0.5 < result["size"][0] < 0.7
    assert result["n_points"] == 501


def test_remeasure_from_evidence_recovers_box_with_priors():
    views, masks, depths = injection._scene()
    facts = remeasure_from_evidence(
        "cabinet_obj", {"views": views}, masks, depths, category="cabinet",
        previous_center=[0.3, 0.225, 0.86], previous_bbox=injection._fallback_facts()["bbox"],
        scale_align=True)
    assert facts["source"]["method"] == "remeasure_masked_union"
    assert facts["confidence"]["kind"] == "high"
    assert facts["confidence"]["rechecked"] is True
    assert facts["confidence"]["prior_matched"] is True
    assert facts["confidence"]["degraded_path"] is None
    center = np.asarray(facts["bbox"]["center"])
    gt_center = (injection.GT_LO + injection.GT_HI) / 2.0
    assert float(np.linalg.norm(center - gt_center)) < 0.15


def test_remeasure_uncovered_category_records_degradation():
    views, masks, depths = injection._scene()
    facts = remeasure_from_evidence(
        "unknown_obj", {"views": views}, masks, depths,
        category="totally_unknown_gadget", previous_bbox=injection._fallback_facts()["bbox"])
    assert facts["confidence"]["prior_matched"] is False
    assert facts["confidence"]["degraded_path"] == "point_cloud_scale_estimate"
    assert facts["confidence"]["scale_source"] == "point_cloud_scale_estimate"
    assert facts["remeasure"]["degraded_path"] == "point_cloud_scale_estimate"


def test_remeasure_needs_depth_and_single_view_is_flagged():
    # No masks at all: depth-region masks still allow recheck from a few views.
    views, masks, depths = injection._scene()
    v = views[0]
    facts = remeasure_from_evidence(
        "single", {"views": [v]}, {}, {v["name"]: depths[v["name"]]},
        category="cabinet")
    assert facts["confidence"]["n_views"] == 1
    assert facts["confidence"]["kind"] == "medium"
    assert facts["confidence"]["degraded_path"] == "single_view_recheck"


def test_remeasure_object_dir_writes_report_and_respects_healthy(tmp_path):
    obj = tmp_path / "cabinet"
    (obj / "evidence" / "mask").mkdir(parents=True)
    (obj / "evidence" / "depth").mkdir(parents=True)
    views, masks, depths = injection._scene()
    (obj / "cameras.json").write_text(json.dumps({"views": views}), encoding="utf-8")
    for v in views:
        name = v["name"]
        np.save(obj / "evidence" / "mask" / f"{name}.npy", masks[name])
        np.save(obj / "evidence" / "depth" / f"{name}.npy", depths[name])
    (obj / "object.json").write_text(json.dumps({"category_name": "cabinet"}), encoding="utf-8")
    facts = injection._fallback_facts("cabinet")
    (obj / "facts.json").write_text(json.dumps(facts), encoding="utf-8")
    report = remeasure_object_dir(obj, scale_align=True)
    assert report["rechecked"] is True
    assert report["after_method"] == "remeasure_masked_union"
    assert (obj / "remeasure_report.json").exists()
    new_facts = json.loads((obj / "facts.json").read_text(encoding="utf-8"))
    assert new_facts["confidence"]["rechecked"] is True

    healthy = tmp_path / "healthy"
    healthy.mkdir()
    healthy_facts = {
        "object_id": "healthy",
        "source": {"kind": "observed", "method": "multi_view_instance_association"},
        "confidence": {"kind": "high", "untrusted": False},
        "bbox": {"min": [0, 0, 0], "max": [1, 1, 1],
                 "size": [1, 1, 1], "center": [0.5, 0.5, 0.5]},
    }
    (healthy / "facts.json").write_text(json.dumps(healthy_facts), encoding="utf-8")
    before = (healthy / "facts.json").read_text(encoding="utf-8")
    result = remeasure_object_dir(healthy)
    assert result.get("skipped") is True
    assert (healthy / "facts.json").read_text(encoding="utf-8") == before


def test_remeasure_marks_exhausted_without_depth(tmp_path):
    obj = tmp_path / "nodepth"
    obj.mkdir()
    facts = injection._fallback_facts("nodepth")
    (obj / "facts.json").write_text(json.dumps(facts), encoding="utf-8")
    report = remeasure_object_dir(obj)
    assert report["rechecked"] is False
    stored = json.loads((obj / "facts.json").read_text(encoding="utf-8"))
    assert stored["confidence"]["recheck_exhausted"] is True
    assert stored["confidence"]["remeasure_queued"] is True


def test_association_multi_reference_recovers_despite_bad_top_view():
    views, masks, depths = injection._scene()
    masks, depths = injection._case_assoc_wrong_view(views, masks, depths)
    scores = {f"v{i}": (0.99 if i == 0 else 0.5) for i in range(len(views))}
    result = associate_measure(masks, depths, {"views": views}, scores=scores)
    assert result["trusted"] is True
    assert result["mode"] == "multi_view"
    assert result["reference_view"] != "v0"
    assert len(result["trusted_views"]) >= 3


def test_points_in_box_fraction_and_partial_mask_trust():
    views, masks, depths = injection._scene()
    # Strip v2's mask to a small strip: low 2D bbox IoU but points stay in box.
    name = views[2]["name"]
    m = np.zeros_like(masks[name])
    ys, xs = np.nonzero(masks[name])
    if len(xs):
        x0, x1 = int(np.percentile(xs, 45)), int(np.percentile(xs, 55))
        y0, y1 = int(np.percentile(ys, 10)), int(np.percentile(ys, 90))
        m[max(0, y0):y1 + 1, max(0, x0):x1 + 1] = masks[name][max(0, y0):y1 + 1, max(0, x0):x1 + 1]
        masks[name] = m
    result = associate_measure(masks, depths, {"views": views})
    assert result["trusted"] is True
    assert name in result["trusted_views"]
    stats = result["per_view"][name]
    assert stats["in_box_fraction"] > 0.5

    pts = np.asarray([[0.1, 0.1, 0.5], [2.0, 2.0, 2.0]])
    assert points_in_box_fraction(pts, [0, 0, 0], [1, 1, 1], margin_m=0.0) == 0.5


def test_association_feature_gate_rejects_wrong_color_view():
    views, masks, depths = injection._scene()
    rng = np.random.default_rng(3)
    red = np.zeros((injection.H, injection.W, 3), dtype=np.uint8)
    red[..., 0] = 230
    blue = np.zeros_like(red)
    blue[..., 2] = 230
    features = {}
    for v in views:
        name = v["name"]
        img = red if name != views[3]["name"] else blue
        features[name] = mask_color_feature(img, masks[name])
    result = associate_measure(masks, depths, {"views": views},
                               features=features)
    assert result["trusted"] is True
    assert views[3]["name"] not in result["trusted_views"]
    stats = result["per_view"][views[3]["name"]]
    assert stats["feature_similarity"] is not None
    assert stats["feature_similarity"] < 0.5


def test_association_graded_single_view_degradation():
    views, masks, depths = injection._scene()
    only = views[0]["name"]
    args = ({"views": views},)
    masks_single = {only: masks[only]}
    depths_single = {only: depths[only]}
    strict = associate_measure(masks_single, depths_single, *args)
    assert strict["trusted"] is False
    assert "at least 2" in strict["reason"]
    graded = associate_measure(masks_single, depths_single, *args,
                               allow_single_view=True)
    assert graded["trusted"] is True
    assert graded["mode"] == "single_view"
    assert graded["degraded_reason"] == "single_view_only"
    assert graded["trusted_views"] == [only]
    assert graded["box"] is not None


def test_fault_injection_15_cases_and_negative_samples(tmp_path):
    out = tmp_path / "injection.json"
    result = injection.run(out)
    assert result["n_cases"] == 15
    assert result["n_recovered"] == 15
    assert result["negative_zero_false_repair"] is True
    assert result["ok"] is True
    assert out.exists()
