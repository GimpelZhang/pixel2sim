"""Phase 6 P3: HomebrewedDB (BOP) validation scene adaptation tests."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[3]


def _load():
    path = ROOT / "tools" / "phase6" / "homebrewed_prepare.py"
    spec = importlib.util.spec_from_file_location("homebrewed_prepare", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _fake_scene(root: Path, scene: str) -> Path:
    directory = root / scene
    (directory / "rgb").mkdir(parents=True)
    (directory / "depth").mkdir()
    (directory / "mask").mkdir()
    gt = {}
    cam = {}
    for index, frame in enumerate(("000010", "000011", "000012")):
        image = Image.fromarray(np.full((16, 20, 3), 100 + index, dtype=np.uint8))
        Image.fromarray((np.ones((4, 4), dtype=np.uint8) * 20)).save(
            directory / "mask" / f"{int(frame):06d}_000000.png")
        image.save(directory / "rgb" / f"{int(frame):06d}.png")
        # Two objects moving with the camera; world poses registered consistently.
        rotation = np.eye(3).tolist()
        gt[frame] = [
            {"obj_id": 3, "cam_R_m2c": rotation,
             "cam_t_m2c": [0.0, 0.0, 1000.0 + index * 50.0]},
            {"obj_id": 7, "cam_R_m2c": rotation,
             "cam_t_m2c": [100.0, 0.0, 1000.0 + index * 50.0]},
        ]
        k = np.array([[20.0, 0.0, 10.0], [0.0, 20.0, 8.0], [0.0, 0.0, 1.0]])
        cam[frame] = {"cam_K": k.reshape(-1).tolist(), "depth_scale": 0.1}
    (directory / "scene_gt.json").write_text(json.dumps(gt), encoding="utf-8")
    (directory / "scene_camera.json").write_text(json.dumps(cam), encoding="utf-8")
    return directory


def test_list_and_adapt_homebrewed_scene(tmp_path):
    module = _load()
    val_root = tmp_path / "val"
    _fake_scene(val_root, "000001")
    rows = module.list_scenes(val_root)
    assert len(rows) == 1
    row = rows[0]
    assert row["scene"] == "000001"
    assert row["frames"] == 3
    assert row["unique_objects"] == 2
    assert row["poses_complete"] is True
    out = tmp_path / "adapted" / "000001"
    result = module.adapt_scene("000001", val_root, out, frames=3)
    assert result["views"] == 3
    assert result["max_registration_consistency_m"] < 1e-12
    cameras = json.loads((out / "cameras.json").read_text(encoding="utf-8"))
    assert len(cameras["views"]) == 3
    truth = json.loads((tmp_path / "adapted" / "000001_gt" / "truth.json")
                       .read_text(encoding="utf-8"))
    assert truth["objects"][0]["name"].startswith("hb_obj_")
    assert len(truth["views"]) == 3
    assert (out / "rgb" / "view00.png").exists()
