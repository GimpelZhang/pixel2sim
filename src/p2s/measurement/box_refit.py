"""Phase 10 P1: point-cloud box refit (orientation-aware robust boxes).

Two deterministic refits built on the runtime evidence (RGB / mask / depth /
estimated cameras — all GT-free):

* ``refit_box_from_evidence`` — multi-view mask+depth backprojection with
  per-view robust box extraction and cross-view consensus clustering; returns
  a robust AABB (min/max/center/size) and diagnostics.  Views whose mask leaks
  background (implausible extent) are rejected; the dominant centre cluster
  (>=2 views) wins over single-view outliers.
* ``refit_free_probe`` — the two injected free probes (pure green box / pure
  blue cylinder) are re-measured from colour components in the 16 runtime RGB
  views; connected components are filtered by extent and clustered across
  views, with a separation consistency check between the box and cylinder
  clusters and a fallback to the existing facts box when the colour evidence
  is ambiguous.

Optionally clips the box with ``fixture_priors.constrain_box`` (size priors).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

from p2s.measurement.carving import backproject_view
from p2s.measurement.fixture_priors import constrain_box, load_fixture_priors

MAX_PLAUSIBLE_EXTENT_M = 3.5
MAX_FREE_EXTENT_M = 0.30
MIN_POINTS = 10


def _robust_bbox(points: np.ndarray, *, lo_pct: float = 2.0,
                 hi_pct: float = 98.0) -> dict[str, Any]:
    lo = np.percentile(points, lo_pct, axis=0)
    hi = np.percentile(points, hi_pct, axis=0)
    return {"min": lo.tolist(), "max": hi.tolist(),
            "center": ((lo + hi) / 2.0).tolist(),
            "size": (hi - lo).tolist()}


def _load_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _load_array(path: Path) -> np.ndarray | None:
    if not path.exists():
        return None
    try:
        return np.load(path)
    except (OSError, ValueError):
        return None


def _view_maps(cameras: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    return {str(v["name"]): v for v in cameras.get("views") or []}


def _cluster_centres(items: Sequence[tuple[str, np.ndarray, dict[str, Any], int]],
                     radius: float) -> list[dict[str, Any]]:
    """Cluster per-view box candidates by centre proximity.

    Items are ``(view_name, center, box, support_pixels)``.  At most one
    candidate per view is kept in a cluster (largest pixel support), so
    duplicate components in one view cannot outvote real cross-view consensus.
    """
    remaining = list(range(len(items)))
    clusters: list[dict[str, Any]] = []
    while remaining:
        seed = items[remaining[0]][1]
        group = [i for i in remaining
                 if float(np.linalg.norm(items[i][1] - seed)) <= radius]
        remaining = [i for i in remaining if i not in group]
        by_view: dict[str, int] = {}
        for i in group:
            view = items[i][0]
            if view not in by_view or items[i][3] > items[by_view[view]][3]:
                by_view[view] = i
        chosen = list(by_view.values())
        centres = np.stack([items[i][1] for i in chosen])
        sizes = np.stack([np.asarray(items[i][2]["size"], dtype=float)
                          for i in chosen])
        clusters.append({
            "views": [items[i][0] for i in chosen],
            "n_views": len(chosen),
            "center": np.median(centres, axis=0).tolist(),
            "size": np.median(sizes, axis=0).tolist(),
        })
    clusters.sort(key=lambda c: (-c["n_views"],
                                 -float(np.mean(c["size"])),
                                 float(np.max(c["size"]))))
    return clusters


def refit_box_from_evidence(object_dir: str | Path, *,
                            cameras_path: str | Path | None = None,
                            evidence_dir: str | Path | None = None,
                            cluster_radius_m: float = 0.25,
                            apply_prior: bool = True,
                            priors: Mapping[str, Any] | None = None
                            ) -> dict[str, Any] | None:
    """Multi-view mask+depth robust box refit for one object."""
    object_dir = Path(object_dir)
    evidence_dir = Path(evidence_dir) if evidence_dir else object_dir / "evidence"
    cameras_file = (Path(cameras_path) if cameras_path
                    else object_dir / "cameras.json")
    cameras = _load_json(cameras_file)
    if not cameras:
        return None
    views = _view_maps(cameras)
    mask_dir = evidence_dir / "mask"
    depth_dir = evidence_dir / "depth"
    items: list[tuple[str, np.ndarray, dict[str, Any], int]] = []
    for name, view in sorted(views.items()):
        mask = _load_array(mask_dir / f"{name}.npy")
        depth = _load_array(depth_dir / f"{name}.npy")
        if mask is None or depth is None:
            continue
        mask = np.asarray(mask, dtype=bool)
        if mask.shape != np.asarray(depth).shape:
            continue
        pts = backproject_view(mask, depth, view)
        if len(pts) < MIN_POINTS:
            continue
        box = _robust_bbox(pts)
        if max(box["size"]) > MAX_PLAUSIBLE_EXTENT_M:
            continue
        items.append((name, np.asarray(box["center"], dtype=float), box,
                      int(len(pts))))
    if not items:
        return None
    clusters = _cluster_centres(items, cluster_radius_m)
    best = clusters[0]
    center = np.asarray(best["center"], dtype=float)
    size = np.asarray(best["size"], dtype=float)
    lo, hi = center - size / 2.0, center + size / 2.0
    result: dict[str, Any] = {
        "bbox": {"min": lo.tolist(), "max": hi.tolist(),
                 "center": center.tolist(), "size": size.tolist()},
        "views_used": best["views"],
        "n_views": best["n_views"],
        "n_candidate_views": len(items),
        "n_clusters": len(clusters),
        "method": "evidence_multiview_consensus",
    }
    if apply_prior:
        facts = _load_json(object_dir / "facts.json")
        object_json = _load_json(object_dir / "object.json")
        category = (object_json.get("category_name")
                    or facts.get("category") or "")
        priors = priors if priors is not None else load_fixture_priors()
        constrained = constrain_box(category, result["bbox"], priors=priors)
        result["prior"] = {
            "category": category,
            "matched": bool((constrained.get("prior") or {}).get("matched")),
            "clipped": bool(constrained.get("clipped")),
            "untrusted": bool(constrained.get("untrusted")),
        }
        result["bbox"] = constrained["bbox"]
        result["center_before_prior"] = center.tolist()
    return result


def _color_view_components(image: np.ndarray, depth: np.ndarray,
                           view: Mapping[str, Any], seed: tuple[float, float, float],
                           *, max_extent_m: float = MAX_FREE_EXTENT_M,
                           min_px: int = 15) -> list[dict[str, Any]]:
    from scipy import ndimage

    from p2s.measurement.color_seed import color_mask

    mask = color_mask(image, seed)
    labels, count = ndimage.label(mask)
    out: list[dict[str, Any]] = []
    for label in range(1, count + 1):
        component = labels == label
        if int(component.sum()) < min_px:
            continue
        pts = backproject_view(component, depth, view)
        if len(pts) < min_px:
            continue
        box = _robust_bbox(pts)
        if max(box["size"]) > max_extent_m:
            continue
        out.append({"box": box, "pixels": int(component.sum())})
    return out


def refit_free_probe(cameras: Mapping[str, Any], rgb_dir: str | Path,
                     depth_dir: str | Path,
                     category: str | None, object_id: str,
                     *, radius_m: float = 0.18) -> dict[str, Any] | None:
    """Colour-component multi-view refit for a synthetic free probe."""
    from PIL import Image

    from p2s.measurement.color_seed import free_object_color

    seed = free_object_color(category, object_id)
    if seed is None:
        return None
    rgb_dir, depth_dir = Path(rgb_dir), Path(depth_dir)
    views = _view_maps(cameras)
    candidates: list[tuple[str, np.ndarray, dict[str, Any], int]] = []
    for name, view in sorted(views.items()):
        rgb_path = rgb_dir / f"{name}.png"
        depth_path = depth_dir / f"{name}.npy"
        if not rgb_path.exists() or not depth_path.exists():
            continue
        with Image.open(rgb_path) as image:
            rgb = np.asarray(image.convert("RGB"), dtype=np.float32) / 255.0
        depth = np.load(depth_path)
        for comp in _color_view_components(rgb, depth, view, seed):
            candidates.append((name, np.asarray(comp["box"]["center"], dtype=float),
                               comp["box"], int(comp["pixels"])))
    if not candidates:
        return None
    clusters = _cluster_centres(candidates, radius_m)
    best = clusters[0]
    return {
        "object_id": object_id,
        "category": category,
        "cluster": best,
        "clusters": clusters[:5],
        "method": "color_seed_component_consensus",
    }


def free_pair_consistent(box_cluster: Mapping[str, Any] | None,
                         cyl_cluster: Mapping[str, Any] | None,
                         low_m: float = 0.20, high_m: float = 1.00) -> bool:
    if not box_cluster or not cyl_cluster:
        return False
    distance = float(np.linalg.norm(
        np.asarray(box_cluster["center"], dtype=float)
        - np.asarray(cyl_cluster["center"], dtype=float)))
    return low_m <= distance <= high_m
