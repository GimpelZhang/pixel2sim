"""Phase 11 P1: measurement precision refinement (cross-view robust boxes).

GT-free, deterministic (zero model calls).  Built on runtime evidence only
(RGB/mask/depth + estimated cameras + category priors; GT is never read):

1. ``filtered_view_cloud`` - per-view mask+depth backprojection with:
   * cross-view-aware depth consistency filtering (isolated depth pixels whose
     deviation from the local 3x3 median exceeds the tolerance are removed);
   * robust 2-98 percentile per-view box + plausibility rejection (>3.5 m);
   * per-view confidence weight combining valid pixel support and residual
     noise (capped so a few dense views cannot dominate the consensus).
2. ``uncertainty_weighted_box`` - per-view boxes clustered by centre
   (radius 0.25 m, distinct views only).  Each cluster produces hypotheses:
   * ``union``  - weighted 2-98 percentile over the points of the cluster's
     views (each view contributes equal total weight; cross-view envelope);
   * ``median`` - weighted median of per-view box centre/size (P10 style);
   both constrained by the category prior (``fixture_priors.constrain_box``).
   The hypothesis with the best support (weighted views, prior agreement, and
   box plausibility) wins; for flat/occluded objects the top hypotheses are
   retained in ``hypotheses`` (multi-hypothesis retention, no forced single
   clipped box).
3. ``refit_object_precise`` - end-to-end per-object refit returning the
   selected bbox, uncertainty diagnostics and all retained hypotheses.

The runner (``tools/phase11/run_precision_fix.py``) applies selected refits to
a copy of the frozen Phase 10 P1 run, preserving existing free-probe refits
and shifting facts/pose by the measured-centre delta (the fit's beneficial
assembly direction is preserved; no blanket assembly closure).
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

MIN_POINTS = 10
MAX_PLAUSIBLE_EXTENT_M = 3.5
CLUSTER_RADIUS_M = 0.25
DEFAULT_DEPTH_TOL_M = 0.05
MAX_VIEW_WEIGHT_POINTS = 20000.0


def _load_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _weighted_percentile(values: np.ndarray, weights: np.ndarray,
                         q: float) -> float:
    order = np.argsort(values)
    v = np.asarray(values, dtype=float)[order]
    w = np.asarray(weights, dtype=float)[order]
    total = float(w.sum())
    if total <= 0:
        return float(np.percentile(v, q))
    cum = np.cumsum(w) / total
    return float(np.interp(q / 100.0, cum, v))


def filtered_view_cloud(mask: np.ndarray, depth: np.ndarray,
                        view: Mapping[str, Any], *,
                        depth_tol_m: float = DEFAULT_DEPTH_TOL_M,
                        lo_pct: float = 2.0, hi_pct: float = 98.0
                        ) -> dict[str, Any] | None:
    """Backproject one view's mask and apply depth-consistency + robust box.

    Returns ``{"points", "box", "weight", ...}`` or ``None`` when the view is
    empty/implausible.
    """
    from scipy.ndimage import median_filter

    from p2s.measurement.carving import backproject_view

    mask = np.asarray(mask, dtype=bool)
    depth = np.asarray(depth, dtype=float)
    finite = np.isfinite(depth) & (depth > 1e-6)
    valid = mask & finite
    n_valid = int(valid.sum())
    if n_valid < MIN_POINTS:
        return None
    # cross-view-aware depth consistency: remove isolated depth spikes
    d_med = median_filter(np.where(finite, depth, 0.0), size=3)
    resid = np.abs(depth - d_med)
    consistent = valid & (resid <= max(0.5 * float(depth_tol_m), 3.0 * float(
        np.median(np.abs(depth[valid] - d_med[valid])))) + 1e-9)
    if int(consistent.sum()) < MIN_POINTS:
        consistent = valid
    keep_mask = consistent
    pts = backproject_view(keep_mask, depth, view)
    if len(pts) < MIN_POINTS:
        return None
    lo = np.percentile(pts, lo_pct, axis=0)
    hi = np.percentile(pts, hi_pct, axis=0)
    size = hi - lo
    if float(np.max(size)) > MAX_PLAUSIBLE_EXTENT_M:
        return None
    residual_med = float(np.median(resid[consistent]))
    # confidence weight: support saturates, penalised by depth/residual noise
    support = min(float(n_valid), MAX_VIEW_WEIGHT_POINTS)
    # bounded per-view confidence: every view stays in [0.5, 1.0] so a dense
    # close-up cannot outvote several consistent views
    weight = (0.5 + 0.5 * math.sqrt(support / MAX_VIEW_WEIGHT_POINTS))
    weight *= float(consistent.sum()) / max(n_valid, 1)
    weight /= (1.0 + 10.0 * residual_med)
    return {
        "points": pts,
        "box": {"min": lo.tolist(), "max": hi.tolist(),
                "center": ((lo + hi) / 2.0).tolist(),
                "size": size.tolist()},
        "n_pixels": n_valid,
        "n_consistent": int(consistent.sum()),
        "depth_residual_median_m": residual_med,
        "weight": float(max(weight, 1e-6)),
    }


def _cluster_views(items: Sequence[dict[str, Any]],
                   radius: float = CLUSTER_RADIUS_M,
                   reference_center: Sequence[float] | None = None
                   ) -> list[dict[str, Any]]:
    """Cluster per-view boxes by centre; distinct views only, weighted."""
    remaining = list(range(len(items)))
    clusters: list[dict[str, Any]] = []
    while remaining:
        seed = np.asarray(items[remaining[0]]["box"]["center"], dtype=float)
        group = [i for i in remaining
                 if float(np.linalg.norm(
                     np.asarray(items[i]["box"]["center"], dtype=float) - seed))
                 <= radius]
        remaining = [i for i in remaining if i not in group]
        chosen = list(group)
        weight_sum = float(sum(items[i]["weight"] for i in chosen))
        centres = np.stack([np.asarray(items[i]["box"]["center"], dtype=float)
                            for i in chosen])
        sizes = np.stack([np.asarray(items[i]["box"]["size"], dtype=float)
                          for i in chosen])
        w = np.asarray([items[i]["weight"] for i in chosen], dtype=float)
        w = w / max(w.sum(), 1e-12)
        med_center = (centres * w[:, None]).sum(axis=0)
        med_size = np.asarray([_weighted_percentile(sizes[:, a], w, 50.0)
                               for a in range(3)], dtype=float)
        clusters.append({
            "views": chosen,
            "view_names": [items[i]["view"] for i in chosen],
            "n_views": len(chosen),
            "weight_sum": weight_sum,
            "median_center": med_center.tolist(),
            "median_size": med_size.tolist(),
            "center_dispersion_m": float(
                np.linalg.norm(centres - med_center, axis=1).mean()),
            "size_dispersion_m": float(
                np.linalg.norm(sizes - med_size, axis=1).mean()),
        })
    if reference_center is not None:
        ref = np.asarray(reference_center, dtype=float)
        for c in clusters:
            c["reference_distance_m"] = float(
                np.linalg.norm(np.asarray(c["median_center"], dtype=float) - ref))
        # more consistent views win; on ties stay close to the existing
        # measurement box (continuity prior, no GT) before preferring size
        clusters.sort(key=lambda c: (-c["n_views"], c["reference_distance_m"],
                                     -c["weight_sum"],
                                     -float(np.mean(c["median_size"]))))
    else:
        clusters.sort(key=lambda c: (-c["n_views"], -c["weight_sum"],
                                     -float(np.mean(c["median_size"]))))
    return clusters


def _union_box(items: Sequence[dict[str, Any]],
               cluster: Mapping[str, Any]) -> dict[str, Any]:
    """Weighted 2-98 percentile over the cluster views' points.

    Each view contributes equal total weight (its points are normalised), so a
    dense close-up view does not swamp the cross-view envelope.
    """
    chunks = []
    weights = []
    for idx in cluster["views"]:
        pts = items[idx]["points"]
        if len(pts) == 0:
            continue
        chunks.append(pts)
        w = float(items[idx]["weight"])
        weights.append(np.full(len(pts), w / len(pts), dtype=float))
    if not chunks:
        raise ValueError("empty cluster")
    points = np.concatenate(chunks, axis=0)
    w = np.concatenate(weights, axis=0)
    lo = np.asarray([_weighted_percentile(points[:, a], w, 2.0)
                     for a in range(3)], dtype=float)
    hi = np.asarray([_weighted_percentile(points[:, a], w, 98.0)
                     for a in range(3)], dtype=float)
    size = hi - lo
    return {"min": lo.tolist(), "max": hi.tolist(),
            "center": ((lo + hi) / 2.0).tolist(), "size": size.tolist()}


def _hypothesis(category: str | None, bbox: Mapping[str, Any],
                priors: Mapping[str, Any] | None, *, kind: str,
                cluster: Mapping[str, Any]) -> dict[str, Any]:
    from p2s.measurement.fixture_priors import constrain_box

    constrained = constrain_box(category, bbox, priors=priors)
    prior = constrained.get("prior") or {}
    size_orig = np.asarray(bbox.get("size") or [0, 0, 0], dtype=float)
    size_new = np.asarray(constrained["bbox"].get("size") or size_orig,
                          dtype=float)
    clip_fraction = float(np.linalg.norm(size_new - size_orig)
                          / max(float(np.linalg.norm(size_orig)), 1e-9))
    untrusted = bool(constrained.get("untrusted"))
    score = float(cluster.get("weight_sum", 0.0)) * float(cluster.get("n_views", 1)) ** 2
    if prior.get("matched"):
        score *= 1.25
    score *= max(0.05, 1.0 - clip_fraction)
    if untrusted:
        score *= 0.2
    if float(np.max(size_new)) > MAX_PLAUSIBLE_EXTENT_M:
        score *= 0.1
    return {
        "kind": kind,
        "box_mode": kind,
        "bbox": constrained["bbox"],
        "clipped": bool(constrained.get("clipped")),
        "untrusted": untrusted,
        "reasons": list(constrained.get("reasons") or []),
        "clip_fraction": clip_fraction,
        "prior_matched": bool(prior.get("matched")),
        "score": float(score),
        "n_views": int(cluster.get("n_views", 0)),
        "views": list(cluster.get("view_names") or []),
        "cluster_views": list(cluster.get("view_names") or []),
        "weight_sum": float(cluster.get("weight_sum", 0.0)),
        "center_dispersion_m": float(cluster.get("center_dispersion_m", 0.0)),
        "size_dispersion_m": float(cluster.get("size_dispersion_m", 0.0)),
    }


def refit_object_precise(object_dir: str | Path, *,
                         cameras_path: str | Path | None = None,
                         priors: Mapping[str, Any] | None = None,
                         cluster_radius_m: float = CLUSTER_RADIUS_M,
                         depth_tol_m: float = DEFAULT_DEPTH_TOL_M,
                         max_hypotheses: int = 4,
                         reference_center: Sequence[float] | None = None
                         ) -> dict[str, Any] | None:
    """Uncertainty-weighted multi-view box refit with hypothesis retention."""
    object_dir = Path(object_dir)
    evidence_dir = object_dir / "evidence"
    mask_dir = evidence_dir / "mask"
    depth_dir = evidence_dir / "depth"
    cameras_file = (Path(cameras_path) if cameras_path
                    else object_dir / "cameras.json")
    cameras = _load_json(cameras_file)
    if not cameras:
        return None
    views = {str(v["name"]): v for v in cameras.get("views") or []}
    items: list[dict[str, Any]] = []
    for name, view in sorted(views.items()):
        mask_path = mask_dir / f"{name}.npy"
        depth_path = depth_dir / f"{name}.npy"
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
    facts = _load_json(object_dir / "facts.json")
    object_json = _load_json(object_dir / "object.json")
    category = object_json.get("category_name") or facts.get("category") or ""
    from p2s.measurement.fixture_priors import load_fixture_priors

    priors = priors if priors is not None else load_fixture_priors()
    hypotheses: list[dict[str, Any]] = []
    for cluster in clusters[:max_hypotheses]:
        try:
            union_box = _union_box(items, cluster)
        except ValueError:
            continue
        median_box = {"min": (np.asarray(cluster["median_center"], dtype=float)
                              - np.asarray(cluster["median_size"], dtype=float) / 2.0
                              ).tolist(),
                      "max": (np.asarray(cluster["median_center"], dtype=float)
                              + np.asarray(cluster["median_size"], dtype=float) / 2.0
                              ).tolist(),
                      "center": list(cluster["median_center"]),
                      "size": list(cluster["median_size"])}
        hypotheses.append(_hypothesis(category, union_box, priors, kind="union",
                                      cluster=cluster))
        hypotheses.append(_hypothesis(category, median_box, priors, kind="median",
                                      cluster=cluster))
    if not hypotheses:
        return None
    hypotheses.sort(key=lambda h: -h["score"])
    best = hypotheses[0]
    selected_mode = best["box_mode"]
    chosen = best
    # Phase 12 P2: oriented bounding box (OBB) fit on the winning cluster's
    # points (rotating calipers + category prior); exposed alongside the AABB
    # hypothesis for downstream placement/evaluation.
    obb = None
    try:
        from p2s.measurement.obb_fit import fit_obb as _fit_obb

        _wanted = set(chosen.get("cluster_views") or chosen.get("views") or [])
        _chunks = [it["points"] for it in items
                   if it.get("view") in _wanted and len(it["points"])]
        if _chunks:
            obb = _fit_obb(np.concatenate(_chunks, axis=0),
                           category=category, priors=priors, constrain=True)
    except Exception:
        obb = None
    # Multi-hypothesis retention for flat / occluded (sparse-view) objects:
    # keep the best hypothesis per box mode (and top-2 distinct centres) in
    # the report; the winning hypothesis is the highest score among all.
    retained = []
    seen = set()
    for h in hypotheses:
        key = (h["box_mode"], tuple(round(v, 2) for v in h["bbox"]["center"]))
        if key in seen:
            continue
        seen.add(key)
        retained.append(h)
        if len(retained) >= max_hypotheses:
            break
    return {
        "object_id": object_dir.name,
        "category": category,
        "method": "phase11_precision_weighted_multiview",
        "selected_mode": selected_mode,
        "bbox": chosen["bbox"],
        "n_views": chosen["n_views"],
        "n_candidate_views": len(items),
        "n_clusters": len(clusters),
        "views_used": chosen["views"],
        "prior_matched": chosen["prior_matched"],
        "clipped": chosen["clipped"],
        "reasons": chosen["reasons"],
        "untrusted": chosen["untrusted"],
        "score": chosen["score"],
        "center_dispersion_m": chosen["center_dispersion_m"],
        "size_dispersion_m": chosen["size_dispersion_m"],
        "hypotheses": retained,
        "obb": obb,
        "model_calls": 0,
    }
