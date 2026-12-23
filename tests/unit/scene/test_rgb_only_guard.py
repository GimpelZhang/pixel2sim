"""Phase 8 F3④: RGB-only input contract / GT leak guard tests."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from p2s.scene.rgb_only import (GTLeakError, REQUIRED_VIEWS, assert_no_gt_fields,
                                assert_rgb_only, inspect_rgb_only)


def _make_package(root: Path) -> Path:
    (root / "rgb").mkdir(parents=True)
    for view in REQUIRED_VIEWS:
        (root / "rgb" / f"{view}.png").write_bytes(b"png")
    (root / "scene_meta.json").write_text(json.dumps({
        "scene_id": "scene_test", "source": "RoboCasa365",
        "input_mode": "rgb_only", "views": 16,
        "view_ids": list(REQUIRED_VIEWS), "resolution": [512, 512],
    }), encoding="utf-8")
    return root


def test_rgb_only_valid_package_passes(tmp_path):
    root = _make_package(tmp_path / "scene")
    report = inspect_rgb_only(root)
    assert report["ok"] is True, report["violations"]
    assert assert_rgb_only(root)["ok"] is True


@pytest.mark.parametrize("forbidden", [
    "cameras.json", "plan.json", "free_objects.json", "depth", "valid",
    "depth_meta.json", "scene_truth.json", "fixture_boxes.json",
    "estimated_cameras.json",
])
def test_rgb_only_rejects_gt_inputs(tmp_path, forbidden):
    root = _make_package(tmp_path / "scene")
    target = root / forbidden
    if "." in forbidden:
        target.write_text("{}", encoding="utf-8")
    else:
        target.mkdir()
    report = inspect_rgb_only(root)
    assert report["ok"] is False
    assert any(forbidden in item for item in report["violations"])
    with pytest.raises(GTLeakError):
        assert_rgb_only(root)


def test_rgb_only_rejects_gt_fields_in_scene_meta(tmp_path):
    root = _make_package(tmp_path / "scene")
    meta = json.loads((root / "scene_meta.json").read_text(encoding="utf-8"))
    meta["cameras"] = {"views": []}
    (root / "scene_meta.json").write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(GTLeakError, match="forbidden scene_meta keys"):
        assert_rgb_only(root)
    with pytest.raises(GTLeakError):
        assert_no_gt_fields({"scene_id": "x", "layout": {}})
    assert_no_gt_fields({"scene_id": "x", "input_mode": "rgb_only"})


def test_rgb_only_rejects_missing_views_and_extra_entries(tmp_path):
    root = _make_package(tmp_path / "scene")
    (root / "rgb" / "orbit00.png").unlink()
    (root / "notes.txt").write_text("leak", encoding="utf-8")
    report = inspect_rgb_only(root)
    assert report["ok"] is False
    assert any("missing fixed views" in item for item in report["violations"])
    assert any("notes.txt" in item for item in report["violations"])


def test_camera_quality_umeyama_recovers_similarity():
    from tools.phase8.eval_camera_quality import umeyama_similarity

    rng = np.random.default_rng(7)
    src = rng.normal(size=(16, 3))
    angle = 0.4
    R = np.array([[np.cos(angle), -np.sin(angle), 0],
                  [np.sin(angle), np.cos(angle), 0],
                  [0, 0, 1]])
    scale = 2.5
    t = np.array([1.0, -2.0, 0.5])
    dst = scale * (src @ R.T) + t
    result = umeyama_similarity(src, dst)
    assert result["scale"] == pytest.approx(scale, rel=1e-9)
    assert result["rms_m"] == pytest.approx(0.0, abs=1e-9)
    assert np.asarray(result["translation"]) == pytest.approx(t, abs=1e-9)
