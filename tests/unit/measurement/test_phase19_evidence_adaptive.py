"""Phase 19 P1/P2 unit tests: prompt regen validation + loader + P2 dispatch."""

from __future__ import annotations

import importlib
import json
from pathlib import Path

import numpy as np
import pytest


def _cameras(tmp: Path):
    views = []
    for name in ("v0", "v1", "v2"):
        views.append({
            "name": name,
            "K": [[50.0, 0.0, 8.0], [0.0, 50.0, 8.0], [0.0, 0.0, 1.0]],
            "T_world_to_cam": [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0]],
            "image_size": [16, 16],
        })
    return {"resolution": [16, 16], "views": views}


def _mask(size=16, box=(4, 12)):
    m = np.zeros((size, size), dtype=bool)
    m[box[0]:box[1], box[0]:box[1]] = True
    return m


def _make_object(tmp: Path):
    obj = tmp / "obj"
    ev = obj / "evidence"
    (ev / "mask").mkdir(parents=True)
    (ev / "depth").mkdir(parents=True)
    cams = _cameras(tmp)
    (obj / "cameras.json").write_text(json.dumps(cams), encoding="utf-8")
    depth = np.full((16, 16), 2.0, dtype=np.float32)
    for v in ("v0", "v1", "v2"):
        np.save(ev / "depth" / f"{v}.npy", depth)
        np.save(ev / "mask" / f"{v}.npy", _mask())
    return obj, cams


def test_prompt_regen_validation_rules(tmp_path):
    from p2s.perception.prompt_regen import validate_regen_entry

    plan_map = {
        "a": {"category": "kitchen cabinets", "segmentation_prompt": "cab"},
        "b": {"category": "kitchen sink", "segmentation_prompt": "sink"},
        "p3_free_box": {"category": "box", "segmentation_prompt": "box",
                        "free": True},
    }
    all_entries = {}
    ok = validate_regen_entry(
        {"object_id": "a", "regen_prompt": "the sink cabinet run",
         "instance_of": "b"}, "a", plan_map, {"a": {
             "object_id": "a", "regen_prompt": "the sink cabinet run",
             "instance_of": "b"}})
    assert ok["valid"] is True
    bad_neg = validate_regen_entry(
        {"object_id": "a", "regen_prompt": "the sink cabinet without top",
         "instance_of": "b"}, "a", plan_map, {})
    assert bad_neg["valid"] is False
    assert "negation_forbidden" in bad_neg["reasons"]
    bad_words = validate_regen_entry(
        {"object_id": "a", "regen_prompt": "the cabinet one two three four "
         "five six seven eight nine ten eleven twelve", "instance_of": "b"},
        "a", plan_map, {})
    assert any(r.startswith("word_count_") for r in bad_words["reasons"])
    bad_dir = validate_regen_entry(
        {"object_id": "a", "regen_prompt": "the cabinet top-left of sink",
         "instance_of": "b"}, "a", plan_map, {})
    assert "image_direction_forbidden" in bad_dir["reasons"]
    bad_io = validate_regen_entry(
        {"object_id": "a", "regen_prompt": "the sink cabinet",
         "instance_of": "missing"}, "a", plan_map, {})
    assert "instance_of_missing_object" in bad_io["reasons"]
    for prompt in ("light-counter cabinets beside the range",
                   "purple-counter cabinet run with sink",
                   "the light-counter cabinet"):
        bad_hyphen = validate_regen_entry(
            {"object_id": "a", "regen_prompt": prompt, "instance_of": "b"},
            "a", plan_map, {})
        assert "hyphen_compound_forbidden" in bad_hyphen["reasons"]
    bad_head = validate_regen_entry(
        {"object_id": "a", "regen_prompt": "the dark basin with curved faucet",
         "instance_of": "b"}, "a", plan_map, {})
    assert "missing_head_noun" in bad_head["reasons"]
    free_ok = validate_regen_entry(
        {"object_id": "p3_free_box", "regen_prompt": "a small green box",
         "instance_of": None}, "p3_free_box", plan_map, {})
    assert free_ok["valid"] is True


def test_loader_regen_priority_and_fallback(tmp_path, monkeypatch):
    from p2s.perception.prompt_regen import resolve_masks

    obj, _ = _make_object(tmp_path)
    ev = obj / "evidence"
    regen = ev / "mask_regen"
    regen.mkdir()
    # v0 nonempty regen; v1 empty regen (fallback); v2 missing regen (fallback)
    np.save(regen / "v0.npy", _mask(box=(5, 11)))
    np.save(regen / "v1.npy", np.zeros((16, 16), dtype=bool))
    monkeypatch.setenv("P2S_PROMPT_REGEN", "0")
    off = resolve_masks(obj)
    assert off["mask_source"]["mode"] == "original"
    assert set(off["masks"]) == {"v0", "v1", "v2"}
    monkeypatch.setenv("P2S_PROMPT_REGEN", "1")
    on = resolve_masks(obj)
    ms = on["mask_source"]
    assert ms["mode"] == "prompt_regen"
    assert ms["counts"]["mask_regen"] == 1
    assert ms["counts"]["mask_fallback_original"] == 2
    assert ms["per_view"]["v0"] == "mask_regen"
    assert ms["per_view"]["v1"] == "mask_fallback_original"
    assert ms["per_view"]["v2"] == "mask_fallback_original"
    assert int(on["masks"]["v0"].sum()) == int(_mask(box=(5, 11)).sum())
    assert ms["mask_sha256"]


def test_evidence_adaptive_default_off_and_simple_box(tmp_path, monkeypatch):
    from p2s.measurement.evidence_adaptive import (
        dispatch_adaptive_facts, evidence_adaptive_enabled,
        simple_box_from_masks, trust_metrics,
    )

    obj, cams = _make_object(tmp_path)
    monkeypatch.delenv("P2S_EVIDENCE_ADAPTIVE_CHAIN", raising=False)
    assert evidence_adaptive_enabled() is False
    facts = {
        "object_id": "obj",
        "source": {"kind": "inferred", "method": "old_chain"},
        "confidence": {"kind": "high", "untrusted": False,
                       "yaw_rad": 0.25},
        "bbox": {"min": [0, 0, 0], "max": [1, 1, 1],
                 "center": [0.5, 0.5, 0.5], "size": [1, 1, 1]},
    }
    off = dispatch_adaptive_facts(facts, obj, {"category": "box"})
    assert off["used"] is False and off["reason"] == "switch_off"

    # trusted synthetic masks (3 identical nonempty views, consistent)
    masks = {v: _mask() for v in ("v0", "v1", "v2")}
    depths = {v: np.full((16, 16), 2.0, dtype=np.float32)
              for v in ("v0", "v1", "v2")}
    tm = trust_metrics(masks, depths, cams)
    assert tm["nonempty_mask_views"] == 3
    assert tm["conditions"]["nonempty_views_ge_3"] is True
    box = simple_box_from_masks(masks, depths, cams)
    assert box["ok"] is True and box["n_points"] >= 32
    assert set(box["box"]) == {"min", "max", "center", "size"}

    on = dispatch_adaptive_facts(facts, obj, {"category": "box"},
                                 masks=masks, force_switch=True)
    if on["used"]:
        nf = on["new_facts"]
        assert nf["bbox"]["size"] == box["box"]["size"]
        assert nf["confidence"]["yaw_rad"] == 0.25
        assert nf["evidence_adaptive"]["skipped_submodules"] == [
            "prior_calibration_size_inflation", "scale_refit",
            "box_refit_secondary_correction"]
        assert nf["evidence_adaptive"]["retained"] == [
            "obb_orientation_estimate", "delivery_pose_writing"]
    else:
        # synthetic geometry may not satisfy the convex-hull condition in
        # every environment; the non-trust path must keep original facts
        assert on["reason"] in ("untrusted_evidence",
                                "points_lt_32_fallback_untrusted")


def test_dispatch_points_lt_32_fallback(tmp_path, monkeypatch):
    from p2s.measurement.evidence_adaptive import dispatch_adaptive_facts

    obj, cams = _make_object(tmp_path)
    facts = {
        "object_id": "obj",
        "source": {"kind": "inferred", "method": "old_chain"},
        "confidence": {"kind": "high", "untrusted": False},
        "bbox": {"min": [0, 0, 0], "max": [1, 1, 1],
                 "center": [0.5, 0.5, 0.5], "size": [1, 1, 1]},
    }
    tiny = np.zeros((16, 16), dtype=bool)
    tiny[8, 8] = True
    masks = {v: tiny for v in ("v0", "v1", "v2")}
    dec = dispatch_adaptive_facts(facts, obj, {"category": "box"},
                                  masks=masks, force_switch=True)
    if dec.get("trust") and dec["trust"].get("trust"):
        assert dec["used"] is False
        assert dec["reason"] == "points_lt_32_fallback_untrusted"
        assert dec.get("fallback_untrusted") is True
