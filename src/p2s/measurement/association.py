"""Multi-view instance measurement association (new in Phase 3, P3 (1)).

The Phase 2 front end segments each view independently, so a mask in one view may
belong to a different instance than the mask in another.  Before carving an
object box it is therefore necessary to decide which views actually observe the
same instance.  This module does that with pure geometry:

  1. pick a reference view (most valid masked depth points, optionally score
     weighted by SAM 3 confidence);
  2. back-project its masked depth to a robust (percentile) world box;
  3. project that box into every other view and compare the projection with the
     view's mask (IoU); a view is trusted only if the IoU is high enough and it
     carries enough valid masked depth points;
  4. carve the box from the trusted views only.

It reuses the OpenCV camera convention of :mod:`p2s.measurement.carving`
(``K``, ``T_world_to_cam``, ``backproject_view``) and never raises for ordinary
data problems: an association that cannot be established is reported as
``{"trusted": False, "reason": ...}``.
"""

from __future__ import annotations

import itertools
from typing import Any, Mapping, Sequence

import numpy as np
from scipy import ndimage

from p2s.measurement.carving import (
    DEFAULT_VOXEL_M,
    _view_lookup,
    backproject_view,
)

DEFAULT_REFERENCE_MIN_POINTS = 30
DEFAULT_MIN_IOU = 0.5
DEFAULT_MIN_POINTS = 30
DEFAULT_LOW_PERCENTILE = 5.0
DEFAULT_HIGH_PERCENTILE = 95.0
DEFAULT_DILATE_PX = 4

SOURCE = {"kind": "observed", "method": "multi_view_instance_association"}


def _valid_pixel_count(mask: Any, depth: Any) -> int:
    """Number of pixels with a mask, a finite depth and a positive depth."""
    if mask is None or depth is None:
        return 0
    mask = np.asarray(mask, dtype=bool)
    depth = np.asarray(depth, dtype=np.float64)
    if mask.ndim != 2 or depth.shape != mask.shape:
        return 0
    return int(np.count_nonzero(mask & np.isfinite(depth) & (depth > 1e-6)))


def _points_or_empty(mask: Any, depth: Any, view: Mapping[str, Any]) -> np.ndarray:
    """Back-project a view, returning no points instead of raising."""
    try:
        if mask is None or depth is None:
            return np.zeros((0, 3), dtype=np.float64)
        return backproject_view(np.asarray(mask, dtype=bool),
                                np.asarray(depth, dtype=np.float64), view)
    except (KeyError, TypeError, ValueError):
        return np.zeros((0, 3), dtype=np.float64)


def _score(scores: Mapping[str, Any], name: str) -> float:
    try:
        return float(scores.get(name, float("-inf")))
    except (TypeError, ValueError):
        return float("-inf")


def _choose_reference(names: Sequence[str], counts: Mapping[str, int],
                      scores: Mapping[str, Any] | None) -> str | None:
    """Deterministic reference selection shared by the public helpers."""
    candidates = [name for name in names if counts.get(name, 0) > 0]
    if not candidates:
        return None
    if scores is None:
        return min(candidates, key=lambda name: (-counts.get(name, 0), name))
    enough = [name for name in candidates
              if counts.get(name, 0) >= DEFAULT_REFERENCE_MIN_POINTS]
    pool = enough or candidates
    # Highest confidence first; ties fall back to the view name.
    return min(pool, key=lambda name: (-_score(scores, name), name))


def pick_reference_view(masks: Mapping[str, np.ndarray],
                        depths: Mapping[str, np.ndarray], *,
                        scores: Mapping[str, Any] | None = None) -> str | None:
    """Choose the view that should anchor the association.

    The view with the most valid masked depth points wins.  When ``scores`` are
    given (for example SAM 3 confidence), the highest score among views with at
    least :data:`DEFAULT_REFERENCE_MIN_POINTS` valid points is preferred instead.
    Ties are resolved by view name.  Returns ``None`` when no view has points.
    """
    names = sorted(set(masks) | set(depths))
    counts = {name: _valid_pixel_count(masks.get(name), depths.get(name))
              for name in names}
    return _choose_reference(names, counts, scores)


def box_from_points(points: np.ndarray, *, low: float = DEFAULT_LOW_PERCENTILE,
                    high: float = DEFAULT_HIGH_PERCENTILE) -> dict[str, Any]:
    """Robust axis-aligned world box from points.

    The reported ``min``/``max`` are per-axis ``low``/``high`` percentiles, so a
    few depth outliers do not inflate the box.  ``raw_min``/``raw_max`` keep the
    tight extents for diagnosis.  Raises ``ValueError`` on empty/invalid input.
    """
    pts = np.asarray(points, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1] != 3:
        raise ValueError(f"points must be (N, 3), got {pts.shape}")
    pts = pts[np.isfinite(pts).all(axis=1)]
    if len(pts) == 0:
        raise ValueError("no finite points to bound")
    if not 0.0 <= low < high <= 100.0:
        raise ValueError(f"percentiles must satisfy 0 <= low < high <= 100, "
                         f"got {low!r}/{high!r}")
    lo = np.percentile(pts, low, axis=0)
    hi = np.percentile(pts, high, axis=0)
    raw_lo = pts.min(axis=0)
    raw_hi = pts.max(axis=0)
    return {
        "min": lo.tolist(),
        "max": hi.tolist(),
        "size": (hi - lo).tolist(),
        "center": ((lo + hi) / 2.0).tolist(),
        "raw_min": raw_lo.tolist(),
        "raw_max": raw_hi.tolist(),
        "raw_size": (raw_hi - raw_lo).tolist(),
        "percentiles": [float(low), float(high)],
        "n_points": int(len(pts)),
    }


def project_box_to_view(box_min: Sequence[float], box_max: Sequence[float],
                        view: Mapping[str, Any]) -> dict[str, Any]:
    """Project the 8 corners of a world box into a view.

    Returns ``{"valid", "bbox", "raw_bbox", "n_in_front", "n_corners",
    "image_size"}``.  ``valid`` is true when at least one corner is in front of
    the camera.  ``bbox`` is ``[x0, y0, x1, y1]`` clipped to the image (or
    ``None`` when no in-front corner falls inside it).
    """
    lo = np.asarray(box_min, dtype=np.float64).reshape(3)
    hi = np.asarray(box_max, dtype=np.float64).reshape(3)
    lo, hi = np.minimum(lo, hi), np.maximum(lo, hi)
    corners = np.asarray(list(itertools.product(*zip(lo.tolist(), hi.tolist()))),
                         dtype=np.float64)
    k = np.asarray(view["K"], dtype=np.float64)
    t = np.asarray(view["T_world_to_cam"], dtype=np.float64)
    cam = corners @ t[:3, :3].T + t[:3, 3]
    z = cam[:, 2]
    front = z > 1e-6
    n_in_front = int(np.count_nonzero(front))
    size = view.get("image_size")
    image_size = [float(v) for v in size] if size is not None else None
    out: dict[str, Any] = {"valid": n_in_front > 0, "bbox": None, "raw_bbox": None,
                           "n_in_front": n_in_front, "n_corners": len(corners),
                           "image_size": image_size}
    if n_in_front == 0:
        return out
    cam = cam[front]
    u = k[0, 0] * cam[:, 0] / cam[:, 2] + k[0, 2]
    v = k[1, 1] * cam[:, 1] / cam[:, 2] + k[1, 2]
    raw = [float(u.min()), float(v.min()), float(u.max()), float(v.max())]
    out["raw_bbox"] = raw
    if image_size is None:
        out["bbox"] = raw
        return out
    width, height = image_size
    if raw[2] < 0 or raw[0] > width - 1 or raw[3] < 0 or raw[1] > height - 1:
        return out
    out["bbox"] = [float(np.clip(raw[0], 0.0, width - 1)),
                   float(np.clip(raw[1], 0.0, height - 1)),
                   float(np.clip(raw[2], 0.0, width - 1)),
                   float(np.clip(raw[3], 0.0, height - 1))]
    return out


def mask_bbox_iou(mask: np.ndarray, box_2d: Sequence[float] | None, *,
                  dilate_px: int = DEFAULT_DILATE_PX) -> float:
    """IoU between a view mask and a projected box treated as a filled rectangle.

    The rectangle is optionally dilated by ``dilate_px`` pixels so that small
    projection/segmentation offsets do not dominate; pass ``dilate_px=0`` for
    the undilated comparison.  Returns ``0.0`` for a missing/empty box.
    """
    if box_2d is None:
        return 0.0
    mask = np.asarray(mask, dtype=bool)
    if mask.ndim != 2:
        return 0.0
    try:
        x0, y0, x1, y1 = (float(v) for v in box_2d)
    except (TypeError, ValueError):
        return 0.0
    if not np.isfinite([x0, y0, x1, y1]).all():
        return 0.0
    x0, x1 = min(x0, x1), max(x0, x1)
    y0, y1 = min(y0, y1), max(y0, y1)
    height, width = mask.shape
    if x1 < 0 or y1 < 0 or x0 > width - 1 or y0 > height - 1:
        return 0.0
    ix0 = int(np.clip(np.floor(x0), 0, width - 1))
    ix1 = int(np.clip(np.ceil(x1), 0, width - 1))
    iy0 = int(np.clip(np.floor(y0), 0, height - 1))
    iy1 = int(np.clip(np.ceil(y1), 0, height - 1))
    if ix1 < ix0 or iy1 < iy0:
        return 0.0
    box = np.zeros_like(mask, dtype=bool)
    box[iy0:iy1 + 1, ix0:ix1 + 1] = True
    radius = max(0, int(dilate_px))
    if radius:
        box = ndimage.binary_dilation(box, iterations=radius)
    intersection = np.count_nonzero(mask & box)
    union = np.count_nonzero(mask | box)
    return float(intersection / union) if union else 0.0


def _untrusted(reason: str, *, reference_view: str | None = None,
               trusted_views: Sequence[str] = (),
               untrusted_views: Sequence[str] = (),
               per_view: Mapping[str, Any] | None = None,
               coarse_box: Mapping[str, Any] | None = None) -> dict[str, Any]:
    return {
        "trusted": False,
        "reason": reason,
        "reference_view": reference_view,
        "trusted_views": list(trusted_views),
        "untrusted_views": list(untrusted_views),
        "per_view": dict(per_view or {}),
        "box": None,
        "coarse_box": dict(coarse_box) if coarse_box is not None else None,
        "source": dict(SOURCE),
    }


def associate_measure(masks: Mapping[str, np.ndarray],
                      depths: Mapping[str, np.ndarray],
                      cameras: Mapping[str, Any] | Sequence[Mapping[str, Any]], *,
                      scores: Mapping[str, Any] | None = None,
                      min_iou: float = DEFAULT_MIN_IOU,
                      min_points: int = DEFAULT_MIN_POINTS,
                      low: float = DEFAULT_LOW_PERCENTILE,
                      high: float = DEFAULT_HIGH_PERCENTILE,
                      dilate_px: int = DEFAULT_DILATE_PX) -> dict[str, Any]:
    """Associate per-view instance masks and carve the trusted views.

    ``masks``/``depths`` are keyed by view name; ``cameras`` is either the
    evidence ``cameras.json`` mapping (``{"views": [...]}``) or the view list.
    A view is trusted when it is the reference or when its mask IoU with the
    projected coarse box is at least ``min_iou`` and it has at least
    ``min_points`` valid masked depth points.  Fewer than two trusted views
    (reference included) yields ``{"trusted": False, "reason": ...}`` and no
    carving.  The returned dict is JSON-serializable.
    """
    try:
        lookup = _view_lookup(cameras)
    except (KeyError, TypeError, ValueError) as exc:
        return _untrusted(f"invalid cameras: {type(exc).__name__}: {exc}")

    names = sorted(lookup)
    counts = {name: _valid_pixel_count(masks.get(name), depths.get(name))
              for name in names}
    reference = _choose_reference(names, counts, scores)
    if reference is None:
        return _untrusted("no view has valid masked depth points",
                          untrusted_views=names)

    reference_points = _points_or_empty(masks.get(reference),
                                       depths.get(reference), lookup[reference])
    try:
        coarse_box = box_from_points(reference_points, low=low, high=high)
    except ValueError as exc:
        return _untrusted(f"reference view {reference!r} has no usable points: {exc}",
                          reference_view=reference, untrusted_views=names)

    box_min = coarse_box["min"]
    box_max = coarse_box["max"]
    per_view: dict[str, dict[str, Any]] = {}
    for name in names:
        projection = project_box_to_view(box_min, box_max, lookup[name])
        iou = mask_bbox_iou(masks.get(name), projection["bbox"],
                           dilate_px=dilate_px)
        points = int(counts.get(name, 0))
        if name == reference:
            # The reference anchors the box; it only has to carry enough
            # evidence.  Its IoU is recorded for diagnosis.
            trusted = points > 0 and points >= min_points
        else:
            trusted = (bool(projection["valid"]) and points > 0
                       and points >= min_points and iou >= min_iou)
        per_view[name] = {"iou": iou, "points": points, "trusted": bool(trusted)}

    trusted_views = sorted(name for name, stats in per_view.items() if stats["trusted"])
    untrusted_views = sorted(name for name, stats in per_view.items()
                             if not stats["trusted"])
    if len(trusted_views) < 2:
        return _untrusted(
            f"only {len(trusted_views)} trusted view(s); at least 2 required",
            reference_view=reference, trusted_views=trusted_views,
            untrusted_views=untrusted_views, per_view=per_view,
            coarse_box=coarse_box)

    trusted_masks = {name: masks[name] for name in trusted_views if name in masks}
    trusted_depths = {name: depths[name] for name in trusted_views if name in depths}
    trusted_cameras = {"views": [lookup[name] for name in trusted_views]}
    try:
        carved = carve_bbox(trusted_masks, trusted_depths, trusted_cameras,
                            voxel_m=DEFAULT_VOXEL_M, min_support=2)
    except (KeyError, TypeError, ValueError) as exc:
        return _untrusted(f"carving failed: {type(exc).__name__}: {exc}",
                          reference_view=reference, trusted_views=trusted_views,
                          untrusted_views=untrusted_views, per_view=per_view,
                          coarse_box=coarse_box)

    return {
        "trusted": True,
        "reference_view": reference,
        "trusted_views": trusted_views,
        "untrusted_views": untrusted_views,
        "per_view": per_view,
        "box": carved["bbox"],
        "coarse_box": coarse_box,
        "carving": carved,
        "source": dict(SOURCE),
    }


# Imported late to keep the module namespace flat without a cycle at import time.
from p2s.measurement.carving import carve_bbox  # noqa: E402  (re-exported helper)
