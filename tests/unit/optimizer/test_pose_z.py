"""Phase 7 P5 fix: measured initial z placement offset (pose z)."""

from __future__ import annotations

import torch

from p2s.optimizer import fit as fit_module
from p2s.optimizer.params import (POSE_ROT, POSE_TRANS, POSE_Z_OFFSET,
                                  pose_from_raw, pose_from_unit,
                                  pose_in_bounds, pose_to_unit)


def test_pose_z_offset_roundtrip_and_context():
    unit = torch.full((5,), 0.5)
    xyz0, rpy0 = pose_from_unit(unit)
    assert float(xyz0[2]) == 0.0  # default / RoboCasa floor behaviour
    token = POSE_Z_OFFSET.set(0.83)
    try:
        xyz, rpy = pose_from_unit(unit)
        assert abs(float(xyz[2]) - 0.83) < 1e-6
        raw = torch.zeros(5)
        xyz_r, _ = pose_from_raw(raw)
        assert abs(float(xyz_r[2]) - 0.83) < 1e-6
        assert pose_in_bounds(rpy, xyz)
        encoded = pose_to_unit(rpy.tolist(), xyz.tolist())
        assert encoded.shape == (5,)
    finally:
        POSE_Z_OFFSET.reset(token)
    # context reset -> floor behaviour returns
    assert float(pose_from_unit(unit)[0][2]) == 0.0


def test_pose_in_bounds_checks_three_dimensional_xyz():
    rpy = torch.zeros(3)
    assert pose_in_bounds(rpy, [0.0, 0.0, 0.83], z_offset=0.83)
    assert not pose_in_bounds(rpy, [0.0, 0.0, 0.83], z_offset=0.0)
    assert not pose_in_bounds(rpy, [POSE_TRANS + 0.01, 0.0, 0.0])
    assert not pose_in_bounds([POSE_ROT + 0.01, 0.0, 0.0], [0.0, 0.0, 0.0])


def test_fit_program_applies_and_restores_z_offset(monkeypatch):
    seen = {}

    def fake_impl(program_path, evidence_dir, out_path, **kwargs):
        seen["z"] = float(POSE_Z_OFFSET.get())
        return {"pose": {"xyz": [0.1, 0.2, seen["z"]], "rpy": [0, 0, 0]},
                "determinism": {}}

    monkeypatch.setattr(fit_module, "_fit_program_impl", fake_impl)
    result = fit_module.fit_program(
        "p.py", "ev", "fit.json", initial_pose={
            "xyz": [0.1, 0.2, 0.9], "rpy": [0, 0, 0]})
    assert seen["z"] == 0.9
    assert result["pose_z_offset"] == 0.9
    assert float(POSE_Z_OFFSET.get()) == 0.0
    # RoboCasa floor fit without initial pose stays z=0
    result0 = fit_module.fit_program("p.py", "ev", "fit.json")
    assert result0["pose_z_offset"] == 0.0
    assert seen["z"] == 0.0
