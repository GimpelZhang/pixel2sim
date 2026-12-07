"""Scoring: average IoU and the paper E.3 Framed IoU (scoring only)."""

from __future__ import annotations

import numpy as np


def iou(a: np.ndarray, b: np.ndarray) -> float:
    union = np.logical_or(a, b).sum()
    if union == 0:
        return 1.0
    return float(np.logical_and(a, b).sum()) / float(union)


def _downsample(mask: np.ndarray, size: int = 128) -> np.ndarray:
    from PIL import Image
    return np.asarray(Image.fromarray(mask.astype(np.uint8) * 255).resize(
        (size, size), Image.NEAREST)) > 127


def _warp(pred: np.ndarray, scale: float, tx: float, ty: float) -> np.ndarray:
    from scipy import ndimage
    h, w = pred.shape
    center = np.array([(h - 1) / 2.0, (w - 1) / 2.0])
    matrix = np.eye(2) / scale
    offset = center - (center + np.array([ty, tx])) / scale
    warped = ndimage.affine_transform(pred.astype(np.float32), matrix, offset,
                                      order=0, prefilter=False)
    return warped > 0.5


def _best_framed(pred: np.ndarray, target: np.ndarray) -> float:
    size = 128
    p = _downsample(pred, size)
    t = _downsample(target, size)
    base = iou(p, t)
    best = base
    # coarse grid then local refinement
    scales = np.arange(0.5, 2.01, 0.25)
    steps = 8
    shifts = np.linspace(-size / 4.0, size / 4.0, steps + 1)
    best_params = (1.0, 0.0, 0.0)
    for s in scales:
        for tx in shifts:
            for ty in shifts:
                value = iou(_warp(p, s, tx, ty), t)
                if value > best:
                    best = value
                    best_params = (float(s), float(tx), float(ty))
    s0, tx0, ty0 = best_params
    for s in np.linspace(max(0.5, s0 - 0.2), min(2.0, s0 + 0.2), 5):
        for tx in np.linspace(tx0 - size / 16.0, tx0 + size / 16.0, 5):
            for ty in np.linspace(ty0 - size / 16.0, ty0 + size / 16.0, 5):
                value = iou(_warp(p, s, tx, ty), t)
                if value > best:
                    best = value
    return max(base, best)


def framed_iou(pred_masks: list[np.ndarray], target_masks: list[np.ndarray]
               ) -> tuple[float, float]:
    """Return (Framed IoU = min over views, average IoU)."""
    framed = []
    plain = []
    for pred, target in zip(pred_masks, target_masks):
        plain.append(iou(pred, target))
        framed.append(_best_framed(pred, target))
    return min(framed) if framed else 0.0, float(np.mean(plain)) if plain else 0.0
