"""Voxel-vote depth carving of object bounds (Phase 3 P1; paper A.2.1 in P4).

Phase 4 replaces the Phase 3 "one positive vote per view per observed voxel"
simplification with the paper's three-way vote on a 2 cm grid inside the lifted
box:

  * a view votes **for** a point when it projects inside the object's mask;
  * votes **against** when it projects outside the mask and the observed surface
    lies at or beyond the point (the point is free space in front of what the
    view saw);
  * abstains when the observed surface is nearer -- occlusion is not absence.

Points with at least two against-votes and a majority against are removed.  The
box keeps the slices where at least 35% of the best slice survives.  A
measurement that loses more than 40% of its box is marked ``untrusted``.

Configuration comes from ``configs/quality.yaml`` (section ``carving``); all
knobs can also be passed explicitly for tests.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

import numpy as np

from p2s.quality import quality_section

DEFAULT_VOXEL_M = 0.02
DEFAULT_MAX_GRID_POINTS = 400_000


def _view_lookup(cameras: Mapping[str, Any] | Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    views = cameras["views"] if isinstance(cameras, Mapping) else cameras
    return {str(view["name"]): dict(view) for view in views}


def backproject_view(mask: np.ndarray, depth: np.ndarray,
                     view: Mapping[str, Any]) -> np.ndarray:
    """Masked pixels -> world points (N, 3); OpenCV K / world-to-camera T."""
    depth = np.asarray(depth, dtype=np.float64)
    mask = np.asarray(mask, dtype=bool)
    if depth.shape != mask.shape:
        raise ValueError(f"mask {mask.shape} and depth {depth.shape} differ for view "
                         f"{view.get('name')!r}")
    ys, xs = np.nonzero(mask & np.isfinite(depth) & (depth > 1e-6))
    if len(xs) == 0:
        return np.zeros((0, 3), dtype=np.float64)
    k = np.asarray(view["K"], dtype=np.float64)
    t = np.asarray(view["T_world_to_cam"], dtype=np.float64)
    z = depth[ys, xs]
    x = (xs + 0.5 - k[0, 2]) * z / k[0, 0]
    y = (ys + 0.5 - k[1, 2]) * z / k[1, 1]
    cam = np.stack([x, y, z], axis=1)
    # world = R^T (p_cam - t), matching p2s.perception.align
    return (cam - t[:3, 3]) @ t[:3, :3]


def carve_points(masks: Mapping[str, np.ndarray], depths: Mapping[str, np.ndarray],
                 cameras: Mapping[str, Any] | Sequence[Mapping[str, Any]],
                 ) -> dict[str, np.ndarray]:
    """Back-project every view; returns per-view world points."""
    lookup = _view_lookup(cameras)
    out: dict[str, np.ndarray] = {}
    for name, mask in masks.items():
        if name not in lookup:
            continue
        if name not in depths:
            continue
        out[name] = backproject_view(mask, depths[name], lookup[name])
    return out


def _box(points: np.ndarray) -> dict[str, list[float]]:
    lo = points.min(axis=0)
    hi = points.max(axis=0)
    return {"min": lo.tolist(), "max": hi.tolist(),
            "size": (hi - lo).tolist(), "center": ((lo + hi) / 2.0).tolist()}


def _grid(lo: np.ndarray, hi: np.ndarray, voxel_m: float,
          max_points: int) -> tuple[np.ndarray, np.ndarray, np.ndarray, float]:
    """2 cm grid centres inside the lifted box; voxel grows only to bound work."""
    extent = np.maximum(hi - lo, voxel_m)
    effective = float(voxel_m)
    shape = np.maximum(np.ceil(extent / effective).astype(int), 1)
    while int(np.prod(shape, dtype=np.int64)) > max_points:
        effective *= 1.25
        shape = np.maximum(np.ceil(extent / effective).astype(int), 1)
    axes = [lo[i] + (np.arange(shape[i]) + 0.5) * effective for i in range(3)]
    grid = np.stack(np.meshgrid(*axes, indexing="ij"), axis=-1).reshape(-1, 3)
    return grid, shape, axes, effective


def _vote_view(grid: np.ndarray, view: Mapping[str, Any], mask: np.ndarray,
               depth: np.ndarray, occlusion_margin_m: float,
               abstain_on_occlusion: bool = True
               ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Per-point for/against/abstain votes of one view (paper A.2.1)."""
    n = len(grid)
    vote_for = np.zeros(n, dtype=bool)
    vote_against = np.zeros(n, dtype=bool)
    abstain = np.zeros(n, dtype=bool)
    k = np.asarray(view["K"], dtype=np.float64)
    t = np.asarray(view["T_world_to_cam"], dtype=np.float64)
    cam = grid @ t[:3, :3].T + t[:3, 3]
    z = cam[:, 2]
    positive = z > 1e-6
    u = np.zeros(n)
    v = np.zeros(n)
    u[positive] = k[0, 0] * cam[positive, 0] / z[positive] + k[0, 2]
    v[positive] = k[1, 1] * cam[positive, 1] / z[positive] + k[1, 2]
    ui = np.rint(u).astype(np.int64)
    vi = np.rint(v).astype(np.int64)
    height, width = depth.shape
    in_frame = positive & (ui >= 0) & (ui < width) & (vi >= 0) & (vi < height)
    inside_mask = np.zeros(n, dtype=bool)
    if in_frame.any():
        inside_mask[in_frame] = np.asarray(mask[vi[in_frame], ui[in_frame]],
                                           dtype=bool)
    vote_for |= inside_mask
    outside = in_frame & ~inside_mask
    if outside.any():
        observed = np.asarray(depth[vi[outside], ui[outside]], dtype=np.float64)
        valid = np.isfinite(observed) & (observed > 1e-6)
        # observed surface at or beyond the point -> free space -> against
        at_or_beyond = valid & (observed + occlusion_margin_m >= z[outside])
        nearer = valid & ~at_or_beyond
        idx = np.nonzero(outside)[0]
        if abstain_on_occlusion:
            vote_against[idx[at_or_beyond]] = True
            abstain[idx[nearer]] = True
        else:
            vote_against[idx[valid]] = True
        # No observed surface (mask/depth hole) is no evidence either way.
        abstain[idx[~valid]] = True
    # Projections behind the camera or outside the frame are no evidence.
    abstain |= ~in_frame
    return vote_for, vote_against, abstain


def _slice_survival(survivors: np.ndarray, shape: np.ndarray,
                    min_ratio: float) -> dict[str, Any]:
    """Keep slices with at least ``min_ratio`` of the best slice's survivors."""
    if len(survivors) == 0:
        return {"ok": False, "axes": {}}
    indices = np.stack(np.unravel_index(survivors, tuple(shape)), axis=1)
    axes: dict[str, Any] = {}
    lo = np.zeros(3)
    hi = np.zeros(3)
    ok = True
    for axis in range(3):
        counts = np.bincount(indices[:, axis], minlength=int(shape[axis]))
        best = int(counts.max()) if len(counts) else 0
        surviving = np.nonzero(counts >= min_ratio * best)[0] if best else np.array([], dtype=int)
        if len(surviving) == 0:
            ok = False
            surviving = np.nonzero(counts > 0)[0]
        axes["xyz"[axis]] = {
            "slices": int(shape[axis]),
            "surviving_slices": int(len(surviving)),
            "best_slice": best,
            "min_surviving_slice": int(surviving.min()) if len(surviving) else None,
            "max_surviving_slice": int(surviving.max()) if len(surviving) else None,
        }
        lo[axis] = float(surviving.min()) if len(surviving) else 0.0
        hi[axis] = float(surviving.max() + 1) if len(surviving) else 0.0
    return {"ok": ok, "axes": axes, "cell_lo": lo.tolist(), "cell_hi": hi.tolist()}


def carve_bbox(masks: Mapping[str, np.ndarray], depths: Mapping[str, np.ndarray],
               cameras: Mapping[str, Any] | Sequence[Mapping[str, Any]],
               *, voxel_m: float = DEFAULT_VOXEL_M,
               min_support: int | None = None,
               min_hits: int = 2,
               config: Mapping[str, Any] | None = None,
               max_grid_points: int = DEFAULT_MAX_GRID_POINTS,
               legacy_surface_vote: bool = False) -> dict[str, Any]:
    """Return a JSON-serializable carved box and its voting statistics."""
    cfg = dict({"occlusion_abstain": True,
                "min_slice_survival": 0.35,
                "untrusted_loss_fraction": 0.40,
                "occlusion_margin_m": 0.02})
    if config is None:
        cfg.update(quality_section("carving"))
    else:
        cfg.update(dict(config))
    per_view = carve_points(masks, depths, cameras)
    per_view = {name: points for name, points in per_view.items() if len(points)}
    if not per_view:
        raise ValueError("no valid masked depth points in any view")
    names = sorted(per_view)
    all_points = np.concatenate([per_view[name] for name in names], axis=0)
    raw = _box(all_points)
    # Robust grid bounds: a handful of depth outliers must not blow up the
    # sampled box.  The full min/max box stays in the report as raw_bbox.
    lo = np.percentile(all_points, 2, axis=0)
    hi = np.percentile(all_points, 98, axis=0)
    if np.any(hi - lo <= voxel_m):
        lo = np.asarray(raw["min"], dtype=float)
        hi = np.asarray(raw["max"], dtype=float)
    lookup = _view_lookup(cameras)
    # Every view with a mask and depth votes, including views whose mask is
    # empty: an empty mask still says "free space" outside it (paper A.2.1).
    vote_names = sorted(name for name in masks
                        if name in depths and name in lookup)

    if legacy_surface_vote:
        # Phase 3 path, retained for regression comparisons.
        return _legacy_carve(per_view, names, raw, voxel_m,
                             min_support=min_support, min_hits=min_hits)

    grid, shape, axes_coords, effective = _grid(lo, hi, voxel_m, max_grid_points)
    votes_for = np.zeros(len(grid), dtype=np.int32)
    votes_against = np.zeros(len(grid), dtype=np.int32)
    abstentions = np.zeros(len(grid), dtype=np.int32)
    for name in vote_names:
        view = lookup[name]
        vf, va, ab = _vote_view(
            grid, view, np.asarray(masks[name], dtype=bool),
            np.asarray(depths[name], dtype=np.float64),
            float(cfg.get("occlusion_margin_m", 0.02)),
            abstain_on_occlusion=bool(cfg.get("occlusion_abstain", True)))
        votes_for += vf.astype(np.int32)
        votes_against += va.astype(np.int32)
        abstentions += ab.astype(np.int32)
    n_views = len(vote_names)

    removed = (votes_against >= 2) & (votes_against > votes_for)
    survivors = np.nonzero(~removed)[0]
    removed_fraction = float(removed.mean()) if len(removed) else 0.0
    untrusted = removed_fraction > float(cfg.get("untrusted_loss_fraction", 0.40))
    slice_info = _slice_survival(survivors, shape,
                                 float(cfg.get("min_slice_survival", 0.35)))
    fallback = not slice_info.get("ok", False) or len(survivors) == 0
    if fallback:
        occupied_box = raw
        untrusted = True
    else:
        cell_lo = np.asarray(slice_info["cell_lo"])
        cell_hi = np.asarray(slice_info["cell_hi"])
        box_lo = lo + cell_lo * effective
        box_hi = lo + cell_hi * effective
        # The grid covers the lifted box; never report outside the observed points.
        box_lo = np.maximum(box_lo, lo)
        box_hi = np.minimum(box_hi, hi)
        occupied_box = {
            "min": box_lo.tolist(), "max": box_hi.tolist(),
            "size": (box_hi - box_lo).tolist(),
            "center": ((box_lo + box_hi) / 2.0).tolist(),
        }
    views_contributing = []
    for name in vote_names:
        view = lookup[name]
        vf, _va, _ab = _vote_view(grid[survivors] if len(survivors) else grid[:0],
                                  view, np.asarray(masks[name], dtype=bool),
                                  np.asarray(depths[name], dtype=np.float64),
                                  float(cfg.get("occlusion_margin_m", 0.02)))
        if bool(vf.any()):
            views_contributing.append(name)
    lost_views = n_views - len(views_contributing)
    loss_fraction = float(lost_views) / float(n_views) if n_views else 1.0
    if fallback and loss_fraction <= float(cfg.get("untrusted_loss_fraction", 0.40)):
        # A fallback still means the vote did not constrain the box.
        loss_fraction = max(loss_fraction,
                            float(cfg.get("untrusted_loss_fraction", 0.40)) + 1e-9)
        untrusted = True
    return {
        "bbox": occupied_box,
        "raw_bbox": raw,
        "voxel_m": effective,
        "requested_voxel_m": voxel_m,
        "views_used": names,
        "views_contributing": views_contributing,
        "n_views": n_views,
        "grid_points": int(len(grid)),
        "votes_for": int(votes_for.sum()),
        "votes_against": int(votes_against.sum()),
        "abstentions": int(abstentions.sum()),
        "removed_points": int(removed.sum()),
        "removed_fraction": removed_fraction,
        "surviving_points": int(len(survivors)),
        "slice_survival": slice_info,
        "measurement_loss_fraction": loss_fraction,
        "untrusted": bool(untrusted),
        "untrusted_reason": ("fallback_to_raw" if fallback else
                             ("measurement_loss" if untrusted else None)),
        "occlusion_abstain": bool(cfg.get("occlusion_abstain", True)),
        "fallback_to_raw": bool(fallback),
        "min_support": min_support,
        "min_hits": min_hits,
        "source": {"kind": "observed",
                   "method": "paper_A2.1_three_way_vote_slice_survival"},
    }


def _legacy_carve(per_view: Mapping[str, np.ndarray], names: list[str],
                  raw: dict[str, Any], voxel_m: float, *,
                  min_support: int | None, min_hits: int) -> dict[str, Any]:
    """Phase 3 surface-point vote (kept for before/after comparisons)."""
    from collections import Counter

    n_views = len(names)
    if min_support is None:
        min_support = 2 if n_views >= 3 else 1
    all_points = np.concatenate([per_view[name] for name in names], axis=0)
    origin = all_points.min(axis=0) - voxel_m
    support: Counter[tuple[int, int, int]] = Counter()
    hits: Counter[tuple[int, int, int]] = Counter()
    for name in names:
        idx = np.floor((per_view[name] - origin) / voxel_m).astype(np.int64)
        uniq, counts = np.unique(idx, axis=0, return_counts=True)
        for voxel in map(tuple, uniq.tolist()):
            support[voxel] += 1
        for voxel, count in zip(map(tuple, uniq.tolist()), counts.tolist()):
            hits[voxel] += int(count)
    occupied = [voxel for voxel in support
                if support[voxel] >= min_support and hits[voxel] >= min_hits]
    fallback = False
    if not occupied:
        fallback = True
        occupied_box = raw
    else:
        vox = np.asarray(occupied, dtype=np.float64)
        centres = origin + (vox + 0.5) * voxel_m
        occupied_box = _box(centres)
    return {
        "bbox": occupied_box,
        "raw_bbox": raw,
        "voxel_m": voxel_m,
        "requested_voxel_m": voxel_m,
        "views_used": names,
        "views_contributing": names,
        "n_views": n_views,
        "grid_points": 0,
        "votes_for": 0,
        "votes_against": 0,
        "abstentions": 0,
        "removed_points": 0,
        "removed_fraction": 0.0,
        "surviving_points": int(len(occupied)),
        "slice_survival": {"ok": True, "axes": {}, "legacy": True},
        "measurement_loss_fraction": 0.0,
        "untrusted": False,
        "untrusted_reason": None,
        "occlusion_abstain": False,
        "fallback_to_raw": fallback,
        "min_support": min_support,
        "min_hits": min_hits,
        "source": {"kind": "observed", "method": "depth_carving_voxel_vote"},
    }
