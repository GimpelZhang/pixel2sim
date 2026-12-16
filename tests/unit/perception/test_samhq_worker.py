"""Phase 5 P8: SAM-HQ worker helpers and pipeline backend selection."""

from __future__ import annotations

import inspect

import numpy as np

from p2s.perception.samhq_worker import _model_type, _to_xyxy


def test_model_type_detected_from_checkpoint_name():
    assert _model_type("/x/sam_hq_vit_tiny.pth") == "vit_tiny"
    assert _model_type("/x/sam_hq_vit_b.pth") == "vit_b"
    assert _model_type("/x/sam_hq_vit_l.pth") == "vit_l"
    assert _model_type("/x/sam_hq_vit_h.pth") == "vit_h"


def test_normalized_box_to_pixel_xyxy_clips():
    box = _to_xyxy([0.5, 0.5, 0.5, 0.25], 640, 480)
    assert np.allclose(box, [160.0, 180.0, 480.0, 300.0])
    edge = _to_xyxy([0.0, 0.0, 1.0, 1.0], 100, 100)
    assert np.allclose(edge, [0.0, 0.0, 50.0, 50.0])
    assert _to_xyxy(None, 640, 480) is None


def test_pipeline_exposes_sam_backend_selection():
    from p2s.perception.pipeline import perceive

    params = inspect.signature(perceive).parameters
    assert params["sam_backend"].default == "sam3"
    assert "samhq_checkpoint" in params
