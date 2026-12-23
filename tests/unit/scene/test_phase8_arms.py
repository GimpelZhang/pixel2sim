"""Phase 8 P3/P5 evaluation helpers and arm switch tests."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest


def test_arm_settings_env(monkeypatch):
    from p2s.scene import phase8_arms as arms

    monkeypatch.delenv("P2S_ARM", raising=False)
    monkeypatch.delenv("P2S_DISABLE_FIT", raising=False)
    monkeypatch.delenv("P2S_DISABLE_WATERTIGHT_REPAIR", raising=False)
    assert arms.arm_settings() == {"fit_pose": True, "watertight_repair": True}
    monkeypatch.setenv("P2S_ARM", "w_o_both")
    assert arms.fit_enabled() is False
    assert arms.watertight_repair_enabled() is False
    assert arms.penetration_repair_enabled() is False
    monkeypatch.setenv("P2S_ARM", "w_o_repair")
    assert arms.fit_enabled() is True
    assert arms.watertight_repair_enabled() is False
    monkeypatch.setenv("P2S_ARM", "full")
    monkeypatch.setenv("P2S_DISABLE_FIT", "1")
    assert arms.fit_enabled() is False


def test_pose_base_xy_search_center_roundtrip():
    import torch
    from p2s.optimizer.params import (POSE_XY_BASE, pose_from_unit,
                                      pose_in_bounds, pose_to_unit)

    token = POSE_XY_BASE.set((2.0, -1.5))
    try:
        xyz, rpy = pose_from_unit(torch.full((5,), 0.5))
        assert xyz.tolist() == pytest.approx([2.0, -1.5, 0.0], abs=1e-6)
        unit = pose_to_unit(rpy.tolist(), xyz.tolist())
        assert unit.tolist() == pytest.approx([0.5] * 5, abs=1e-6)
        assert pose_in_bounds([0, 0, 0], [2.1, -1.4, 0.0], z_offset=0.0)
        assert not pose_in_bounds([0, 0, 0], [2.25, -1.5, 0.0], z_offset=0.0)
    finally:
        POSE_XY_BASE.reset(token)
    # default base stays (0,0) -> Phase 1-7 behaviour
    xyz, _ = pose_from_unit(torch.full((5,), 0.5))
    assert xyz.tolist() == pytest.approx([0.0, 0.0, 0.0], abs=1e-6)


def _box(lo, hi):
    lo = np.asarray(lo, dtype=float)
    hi = np.asarray(hi, dtype=float)
    return {"min": lo.tolist(), "max": hi.tolist(),
            "center": ((lo + hi) / 2).tolist(), "size": (hi - lo).tolist()}


def test_transform_box_applies_similarity():
    from tools.phase8.gap_closure_eval import transform_box

    box = _box([0, 0, 0], [1, 2, 3])
    alignment = {"rotation": np.eye(3).tolist(), "scale": 2.0,
                 "translation": [1.0, -1.0, 0.5]}
    moved = transform_box(box, alignment)
    assert moved["min"] == pytest.approx([1.0, -1.0, 0.5])
    assert moved["max"] == pytest.approx([3.0, 3.0, 6.5])
    assert moved["center"] == pytest.approx([2.0, 1.0, 3.5])


def test_assign_predictions_semantic_compatibility_and_merge():
    from tools.phase8.gap_closure_eval import assign_predictions_to_gt

    gt = [
        {"id": "cab1", "category": "kitchen cabinet", "free": False,
         **_box([0, 0, 0], [1, 1, 1])},
        {"id": "box", "category": "small box", "free": True,
         **_box([2, 0, 0], [2.1, 0.1, 0.1])},
    ]
    predicted = {
        "front_cab": _box([0.0, 0.0, 0.0], [0.4, 1.0, 1.0]),
        "side_cab": _box([0.5, 0.0, 0.0], [1.0, 1.0, 1.0]),
        "green_probe": _box([2.02, 0.0, 0.0], [2.12, 0.1, 0.1]),
    }
    plan = {
        "front_cab": {"object_id": "front_cab", "category": "kitchen cabinet",
                      "free": False},
        "side_cab": {"object_id": "side_cab", "category": "kitchen cabinet",
                     "free": False},
        "green_probe": {"object_id": "green_probe", "category": "small box",
                        "free": True},
    }
    result = assign_predictions_to_gt(gt, predicted, plan)
    assert result["assignments"]["cab1"] == ["front_cab", "side_cab"]
    assert result["assignments"]["box"] == ["green_probe"]
    # Merged bbox spans both predicted components -> center at x=0.5.
    assert result["merged"]["cab1"]["center"] == pytest.approx([0.5, 0.5, 0.5])
    assert result["unmatched_gt"] == []
