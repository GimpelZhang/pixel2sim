"""Phase 6 P2: desktop measurement (SAM-HQ + colour seed + prior) unit tests."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image

from p2s.measurement.desktop_measure import (measure_desktop_object,
                                             refine_desktop_masks)


def _object_dir(tmp_path: Path) -> Path:
    od = tmp_path / "obj"
    (od / "observations").mkdir(parents=True)
    (od / "evidence" / "depth").mkdir(parents=True)
    k = np.array([[100.0, 0.0, 32.0], [0.0, 100.0, 32.0], [0.0, 0.0, 1.0]])
    t = np.eye(4)
    cameras = {"resolution": [64, 64],
               "views": [{"name": "v0", "K": k.tolist(),
                          "T_world_to_cam": t.tolist(),
                          "image_size": [64, 64]}]}
    (od / "cameras.json").write_text(json.dumps(cameras), encoding="utf-8")
    (od / "object.json").write_text(json.dumps({
        "object_id": "obj", "category_name": "small can"}), encoding="utf-8")
    image = np.full((64, 64, 3), 120, dtype=np.uint8)
    image[22:42, 22:42] = (220, 40, 40)
    Image.fromarray(image).save(od / "observations" / "v0.png")
    depth = np.ones((64, 64), dtype=np.float32)
    depth[22:42, 22:42] = 0.8
    np.save(od / "evidence" / "depth" / "v0.npy", depth)
    return od


def test_refine_desktop_masks_uses_colour_seed(tmp_path):
    od = _object_dir(tmp_path)
    depth = {"v0": np.load(od / "evidence" / "depth" / "v0.npy")}
    sam = {"v0": np.zeros((64, 64), dtype=bool)}
    refined = refine_desktop_masks(od, sam, depth)
    assert refined["masks"]["v0"][30, 30]
    assert refined["diagnostics"]["v0"]["rule"] in (
        "color_seed_fill", "color_seed_small", "color_seed_repair")


def test_measure_desktop_object_writes_prior_constrained_facts(tmp_path):
    od = _object_dir(tmp_path)
    result = measure_desktop_object(od, use_samhq=False)
    assert result["facts"]["source"]["method"] == "desktop_samhq_color_seed_prior"
    assert (od / "facts.json").exists()
    size = result["bbox"]["size"]
    assert max(size) <= 0.30  # real 'can' prior extent cap
    assert result["facts"]["bbox"]["min"][2] >= 0.0
