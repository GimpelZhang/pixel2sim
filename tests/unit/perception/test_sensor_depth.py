"""Phase 7 P2: sensor-depth channel preparation consistency."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image

from p2s.perception.sensor_depth import write_ycb_sensor_depth


def test_write_ycb_sensor_depth_channel(tmp_path: Path):
    scene = "000001"
    test_root = tmp_path / "test"
    raw = test_root / scene
    (raw / "depth").mkdir(parents=True)
    adapted = tmp_path / "adapted" / scene
    (adapted / "depth").mkdir(parents=True)
    frame = 12
    raw_depth = np.full((48, 64), 1500, dtype=np.int32)  # 1500 mm
    Image.fromarray(raw_depth.astype(np.uint16)).save(
        raw / "depth" / f"{frame:06d}.png")
    (raw / "scene_camera.json").write_text(json.dumps({
        str(frame): {"cam_depth_scale": 0.1, "depth_scale": 0.1}}),
        encoding="utf-8")
    cameras = {"resolution": [64, 48], "views": [
        {"name": "view00", "K": [[50, 0, 32], [0, 50, 24], [0, 0, 1]],
         "T_world_to_cam": np.eye(4).tolist(), "image_size": [64, 48],
         "source_frame": frame}]}
    (adapted / "cameras.json").write_text(json.dumps(cameras),
                                          encoding="utf-8")
    np.save(adapted / "depth" / "view00.npy",
            np.full((48, 64), 1.2, dtype=np.float32))
    meta = write_ycb_sensor_depth(scene, test_root, adapted)
    assert meta["sensor_depth"] is True
    assert meta["unit"] == "m"
    saved = np.load(adapted / "sensor_depth" / "view00.npy")
    assert saved.shape == (48, 64)
    # 1500 * 0.1 * 0.001 = 0.15 m
    assert np.allclose(saved, 0.15)
    # MoGe depth column unchanged
    assert np.allclose(np.load(adapted / "depth" / "view00.npy"), 1.2)
    assert meta["consistency"]["shape_matches_resolution_and_moge"] is True
