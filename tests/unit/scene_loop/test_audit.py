"""Phase 4 P3: audit scoring and action suggestions."""

from __future__ import annotations

from p2s.scene_loop.audit import _action, _iou, crop_box


def test_crop_box_matches_coordinator_quadrants():
    assert crop_box("tl", 100, 100) == (0, 0, 60, 60)
    assert crop_box("br", 100, 100) == (40, 40, 100, 100)
    assert crop_box("full", 100, 100) == (0, 0, 100, 100)
    assert crop_box([10, 20, 30, 40], 100, 100) == (10, 20, 40, 60)
    assert crop_box(None, 100, 100) is None


def test_iou_and_actions():
    import numpy as np

    a = np.zeros((10, 10), dtype=bool)
    b = np.zeros((10, 10), dtype=bool)
    a[:5, :5] = True
    b[:5, :5] = True
    assert _iou(a, b) == 1.0
    b[:5, :5] = False
    b[5:, 5:] = True
    assert _iou(a, b) == 0.0
    assert _action(0.9, 25, 25)[0] == "hoist_literal"
    assert _action(0.5, 25, 25)[0] == "fit_constant"
    assert _action(0.1, 25, 25)[0] == "rewrite_construct"
    assert _action(None, 25, 0)[0] == "declare_missing_control"
    assert _action(None, 0, 0)[0] == "unmeasurable"
