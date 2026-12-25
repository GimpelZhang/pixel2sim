"""Phase 12 P1: multi-view scale consistency refit.

Deterministic, zero model calls, GT-free.  Re-derives a per-object evidence box
from the runtime mask/depth views of the Phase 9/10/11 runs and asks two
GT-free questions:

1. **scale consistency** — do the per-view boxes of the dominant view cluster
   agree on the object size?  ``scale_consistent`` is true when every cluster
   view's size is within ``size_tolerance_fraction`` of the weighted-median
   consensus size; the consensus size is the weighted median per axis
   (uncertainty-weighted, reusing ``precision._weighted_percentile``).
2. **centre consensus** — the weighted-median centre of the same views, plus
   the union-envelope centre from ``precision._union_box``; their agreement is
   ``union_median_agreement_m``.

The returned ``scale_ratio`` is ``consensus_size / current_fact_size`` per
axis (diagnostic; the unit/dimensionless scaling relation).  The Phase 12 P1
runner adopts the consensus centre/size only when the multi-view evidence is
consistent (see ``tools/phase12/run_prior_scale.py``).
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

from p2s.measurement.precision import (
    CLUSTER_RADIUS_M,
    DEFAULT_DEPTH_TOL_M,
    _cluster_views,
    _union_box,
    _weighted_percentile,
    filtered_view_cloud,
)

DEFAULT_SIZE_TOLERANCE_FRACTION = 0.25


def _load_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def view_scale_consensus(items: Sequence[dict[str, Any]],
                         cluster: Mapping[str, Any]
                         ) -> dict[str, Any]:
    """Weighted-median per-view centre and size for a view cluster."""
    chosen = list(cluster.get("views") or [])
    if not chosen:
        return {}
    centres = np.stack([np.asarray(items[i]["box"]["center"], dtype=float)
                        for i in chosen])
    sizes = np.stack([np.asarray(items[i]["box"]["size"], dtype=float)
                      for i in chosen])
    w = np.asarray([float(items[i]["weight"]) for i in chosen], dtype=float)
    w = w / max(float(w.sum()), 1e-12)
    centre = np.asarray([_weighted_percentile(centres[:, a], w, 50.0)
                         for a in range(3)], dtype=float)
    size = np.asarray([_weighted_percentile(sizes[:, a], w, 50.0)
                       for a in range(3)], dtype=float)
    rel_dev = np.linalg.norm(sizes - size, axis=1) / max(
        float(np.linalg.norm(size)), 1e-9)
    return {
        "view_names": [items[i].get("view") for i in chosen],
        "n_views": len(chosen),
        "weights": w.tolist(),
        "center": centre.tolist(),
        "size": size.tolist(),
        "center_dispersion_m": float(
            np.linalg.norm(centres - centre, axis=1).mean()),
        "size_dispersion_m": float(
            np.linalg.norm(sizes - size, axis=1).mean()),
        "size_relative_deviation_max": float(rel_dev.max()),
        "size_consistent": bool(rel_dev.max() <= DEFAULT_SIZE_TOLERANCE_FRACTION),
    }


def refit_object_scale(object_dir: str | Path, *,
                       cluster_radius_m: float = CLUSTER_RADIUS_M,
                       depth_tol_m: float = DEFAULT_DEPTH_TOL_M,
                       reference_center: Sequence[float] | None = None,
                       size_tolerance_fraction: float = DEFAULT_SIZE_TOLERANCE_FRACTION
                       ) -> dict[str, Any] | None:
    """Multi-view evidence scale/centre consensus for one object."""
    object_dir = Path(object_dir)
    cameras = _load_json(object_dir / "cameras.json")
    if not cameras:
        return None
    facts = _load_json(object_dir / "facts.json")
    current = facts.get("bbox") or {}
    if reference_center is None and current.get("center") is not None:
        reference_center = current["center"]
    views = {str(v["name"]): v for v in cameras.get("views") or []}
    items: list[dict[str, Any]] = []
    for name, view in sorted(views.items()):
        mask_path = object_dir / "evidence" / "mask" / f"{name}.npy"
        depth_path = object_dir / "evidence" / "depth" / f"{name}.npy"
        if not mask_path.exists() or not depth_path.exists():
            continue
        try:
            mask = np.asarray(np.load(mask_path), dtype=bool)
            depth = np.asarray(np.load(depth_path), dtype=float)
        except (OSError, ValueError):
            continue
        if mask.shape != depth.shape:
            continue
        cloud = filtered_view_cloud(mask, depth, view, depth_tol_m=depth_tol_m)
        if cloud is not None:
            cloud["view"] = name
            items.append(cloud)
    if not items:
        return None
    clusters = _cluster_views(items, cluster_radius_m,
                              reference_center=reference_center)
    if not clusters:
        return None
    cluster = clusters[0]
    consensus = view_scale_consensus(items, cluster)
    try:
        union = _union_box(items, cluster)
    except ValueError:
        union = None
    current_size = np.asarray(current.get("size") or [1.0, 1.0, 1.0], dtype=float)
    consensus_size = np.asarray(consensus.get("size") or current_size, dtype=float)
    ratio = consensus_size / np.maximum(current_size, 1e-9)
    agreement = None
    if union is not None:
        agreement = float(np.linalg.norm(
            np.asarray(union["center"], dtype=float)
            - np.asarray(consensus["center"], dtype=float)))
    rel_dev = consensus.get("size_relative_deviation_max", 1.0)
    return {
        "object_id": object_dir.name,
        "category": facts.get("category"),
        "method": "phase12_scale_refit_multiview_consensus",
        "n_candidate_views": len(items),
        "n_clusters": len(clusters),
        "n_cluster_views": int(consensus.get("n_views", 0)),
        "views_used": consensus.get("view_names"),
        "consensus_center": consensus.get("center"),
        "consensus_size": consensus.get("size"),
        "union_box": union,
        "union_median_agreement_m": agreement,
        "center_dispersion_m": consensus.get("center_dispersion_m"),
        "size_dispersion_m": consensus.get("size_dispersion_m"),
        "size_relative_deviation_max": rel_dev,
        "size_consistent": bool(rel_dev <= size_tolerance_fraction),
        "scale_ratio_to_current": ratio.tolist(),
        "current_center": current.get("center"),
        "current_size": current.get("size"),
        "model_calls": 0,
    }
