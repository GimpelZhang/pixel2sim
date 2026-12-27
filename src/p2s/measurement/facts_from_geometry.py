"""Phase 18 P2: facts derived from reconstructed geometry (visibility-weighted).

Runtime-only (no GT).  Reads the stored per-object reconstruction (NPZ from
Phase 18 P1) plus runtime evidence masks/depth/cameras, and exports:

  * a visibility-weighted point cloud (w_v = mask_pixel_area_v / sum);
  * visibility-weighted AABB (weighted 1/99 percentile extents) and OBB (PCA
    axes of the weighted covariance + weighted extents);
  * facts.json update (source.kind=inferred, method=reconstruction_geometry)
    and a harness-only fitted_facts.json record (P16 schema-compatible,
    program text untouched).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

from p2s.perception.instance_fusion import (
    MIN_TRUSTED_MASK_PIXELS,
    backproject_mask,
    load_object_evidence,
    view_lookup,
)


def _weighted_percentile(values: np.ndarray, weights: np.ndarray,
                         q: float) -> float:
    order = np.argsort(values)
    v = np.asarray(values, dtype=float)[order]
    w = np.asarray(weights, dtype=float)[order]
    cdf = np.cumsum(w)
    if cdf[-1] <= 0:
        return float(np.percentile(v, q))
    target = q / 100.0 * cdf[-1]
    idx = int(np.searchsorted(cdf, target))
    return float(v[min(idx, len(v) - 1)])


def weighted_geometry_facts(object_dir: str | Path,
                            cameras: Mapping[str, Any],
                            depths: Mapping[str, np.ndarray]
                            ) -> dict[str, Any]:
    """Visibility-weighted AABB/OBB of the runtime visible points + mesh info."""
    object_dir = Path(object_dir)
    ev = load_object_evidence(object_dir)
    masks = ev["masks"]
    views = view_lookup(cameras)
    pts_chunks: list[np.ndarray] = []
    weights_chunks: list[np.ndarray] = []
    view_weights: dict[str, float] = {}
    areas = {}
    for name in sorted(masks):
        mk = np.asarray(masks[name], dtype=bool)
        npx = int(mk.sum())
        if npx < MIN_TRUSTED_MASK_PIXELS or name not in views \
                or name not in depths:
            continue
        pts = backproject_mask(mk, depths[name], views[name])
        if len(pts) == 0:
            continue
        areas[name] = npx
        view_weights[name] = 1.0
        pts_chunks.append(pts)
        # each point equal weight within the view, rescaled by view weight
        weights_chunks.append(np.full(len(pts), float(npx), dtype=float))
    if not pts_chunks:
        return {"ok": False, "reason": "no_visible_points"}
    total_area = float(sum(areas.values()))
    P = np.concatenate(pts_chunks, axis=0)
    W = np.concatenate(weights_chunks, axis=0)
    W = W / total_area
    wsum = float(W.sum())
    mean = (P * W[:, None]).sum(axis=0) / wsum
    centered = P - mean
    cov = (centered * W[:, None]).T @ centered / wsum
    eigvals, eigvecs = np.linalg.eigh(cov)
    order = np.argsort(-eigvals)
    axes = eigvecs[:, order]
    if np.linalg.det(axes) < 0:
        axes[:, 2] *= -1.0
    proj = centered @ axes
    obb_lo = np.array([_weighted_percentile(proj[:, i], W, 1.0)
                       for i in range(3)])
    obb_hi = np.array([_weighted_percentile(proj[:, i], W, 99.0)
                       for i in range(3)])
    obb_center_local = (obb_lo + obb_hi) / 2.0
    obb_center = mean + axes @ obb_center_local
    obb_size = obb_hi - obb_lo
    # visibility-weighted AABB from axis-aligned weighted percentiles
    aabb_lo = np.array([_weighted_percentile(P[:, i], W, 1.0)
                        for i in range(3)])
    aabb_hi = np.array([_weighted_percentile(P[:, i], W, 99.0)
                        for i in range(3)])
    aabb = {
        "min": aabb_lo.tolist(), "max": aabb_hi.tolist(),
        "center": ((aabb_lo + aabb_hi) / 2.0).tolist(),
        "size": (aabb_hi - aabb_lo).tolist(),
    }
    obb = {
        "center": obb_center.tolist(),
        "size": obb_size.tolist(),
        "axes": axes.T.tolist(),
    }
    # mesh bbox center (delivered object box) for the delivery-chain check
    mesh_bbox_center = None
    npz_path = object_dir / "reconstruction.npz"
    if npz_path.exists():
        try:
            data = np.load(npz_path)
            verts = np.asarray(data["vertices"], dtype=float)
            lo, hi = verts.min(axis=0), verts.max(axis=0)
            mesh_bbox_center = ((lo + hi) / 2.0).tolist()
        except Exception:
            mesh_bbox_center = None
    return {
        "ok": True,
        "center": aabb["center"],
        "size": aabb["size"],
        "bbox": aabb,
        "obb": obb,
        "mean_center": mean.tolist(),
        "mesh_bbox_center": mesh_bbox_center,
        "views": sorted(areas),
        "view_weights": {k: float(v / total_area)
                         for k, v in areas.items()},
        "n_points": int(len(P)),
    }


def write_facts_from_geometry(object_dir: str | Path,
                              cameras: Mapping[str, Any],
                              depths: Mapping[str, np.ndarray],
                              *, reconstruction_meta: Mapping[str, Any] | None = None
                              ) -> dict[str, Any]:
    """Write facts.json + harness-only fitted_facts.json from geometry facts."""
    object_dir = Path(object_dir)
    facts_geo = weighted_geometry_facts(object_dir, cameras, depths)
    if not facts_geo.get("ok"):
        return facts_geo
    facts_path = object_dir / "facts.json"
    facts = {}
    if facts_path.exists():
        try:
            facts = json.loads(facts_path.read_text(encoding="utf-8")) or {}
        except (OSError, ValueError):
            facts = {}
    facts["object_id"] = facts.get("object_id") or object_dir.name
    facts["source"] = {"kind": "inferred",
                       "method": "reconstruction_geometry_visibility_weighted"}
    facts["bbox"] = facts_geo["bbox"]
    facts["views"] = facts_geo["views"]
    conf = dict(facts.get("confidence") or {})
    conf.update({
        "kind": "high" if (reconstruction_meta or {}).get("ok", True)
        else "untrusted",
        "method": "reconstruction_geometry_visibility_weighted",
        "views_used": facts_geo["views"],
        "n_views": len(facts_geo["views"]),
        "phase18_p2": True,
    })
    facts["confidence"] = conf
    facts["geometry_facts"] = {
        "center": facts_geo["center"],
        "size": facts_geo["size"],
        "obb": facts_geo["obb"],
        "mean_center": facts_geo["mean_center"],
        "mesh_bbox_center": facts_geo["mesh_bbox_center"],
        "view_weights": facts_geo["view_weights"],
    }
    facts.setdefault("notes", []).append(
        "Phase 18 P2 facts derived from reconstructed geometry")
    facts_path.write_text(json.dumps(facts, indent=2, ensure_ascii=False,
                                     default=float) + "\n", encoding="utf-8")
    # harness-only fitted_facts record (program text untouched)
    program = object_dir / "program.py"
    program_sha = None
    if program.exists():
        program_sha = hashlib.sha256(program.read_bytes()).hexdigest()
    fitted = {
        "stage": "phase18_p2_fitted_facts",
        "written_by": "harness",
        "object_id": object_dir.name,
        "entries": {},
        "geometry_facts": {
            "center": facts_geo["center"],
            "size": facts_geo["size"],
            "obb": facts_geo["obb"],
            "view_weights": facts_geo["view_weights"],
        },
        "program_sha256": program_sha,
        "fit_admitted": False,
        "materialized": False,
        "source": "reconstruction_geometry",
    }
    (object_dir / "fitted_facts.json").write_text(
        json.dumps(fitted, indent=2, ensure_ascii=False, default=float)
        + "\n", encoding="utf-8")
    return facts_geo
