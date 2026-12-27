"""Phase 16 P4 unit tests: horizontal top + repeated kind inventory."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import numpy as np

from p2s.measurement import measure_modes as mm


def _box(cid, category, center, yaw=None, views=None):
    return {"object_id": cid, "category": category,
            "bbox": {"center": list(center), "size": [0.4, 0.4, 0.8]},
            "yaw_rad": yaw, "views": views}


def test_measure_mode_normalization_and_validation():
    assert mm.normalize_measure_mode("perceived") == "object"
    assert mm.normalize_measure_mode("horizontal_top") == "horizontal_top"
    assert mm.normalize_measure_mode("repeated_kind") == "repeated_kind"
    assert mm.normalize_measure_mode("nonsense") == "object"
    plan = {"objects": [{"object_id": "a", "measure_mode": "perceived"},
                        {"object_id": "b", "measure_mode": "object"}]}
    report = mm.normalize_plan_modes(plan)
    assert report["changed"] == 1
    assert plan["objects"][0]["measure_mode"] == "object"
    assert plan["objects"][0]["measure_mode_raw"] == "perceived"
    # repeated_kind with count < 2 downgrades to object with reason
    val = mm.validate_measure_mode_declaration(
        {"measure_mode": "repeated_kind", "kind_row": {"count": 1}},
        repeated_inventory={"rows": []})
    assert val["validated"] == "object" and val["downgraded"] is True
    assert val["reason"] == "repeated_kind_count_lt_2"
    # horizontal_top without supporting evidence downgrades
    val2 = mm.validate_measure_mode_declaration(
        {"measure_mode": "horizontal_top"}, object_dir=Path("/nonexistent"))
    assert val2["validated"] == "object"
    assert val2["reason"] == "horizontal_top_not_supported"


def test_repeated_kind_inventory_rows_spacing_yaw_inferred():
    copies = [
        _box("c0", "stool", [0.0, 0.0, 0.4]),
        _box("c1", "stool", [0.5, 0.0, 0.4]),
        _box("c2", "stool", [1.0, 0.0, 0.4]),
    ]
    inv = mm.inventory_repeated_kind(copies)
    assert len(inv["rows"]) == 1
    row = inv["rows"][0]
    assert row["count"] == 3
    assert row["spacing_m"] == 0.5
    assert row["yaw_sources"] == ["inferred", "inferred", "inferred"]
    assert row["facing_deg"] is not None
    assert len(row["positions"]) == 3 and len(row["yaws"]) == 3
    # measured yaw where the row's front is seen
    copies[1]["yaw_rad"] = 0.25
    copies[1]["views"] = ["orbit00", "top00"]
    inv2 = mm.inventory_repeated_kind(copies)
    row2 = inv2["rows"][0]
    order = row2["object_ids"]
    idx = order.index("c1")
    assert row2["yaw_sources"][idx] == "measured"
    assert row2["yaws"][idx] == 0.25


def test_horizontal_top_mask_sweep(tmp_path: Path):
    obj = tmp_path / "obj"
    (obj / "evidence" / "mask").mkdir(parents=True)
    (obj / "evidence" / "depth").mkdir(parents=True)
    res = 32
    k = [[50.0, 0.0, 16.0], [0.0, 50.0, 16.0], [0.0, 0.0, 1.0]]
    cameras = {"resolution": [res, res],
               "views": [{"name": "top00", "K": k,
                          "T_world_to_cam": np.eye(4).tolist(),
                          "image_size": [res, res]}]}
    (obj / "cameras.json").write_text(json.dumps(cameras), encoding="utf-8")
    mask = np.zeros((res, res), dtype=bool)
    mask[10:22, 8:24] = True
    depth = np.where(mask, 1.0, 0.0).astype(np.float32)
    np.save(obj / "evidence" / "mask" / "top00.npy", mask)
    np.save(obj / "evidence" / "depth" / "top00.npy", depth)
    result = mm.measure_horizontal_top(obj)
    assert result is not None
    assert result["method"] == "horizontal_top_mask_sweep"
    assert result["n_views"] == 1
    bbox = result["bbox"]
    assert bbox["size"][0] > 0.2 and bbox["size"][1] > 0.2
    assert bbox["center"][2] == 1.0  # top plane at z = 1 (camera z)
    assert result["views_used"] == ["top00"]


def test_apply_horizontal_top_updates_facts_and_pose(tmp_path: Path, monkeypatch):
    obj = tmp_path / "obj"
    obj.mkdir()
    facts = {"bbox": {"min": [0.0, 0.0, 0.0], "max": [0.4, 0.4, 0.8],
                      "center": [0.2, 0.2, 0.4], "size": [0.4, 0.4, 0.8]}}
    fit = {"pose": {"xyz": [0.2, 0.2, 0.4], "rpy": [0, 0, 0]}}
    (obj / "facts.json").write_text(json.dumps(facts), encoding="utf-8")
    (obj / "fit.json").write_text(json.dumps(fit), encoding="utf-8")
    monkeypatch.setattr(mm, "measure_horizontal_top", lambda *a, **k: {
        "bbox": {"min": [0.1, 0.1, 0.0], "max": [0.7, 0.5, 0.8],
                 "center": [0.4, 0.3, 0.4], "size": [0.6, 0.4, 0.8]},
        "views_used": ["top00"], "top_height": 0.8, "n_views": 1})
    res = mm.apply_horizontal_top_to_object(obj, apply=True)
    assert res["adopted"] is True
    assert res["delta"] == pytest.approx([0.2, 0.1, 0.0])
    assert res["delta"][0] == pytest.approx(0.2)
    new_facts = json.loads((obj / "facts.json").read_text(encoding="utf-8"))
    assert new_facts["bbox"]["center"] == [0.4, 0.3, 0.4]
    new_fit = json.loads((obj / "fit.json").read_text(encoding="utf-8"))
    assert new_fit["pose"]["xyz"][0] == 0.4
