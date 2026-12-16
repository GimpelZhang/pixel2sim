"""Phase 5 P2/P3: GT fixture boxes, geom_aabb semantics, IoU matching."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

from p2s.scene_loop.inventory import built_entities


def test_geom_aabb_is_center_plus_half_size(tmp_path: Path):
    # MuJoCo geom_aabb = (center, half-size): a box with half-size
    # (0.2, 0.15, 0.25) is 0.4 x 0.3 x 0.5 in world extent.
    run = tmp_path / "run"
    (run / "scene").mkdir(parents=True)
    (run / "scene" / "scene.xml").write_text(
        "<mujoco><worldbody>"
        "<body name='oven__body' pos='0 0 0'>"
        "<geom name='g' type='box' size='0.2 0.15 0.25'/>"
        "</body></worldbody></mujoco>", encoding="utf-8")
    built = built_entities(run)["oven"]
    assert np.allclose(built["world_aabb_size"], [0.4, 0.3, 0.5], atol=1e-9)
    assert abs(built["longest_extent_m"] - 0.5) < 1e-9


def test_gt_marker_geom_at_z10_is_skipped():
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    from tools.phase5.extract_scene_gt_boxes import is_marker_geom

    assert is_marker_geom(10.365) is True
    assert is_marker_geom(2.2) is False
    assert is_marker_geom(-0.1) is False


def _box(center, size):
    center = np.asarray(center, dtype=float)
    size = np.asarray(size, dtype=float)
    return {"min": (center - size / 2).tolist(),
            "max": (center + size / 2).tolist()}


def test_box_iou_and_nearest_instance_matching():
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    from tools.phase5.fixture_fidelity_eval import box_iou_3d, match_scene

    a_min, a_max = np.zeros(3), np.ones(3)
    b_min, b_max = np.array([0.5, 0, 0]), np.array([1.5, 1, 1])
    assert abs(box_iou_3d(a_min, a_max, b_min, b_max) - 0.5 / 1.5) < 1e-9

    predicted = {"p1": _box((0, 0, 0), (1, 1, 1)),
                 "p2": _box((5, 5, 5), (1, 1, 1))}
    gt_instances = [
        {"instance_id": "g1", **_box((0.1, 0, 0), (1, 1, 1))},
        {"instance_id": "g2", **_box((10, 10, 10), (1, 1, 1))},
    ]
    result = match_scene(predicted, gt_instances, iou_min=0.3)
    matched = {(m["pred_id"], m["gt_instance_id"]) for m in result["matches"]}
    assert ("p1", "g1") in matched
    assert "p2" in result["unmatched_pred"]
    assert "g2" in result["unmatched_gt"]


def test_side_relative_error_definition():
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    from tools.phase5.fixture_fidelity_eval import box_iou_3d

    # 3-side max relative error for sizes 1.2 x 0.65 x 0.9 vs 1.0 x 0.65 x 0.9
    pred = np.array([1.2, 0.65, 0.9])
    gt = np.array([1.0, 0.65, 0.9])
    error = max(abs(pred[i] - gt[i]) / gt[i] for i in range(3))
    assert abs(error - 0.2) < 1e-12
    assert box_iou_3d(np.zeros(3), pred, np.zeros(3), pred) == 1.0
