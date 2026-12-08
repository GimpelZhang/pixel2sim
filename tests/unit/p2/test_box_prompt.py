"""The SAM 3 object box prompt uses the render frame and an optional margin."""

from __future__ import annotations

import numpy as np

from p2s.perception.pipeline import _box_prompt


def _view():
    return {"K": [[100.0, 0.0, 50.0], [0.0, 100.0, 50.0], [0.0, 0.0, 1.0]],
            "T_world_to_cam": np.eye(4).tolist(), "projection": "perspective"}


def test_box_prompt_is_centered_and_normalized():
    bbox = {"min": [-0.1, -0.1, 1.0], "max": [0.1, 0.1, 1.0]}
    box = _box_prompt(bbox, _view(), 100, 100)
    assert box is not None
    cx, cy, w, h = box
    assert abs(cx - 0.5) < 1e-6 and abs(cy - 0.5) < 1e-6
    assert 0 < w <= 1 and 0 < h <= 1


def test_box_prompt_margin_expands_around_the_center():
    bbox = {"min": [-0.1, -0.1, 1.0], "max": [0.1, 0.1, 1.0]}
    tight = _box_prompt(bbox, _view(), 100, 100)
    loose = _box_prompt(bbox, _view(), 100, 100, margin=1.5)
    assert loose[0] == tight[0] and loose[1] == tight[1]
    assert abs(loose[2] - 1.5 * tight[2]) < 1e-6
    assert abs(loose[3] - 1.5 * tight[3]) < 1e-6


def test_box_prompt_margin_is_clipped_to_the_image():
    bbox = {"min": [-0.2, -0.2, 1.0], "max": [0.2, 0.2, 1.0]}
    box = _box_prompt(bbox, _view(), 100, 100, margin=2.0)
    cx, cy, w, h = box
    assert 0 <= cx - w / 2 and cx + w / 2 <= 1.0
    assert 0 <= cy - h / 2 and cy + h / 2 <= 1.0
