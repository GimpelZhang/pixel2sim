"""Phase 16 P1 unit tests: per-frame camera corrections (A.3.3)."""

from __future__ import annotations

import math

import numpy as np
import pytest
import torch

from p2s.optimizer import camera_correction as cc
from p2s.optimizer.fit import _admit
from p2s.optimizer.params import ParamBounds


def test_identity_at_unit_half_and_bounds():
    rpy, trans = cc.corrections_from_units(torch.full((2, 6), 0.5))
    assert torch.allclose(rpy, torch.zeros_like(rpy), atol=1e-7)
    assert torch.allclose(trans, torch.zeros_like(trans), atol=1e-7)
    rpy_hi, trans_hi = cc.corrections_from_units(torch.ones((1, 1, 6)))
    assert torch.allclose(rpy_hi, torch.full_like(rpy_hi, math.radians(2.0)),
                          atol=1e-6)
    assert torch.allclose(trans_hi, torch.full_like(trans_hi, 0.03), atol=1e-7)
    rpy_lo, trans_lo = cc.corrections_from_units(torch.zeros((1, 1, 6)))
    assert torch.allclose(rpy_lo, torch.full_like(rpy_lo, -math.radians(2.0)),
                          atol=1e-6)
    assert torch.allclose(trans_lo, torch.full_like(trans_lo, -0.03), atol=1e-7)


def test_in_bounds_and_out_of_bounds_detection():
    ok = torch.full((3, 6), 0.5)
    assert cc.corrections_in_bounds(ok) is True
    bad = ok.clone()
    bad[1, 2] = 1.2
    assert cc.corrections_in_bounds(bad) is False
    assert cc.corrections_in_bounds(torch.zeros((1, 6))) is True
    # admission rejects out-of-bounds camera corrections
    cfg = {"admission": {"min_mean_iou_gain": 0.002,
                         "max_worst_view_drop": 0.02,
                         "max_any_view_drop": 0.05,
                         "max_edge_growth_ratio": 2.0}}
    bounds = {"W": ParamBounds("W", 0.2, 0.15, 0.25, False)}
    admitted, reasons, _ = _admit([0.8, 0.8], [0.9, 0.9], 1.0, 1.0,
                                  {"W": 0.2}, bounds, (0, 0, 0), (0, 0, 0),
                                  cfg, camera_units=bad)
    assert not admitted and "camera_out_of_bounds" in reasons


def test_corrected_transform_composition_and_grad():
    base = torch.eye(4)[:3, :4].repeat(2, 1, 1).float()
    units = torch.full((1, 2, 6), 0.5, requires_grad=True)
    out = cc.corrected_transforms(base, units)
    assert torch.allclose(out[0], base, atol=1e-6)
    assert out.shape == (1, 2, 3, 4)
    # a non-identity translation composes as dT @ T
    units2 = torch.full((1, 2, 6), 0.5)
    units2[0, 0, 3] = 1.0  # +3 cm along camera x
    out2 = cc.corrected_transforms(base, units2)
    assert torch.allclose(out2[0, 0, :3, 3],
                          torch.tensor([0.03, 0.0, 0.0]), atol=1e-6)
    # gradient flows to the camera unit parameters
    loss = out[0, 0, :3, 3].sum()
    loss.backward()
    assert units.grad is not None and torch.isfinite(units.grad).all()


def test_apply_units_to_cameras_only_touches_selected_view():
    t0 = np.eye(4)
    t1 = np.eye(4)
    t1[:3, 3] = [1.0, 2.0, 3.0]
    cameras = {"views": [
        {"name": "v0", "K": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
         "T_world_to_cam": t0.tolist()},
        {"name": "v1", "K": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
         "T_world_to_cam": t1.tolist()}]}
    revised = cc.apply_units_to_cameras(cameras, {"v1": [0.5, 0.5, 0.5,
                                                         1.0, 0.5, 0.5]})
    assert np.allclose(revised["views"][0]["T_world_to_cam"], t0)
    assert revised["views"][1]["T_world_to_cam"][0][3] == pytest.approx(
        1.0 + 0.03, abs=1e-9)
    # original document untouched
    assert cameras["views"][1]["T_world_to_cam"][0][3] == 1.0
    assert revised["camera_corrections"]["per_view"]["v1"]["translation_m"][0] \
        == pytest.approx(0.03)


def test_env_switch(monkeypatch):
    monkeypatch.delenv("P2S_CAMERA_CORRECTION", raising=False)
    assert cc.camera_correction_enabled() is False
    monkeypatch.setenv("P2S_CAMERA_CORRECTION", "1")
    assert cc.camera_correction_enabled() is True
    monkeypatch.setenv("P2S_CAMERA_CORRECTION", "0")
    assert cc.camera_correction_enabled() is False


def test_units_from_corrections_roundtrip():
    unit = cc.units_from_corrections([math.radians(2.0), 0.0, -math.radians(1.0)],
                                     [0.03, -0.015, 0.0])
    rpy, trans = cc.corrections_from_units(torch.tensor([[unit]]))
    assert [math.degrees(v) for v in rpy[0, 0].tolist()] == pytest.approx(
        [2.0, 0.0, -1.0], abs=1e-5)
    assert trans[0, 0].tolist() == pytest.approx([0.03, -0.015, 0.0], abs=1e-7)


def test_revised_camera_error_diagnostic():
    def _cam(doc_angle):
        return {"views": [{"name": "v0", "K": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
                           "T_world_to_cam": [[1, 0, 0, 0], [0, 1, 0, 0],
                                              [0, 0, 1, 0], [0, 0, 0, 1]]}]}
    diag = cc.revised_camera_error_vs_gt(_cam(0), _cam(0), _cam(0))
    assert diag["median_after_rotation_deg"] == pytest.approx(0.0, abs=1e-6)
    assert diag["median_before_translation_m"] == pytest.approx(0.0, abs=1e-9)
    assert "never fed back" in diag["note"]
