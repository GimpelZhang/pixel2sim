"""Phase 5 P5: scene input package verification (including depth)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from p2s.scene.input_package import verify_scene_input


def _write_package(root: Path, *, with_depth: bool = True,
                   depth_meta: bool = True) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    cameras = {"resolution": [16, 12],
               "views": [{"name": "v0", "K": [[10, 0, 8], [0, 10, 6], [0, 0, 1]],
                          "T_world_to_cam": np.eye(4).tolist()}]}
    (root / "cameras.json").write_text(json.dumps(cameras), encoding="utf-8")
    (root / "rgb").mkdir()
    (root / "rgb" / "v0.png").write_bytes(b"png")
    (root / "plan.json").write_text(json.dumps({"objects": [{"object_id": "a"}]}),
                                    encoding="utf-8")
    (root / "free_objects.json").write_text("{}", encoding="utf-8")
    (root / "scene_meta.json").write_text("{}", encoding="utf-8")
    if with_depth:
        (root / "depth").mkdir()
        np.save(root / "depth" / "v0.npy", np.ones((12, 16), dtype=np.float32))
    if depth_meta:
        (root / "depth_meta.json").write_text(
            json.dumps({"source": "moge-3", "views": ["v0"]}),
            encoding="utf-8")
    return root


def test_complete_scene_input_package_passes(tmp_path: Path):
    package = _write_package(tmp_path / "scene")
    result = verify_scene_input(package)
    assert result["ok"] is True
    assert result["rgb_views"] == 1
    assert result["depth_views"] == 1
    assert result["depth_source"] == "moge-3"


def test_missing_depth_fails_verification(tmp_path: Path):
    package = _write_package(tmp_path / "scene", with_depth=False)
    result = verify_scene_input(package)
    assert result["ok"] is False
    assert any("missing depth" in error for error in result["errors"])


def test_missing_depth_meta_fails_verification(tmp_path: Path):
    package = _write_package(tmp_path / "scene", depth_meta=False)
    result = verify_scene_input(package)
    assert result["ok"] is False
    assert any("depth_meta.json" in error for error in result["errors"])


def test_wrong_depth_shape_fails_verification(tmp_path: Path):
    package = _write_package(tmp_path / "scene")
    np.save(package / "depth" / "v0.npy", np.ones((4, 4), dtype=np.float32))
    result = verify_scene_input(package)
    assert result["ok"] is False
    assert any("shape" in error for error in result["errors"])
