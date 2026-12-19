"""Phase 6 P1: scene fixture measurement, calibration and prior caps."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from p2s.measurement.scene_fixtures import (
    _classify_entry,
    _prior_box,
    _split_runs,
    calibrate_depth_from_free_objects,
)
from p2s.scene.hybrid import cap_measured_box


def _look_at(eye, target):
    eye = np.asarray(eye, dtype=float)
    forward = np.asarray(target, dtype=float) - eye
    forward /= np.linalg.norm(forward)
    up = np.array([0.0, 0.0, 1.0])
    right = np.cross(forward, up)
    right /= np.linalg.norm(right)
    down = np.cross(forward, right)
    r_cv = np.stack([right, down, forward], axis=0)
    t = np.eye(4)
    t[:3, :3] = r_cv
    t[:3, 3] = -r_cv @ eye
    return t


def test_calibration_recovers_per_view_metric_scale(tmp_path: Path):
    from PIL import Image

    k = np.array([[100.0, 0.0, 32.0], [0.0, 100.0, 32.0], [0.0, 0.0, 1.0]])
    camera_pos = np.array([0.0, 0.0, 0.0])
    anchor = np.array([0.2, -0.05, 1.0])
    t = _look_at(camera_pos, anchor)
    pc = t[:3, :3] @ anchor + t[:3, 3]
    u = k[0, 0] * pc[0] / pc[2] + k[0, 2]
    v = k[1, 1] * pc[1] / pc[2] + k[1, 2]
    raw_scale = 0.8  # raw depth must be multiplied by 1/0.8 = 1.25
    true_depth = float(pc[2])
    image = np.zeros((64, 64, 3), dtype=np.uint8)
    image[int(round(v)) - 4:int(round(v)) + 5,
          int(round(u)) - 4:int(round(u)) + 5] = (0, 255, 0)
    (tmp_path / "rgb").mkdir()
    (tmp_path / "depth").mkdir()
    Image.fromarray(image).save(tmp_path / "rgb" / "v0.png")
    np.save(tmp_path / "depth" / "v0.npy", np.full((64, 64), true_depth * raw_scale,
                                            dtype=np.float32))
    (tmp_path / "free_objects.json").write_text(json.dumps({
        "free_objects": [{"name": "p3_free_box", "color": "green",
                          "pos": anchor.tolist()}]}), encoding="utf-8")
    cameras = {"resolution": [64, 64],
               "views": [{"name": "v0", "K": k.tolist(),
                          "T_world_to_cam": t.tolist(),
                          "image_size": [64, 64]}]}
    result = calibrate_depth_from_free_objects(tmp_path, cameras)
    assert result["scales"]["v0"] == pytest.approx(1.0 / raw_scale, rel=2e-2)
    assert result["missing"] == []


def test_calibration_falls_back_when_no_anchor_visible(tmp_path: Path):
    from PIL import Image

    (tmp_path / "rgb").mkdir()
    (tmp_path / "depth").mkdir()
    Image.fromarray(np.zeros((32, 32, 3), dtype=np.uint8)).save(tmp_path / "rgb" / "v0.png")
    np.save(tmp_path / "depth" / "v0.npy", np.ones((32, 32), dtype=np.float32))
    k = np.eye(3)
    t = np.eye(4)
    cameras = {"resolution": [32, 32],
               "views": [{"name": "v0", "K": k.tolist(),
                          "T_world_to_cam": t.tolist(),
                          "image_size": [32, 32]}]}
    result = calibrate_depth_from_free_objects(tmp_path, cameras)
    assert result["scales"]["v0"] == 1.0
    assert result["missing"] == ["v0"]


def test_split_runs_splits_on_support_dip():
    profile = [50] * 5 + [1] * 5 + [50] * 5
    run = {"axis": 1, "sign": -1, "coord": -0.5, "t0": 0.0, "t1": 1.5,
           "z0": 0.1, "z1": 0.9, "band": "base", "n": 750,
           "profile": profile, "pz95": [0.8] * len(profile),
           "pz05": [0.1] * len(profile)}
    split = _split_runs([run])
    assert len(split) == 2
    assert split[0]["t1"] < split[1]["t0"]
    assert split[0]["t0"] == pytest.approx(0.0)
    assert split[1]["t1"] == pytest.approx(1.5)


def test_plan_entry_classification_and_prior_fallback():
    assert _classify_entry("island_stack_1", "kitchen cabinet") == "island"
    assert _classify_entry("stack_3", "kitchen cabinet") == "base"
    assert _classify_entry("cab_main", "kitchen cabinet") == "upper"
    assert _classify_entry("fridge_top", "refrigerator") == "upper"
    box = _prior_box("kitchen cabinet")
    size = np.asarray(box["size"])
    assert np.all(size > 0.05)
    assert box["untrusted"] is True
    assert np.allclose(np.asarray(box["max"]) - np.asarray(box["min"]), size)


def test_cap_measured_box_reads_fixture_priors_authority():
    capped, center = cap_measured_box("kitchen cabinet",
                                      [3.0, 2.0, 2.0], [0.0, 0.0, 1.0])
    assert capped[0] <= 2.0 and capped[1] <= 0.90 and capped[2] <= 1.20
    # bottom face preserved against the floor
    assert center[2] - 0.5 * capped[2] == pytest.approx(0.0, abs=1e-6)
    assert not hasattr(__import__("p2s.scene.hybrid", fromlist=["x"]), "SIZE_CAPS")


def test_split_runs_resolves_fine_valley_between_cabinets():
    # Two occupied blocks separated by a support valley (5 fine bins).
    profile = [40] * 8 + [1] * 5 + [40] * 8
    run = {"axis": 0, "sign": -1, "coord": 0.0, "t0": 0.0, "t1": 1.0,
           "z0": 0.05, "z1": 0.89, "band": "base", "n": 801,
           "profile": profile, "pz95": [0.85] * len(profile),
           "pz05": [0.05] * len(profile)}
    split = _split_runs([run])
    assert len(split) == 2
    assert split[0]["t1"] < split[1]["t0"]
    assert split[0]["n"] > 0 and split[1]["n"] > 0


def test_tile_width_prior_is_one_metre():
    from p2s.measurement.scene_fixtures import TILE_WIDTH_M

    assert TILE_WIDTH_M == pytest.approx(1.0)
