"""The benchmark render path restores the mask orientation after `_save_mask`."""

from __future__ import annotations

import numpy as np
from PIL import Image

from p2s.eval_benchmark.p2.render import _restore_mask_orientation


def test_restore_mask_orientation_flips_masks_and_parts(tmp_path):
    top = np.zeros((8, 6), dtype=np.uint8)
    top[:3, :] = 255
    bottom = np.flipud(top)
    mask_dir = tmp_path / "gt" / "mask"
    part_dir = tmp_path / "gt" / "mask_parts" / "body"
    mask_dir.mkdir(parents=True)
    part_dir.mkdir(parents=True)
    Image.fromarray(bottom).save(mask_dir / "front.png")
    Image.fromarray(bottom).save(part_dir / "front.png")

    _restore_mask_orientation(tmp_path)

    restored = np.asarray(Image.open(mask_dir / "front.png").convert("L"))
    restored_part = np.asarray(Image.open(part_dir / "front.png").convert("L"))
    assert np.array_equal(restored, top)
    assert np.array_equal(restored_part, top)
