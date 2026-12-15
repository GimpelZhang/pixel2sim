"""Cross-view scale alignment (P5 step 4, paper A.5).

Each view gets one positive scale ``s_j``.  With cameras known and metric
positions, the global scale is fixed by the camera baselines; only per-view
model bias remains.  We fit ``log s_j`` by least squares over pairwise
reprojection ratios, using object-mask pixels only.

Simplifications from the plan: no per-view translation, a fixed 10% log-ratio
truncation instead of annealing, and SAM 3 object masks.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

TRUNCATION = 0.1
MAX_SAMPLES = 3000


def _backproject(u, v, depth, k):
    fx, fy, cx, cy = k[0, 0], k[1, 1], k[0, 2], k[1, 2]
    x = (u - cx) * depth / fx
    y = (v - cy) * depth / fy
    return np.stack([x, y, depth], axis=-1)


def _pair_ratios(j: dict[str, Any], k: dict[str, Any],
                 depth_j: np.ndarray, depth_k: np.ndarray,
                 mask_j: np.ndarray, mask_k: np.ndarray,
                 rng: np.random.Generator) -> tuple[float, int]:
    ys, xs = np.nonzero(mask_j & np.isfinite(depth_j) & (depth_j > 1e-6))
    if len(xs) == 0:
        return float("nan"), 0
    if len(xs) > MAX_SAMPLES:
        pick = rng.choice(len(xs), size=MAX_SAMPLES, replace=False)
        xs, ys = xs[pick], ys[pick]
    kj = np.asarray(j["K"], dtype=float)
    kj_t = np.asarray(j["T_world_to_cam"], dtype=float)
    kk = np.asarray(k["K"], dtype=float)
    kk_t = np.asarray(k["T_world_to_cam"], dtype=float)
    points_cam = _backproject(xs + 0.5, ys + 0.5, depth_j[ys, xs], kj)
    world = (points_cam - kj_t[:3, 3]) @ kj_t[:3, :3]  # R^T (p - t)
    cam_k = world @ kk_t[:3, :3].T + kk_t[:3, 3]
    z = cam_k[:, 2]
    valid = z > 1e-6
    if not valid.any():
        return float("nan"), 0
    uk = kk[0, 0] * cam_k[:, 0] / z + kk[0, 2]
    vk = kk[1, 1] * cam_k[:, 1] / z + kk[1, 2]
    ui = np.rint(uk).astype(int)
    vi = np.rint(vk).astype(int)
    h, w = depth_k.shape
    ok = valid & (ui >= 0) & (ui < w) & (vi >= 0) & (vi < h)
    if not ok.any():
        return float("nan"), 0
    ui, vi, zok = ui[ok], vi[ok], z[ok]
    sampled = depth_k[vi, ui]
    ok2 = mask_k[vi, ui] & np.isfinite(sampled) & (sampled > 1e-6)
    if not ok2.any():
        return float("nan"), 0
    ratio = sampled[ok2] / zok[ok2]
    ok3 = np.isfinite(ratio) & (ratio > 0)
    if not ok3.any():
        return float("nan"), 0
    logs = np.log(np.clip(ratio[ok3], 1e-6, 1e6))
    # r = s_k / s_j; keep the central 90% and apply the 10% truncation.
    keep = np.abs(logs - np.median(logs)) <= math.log1p(TRUNCATION)
    keep &= np.abs(logs) <= math.log1p(10 * TRUNCATION)
    if not keep.any():
        return float("nan"), 0
    return float(np.median(logs[keep])), int(keep.sum())


def hull_depth_maps(depths: dict[str, np.ndarray],
                    views: list[dict[str, Any]],
                    masks: dict[str, np.ndarray],
                    bbox_min, bbox_max, resolution: int = 96,
                    pad_fraction: float = 0.05) -> dict[str, Any]:
    """Metric visual-hull points and per-view hull depth images."""
    from p2s.eval_benchmark.p2.cameras import project

    lo = np.asarray(bbox_min, dtype=float)
    hi = np.asarray(bbox_max, dtype=float)
    pad = pad_fraction * (hi - lo)
    lo, hi = lo - pad, hi + pad
    axes = [np.linspace(lo[i], hi[i], resolution) for i in range(3)]
    grid = np.stack(np.meshgrid(*axes, indexing="ij"), axis=-1).reshape(-1, 3)
    inside = np.ones(len(grid), dtype=bool)
    for view in views:
        mask = masks[view["name"]]
        h, w = mask.shape
        uv, z = project(grid, view)
        ui = np.rint(uv[:, 0]).astype(int)
        vi = np.rint(uv[:, 1]).astype(int)
        ok = (z > 1e-6) & (ui >= 0) & (ui < w) & (vi >= 0) & (vi < h)
        hit = np.zeros(len(grid), dtype=bool)
        hit[ok] = mask[vi[ok], ui[ok]]
        inside &= hit
    hull = grid[inside]
    maps: dict[str, np.ndarray] = {}
    if len(hull) < 10:
        return {"points": hull, "depth_maps": {}, "empty": True, "hull_points": int(len(hull))}
    for view in views:
        name = view["name"]
        h, w = masks[name].shape
        uv, z = project(hull, view)
        ui = np.rint(uv[:, 0]).astype(int)
        vi = np.rint(uv[:, 1]).astype(int)
        ok = (z > 1e-6) & (ui >= 0) & (ui < w) & (vi >= 0) & (vi < h)
        depth_img = np.full((h, w), np.inf)
        np.minimum.at(depth_img, (vi[ok], ui[ok]), z[ok])
        maps[name] = depth_img
    return {"points": hull, "depth_maps": maps, "empty": False,
            "hull_points": int(len(hull))}


def visual_hull_scales(depths: dict[str, np.ndarray],
                       views: list[dict[str, Any]],
                       masks: dict[str, np.ndarray],
                       bbox_min, bbox_max, resolution: int = 96) -> dict[str, Any]:
    """Metric per-view scales from the visual hull of the four masks.

    The cameras are metric, so the hull surface depth is metric.  For each
    view, the median ratio ``hull_depth / raw_depth`` inside the mask estimates
    that view's model scale.  This recovers the global scale that A.5's
    per-view consistency cannot see (p2s_design, 2026-12-08).
    """
    hull_result = hull_depth_maps(depths, views, masks, bbox_min, bbox_max,
                                  resolution=resolution)
    hull = hull_result["points"]
    depth_maps = hull_result["depth_maps"]
    scales: dict[str, float] = {}
    ratios: dict[str, float] = {}
    if hull_result["empty"]:
        return {"scales": {v["name"]: 1.0 for v in views}, "ratios": {},
                "method": "visual_hull_empty", "hull_points": int(len(hull))}
    for view in views:
        name = view["name"]
        raw = depths[name]
        depth_img = depth_maps[name]
        valid = (masks[name] & np.isfinite(raw) & (raw > 1e-6)
                 & np.isfinite(depth_img) & (depth_img > 1e-6))
        if valid.any():
            ratio = depth_img[valid] / raw[valid]
            ratio = ratio[np.isfinite(ratio) & (ratio > 0)]
        else:
            ratio = np.empty(0)
        if len(ratio):
            scales[name] = float(np.median(ratio))
            ratios[name] = scales[name]
        else:
            scales[name] = 1.0
    return {"scales": scales, "ratios": ratios, "method": "visual_hull",
            "hull_points": int(len(hull))}


def align_scales(depths: dict[str, np.ndarray], views: list[dict[str, Any]],
                 masks: dict[str, np.ndarray],
                 seed: int = 0) -> dict[str, Any]:
    names = [v["name"] for v in views]
    index = {name: i for i, name in enumerate(names)}
    by_name = {v["name"]: v for v in views}
    rng = np.random.default_rng(seed)
    equations = []
    diagnostics = {}
    for a in range(len(names)):
        for b in range(a + 1, len(names)):
            na, nb = names[a], names[b]
            logs, count = _pair_ratios(by_name[na], by_name[nb], depths[na],
                                       depths[nb], masks[na], masks[nb], rng)
            diagnostics[f"{na}->{nb}"] = {"log_ratio": logs, "samples": count}
            if count > 0 and np.isfinite(logs):
                # ratio = raw_b / z_pred = s_a / s_b, so
                # log s_b - log s_a = -logs.
                equations.append((b, a, -logs, count))

    # Least squares with log s_0 = 0 fixed.
    if equations:
        rows, rhs, weights = [], [], []
        for b, a, value, count in equations:
            row = np.zeros(len(names))
            row[b] += 1.0
            row[a] -= 1.0
            rows.append(row)
            rhs.append(value)
            weights.append(math.sqrt(count))
        rows.append(np.eye(len(names))[0])
        rhs.append(0.0)
        weights.append(1e6)  # pin view 0
        m = np.asarray(rows) * np.asarray(weights)[:, None]
        y = np.asarray(rhs) * np.asarray(weights)
        log_scales, *_ = np.linalg.lstsq(m, y, rcond=None)
    else:
        log_scales = np.zeros(len(names))
    scales = {name: float(math.exp(log_scales[index[name]])) for name in names}
    return {"scales": scales, "log_scales": {n: float(log_scales[index[n]])
                                             for n in names},
            "pairs": diagnostics}


# --------------------------------------------------------------------------
# Phase 4 P2: annealed per-view scale + offset (paper A.5)
# --------------------------------------------------------------------------
DEFAULT_ALIGNMENT = {
    "truncation_start_m": 0.30,
    "truncation_end_m": 0.02,
    "iterations": 6,
    "consistent_rounds": 1,
    "samples_per_pair": 3000,
    "min_valid_pixels": 200,
    "max_depth_gradient_m": 0.05,
    "scale_bounds": [0.2, 5.0],
    "scale_fraction_bounds": [0.7, 1.3],
    "offset_bounds_m": [-0.05, 0.05],
}


def fit_scale_offset(raw: np.ndarray, target: np.ndarray, *,
                     truncation_start: float = 0.30,
                     truncation_end: float = 0.02,
                     iterations: int = 6,
                     min_samples: int = 50,
                     scale_bounds: tuple[float, float] = (0.2, 5.0),
                     offset_bounds: tuple[float, float] = (-0.5, 0.5)
                     ) -> dict[str, Any] | None:
    """Robust ``target ~= scale * raw + offset`` with annealed truncation.

    Paper A.5 fits per-view scale and offset; residuals are truncated at tau,
    which is annealed from 0.3 m to 0.02 m.  Returns ``None`` when too few
    samples survive.
    """
    raw = np.asarray(raw, dtype=np.float64).reshape(-1)
    target = np.asarray(target, dtype=np.float64).reshape(-1)
    valid = np.isfinite(raw) & np.isfinite(target) & (raw > 1e-6) & (target > 1e-6)
    raw, target = raw[valid], target[valid]
    if len(raw) < min_samples:
        return None
    design = np.stack([raw, np.ones_like(raw)], axis=1)
    # Wide grid search at the initial truncation (paper A.5 searches at the
    # widest tau before descent).  The median-ratio candidate is included.
    positive = raw > 1e-9
    median_scale = (float(np.median(target[positive] / raw[positive]))
                    if positive.any() else 1.0)
    candidates = np.unique(np.concatenate([
        [median_scale], np.geomspace(0.05, 10.0, 61)]))
    best: tuple[float, float, float] | None = None
    for candidate in candidates:
        candidate = float(np.clip(candidate, scale_bounds[0], scale_bounds[1]))
        candidate_offset = float(np.clip(
            np.median(target - candidate * raw),
            offset_bounds[0], offset_bounds[1]))
        residual = target - (candidate * raw + candidate_offset)
        loss = float(np.mean(np.minimum(residual ** 2,
                                        float(truncation_start) ** 2)))
        if best is None or loss < best[0]:
            best = (loss, candidate, candidate_offset)
    scale, offset = (best[1], best[2]) if best is not None else (1.0, 0.0)
    tau = float(truncation_start)
    used_iterations = 0
    for iteration in range(max(1, int(iterations))):
        residual = target - (scale * raw + offset)
        keep = np.abs(residual) <= tau
        if keep.sum() < min_samples:
            break
        solution, *_ = np.linalg.lstsq(design[keep], target[keep], rcond=None)
        scale, offset = float(solution[0]), float(solution[1])
        scale = float(np.clip(scale, scale_bounds[0], scale_bounds[1]))
        offset = float(np.clip(offset, offset_bounds[0], offset_bounds[1]))
        used_iterations = iteration + 1
        if iteration + 1 < max(1, int(iterations)):
            ratio = (float(truncation_end) / float(truncation_start)
                     if truncation_start > 0 else 0.0)
            tau = float(truncation_start) * ratio ** ((iteration + 1)
                                                      / (max(1, int(iterations)) - 1))
            tau = max(tau, float(truncation_end))
    keep = np.abs(target - (scale * raw + offset)) <= tau
    if keep.sum() < min_samples:
        return None
    inlier_residual = np.abs(target[keep] - (scale * raw[keep] + offset))
    return {
        "scale": scale,
        "offset": offset,
        "iterations": used_iterations,
        "inliers": int(keep.sum()),
        "samples": int(len(raw)),
        "median_abs_residual_m": float(np.median(inlier_residual)),
        "truncation_end_m": float(truncation_end),
        "residual_p90_m": float(np.percentile(inlier_residual, 90)),
    }


def _discontinuity_mask(depth: np.ndarray, mask: np.ndarray,
                        max_gradient_m: float = 0.05,
                        erode_pixels: int = 1) -> np.ndarray:
    """Exclude depth edges and mask boundaries from the alignment fit."""
    depth = np.asarray(depth, dtype=np.float64)
    mask = np.asarray(mask, dtype=bool)
    safe = np.where(np.isfinite(depth) & (depth > 0), depth, 0.0)
    keep = mask & np.isfinite(depth) & (depth > 0)
    if keep.sum() > 4:
        gy, gx = np.gradient(safe)
        gradient = np.hypot(gx, gy)
        keep &= gradient <= float(max_gradient_m)
    if erode_pixels > 0:
        try:
            from scipy.ndimage import binary_erosion

            keep &= binary_erosion(mask, iterations=int(erode_pixels))
        except Exception:
            pass
    return keep


def _depth_points_bbox(depths: dict[str, np.ndarray],
                       views: list[dict[str, Any]],
                       masks: dict[str, np.ndarray]
                       ) -> tuple[np.ndarray, np.ndarray] | None:
    from p2s.measurement.carving import backproject_view

    points = []
    for view in views:
        name = view["name"]
        if name not in depths or name not in masks:
            continue
        pts = backproject_view(masks[name], depths[name], view)
        if len(pts):
            points.append(pts)
    if not points:
        return None
    all_points = np.concatenate(points, axis=0)
    lo = np.percentile(all_points, 2, axis=0)
    hi = np.percentile(all_points, 98, axis=0)
    if np.any(hi - lo <= 1e-6):
        return None
    return lo, hi


def apply_depth_alignment(depths: dict[str, np.ndarray],
                          alignment: dict[str, Any]) -> dict[str, np.ndarray]:
    """Apply per-view ``scale * depth + offset`` to valid pixels."""
    scales = alignment.get("scales") or {}
    offsets = alignment.get("offsets") or {}
    out: dict[str, np.ndarray] = {}
    for name, depth in depths.items():
        scale = float(scales.get(name, 1.0))
        offset = float(offsets.get(name, 0.0))
        depth = np.asarray(depth, dtype=np.float32)
        valid = np.isfinite(depth) & (depth > 1e-6)
        corrected = np.where(valid, np.maximum(scale * depth + offset, 1e-6),
                             depth)
        out[name] = corrected.astype(np.float32)
    return out


def align_scales_offsets(depths: dict[str, np.ndarray],
                         views: list[dict[str, Any]],
                         masks: dict[str, np.ndarray],
                         *, bbox_min=None, bbox_max=None,
                         resolution: int = 96,
                         config: dict[str, Any] | None = None,
                         seed: int = 0) -> dict[str, Any]:
    """Paper A.5 alignment: per-view scale + offset, annealed truncation.

    The existing visual-hull (or pairwise) scales are the initial value; each
    view is then fitted against the metric hull depth with an annealed
    truncation from 0.3 m to 0.02 m.  Depth-discontinuity pixels are excluded.
    """
    from p2s.quality import quality_section

    cfg = dict(DEFAULT_ALIGNMENT)
    cfg.update(quality_section("depth_alignment"))
    if config:
        cfg.update(dict(config))
    names = [view["name"] for view in views]
    by_name = {view["name"]: view for view in views}
    pairwise = align_scales(depths, views, masks, seed=seed)
    init: dict[str, Any]
    auto_bbox = bbox_min is None or bbox_max is None
    if auto_bbox:
        # Rough metric box from depth after the pairwise scale alignment.  The
        # global scale is unobservable from cross-view consistency alone, so the
        # box is enlarged to contain the true object before the hull is built;
        # the hull itself is determined by the masks, not by the box size.
        scaled = apply_depth_alignment(depths, pairwise)
        bbox = _depth_points_bbox(scaled, views, masks)
        if bbox is None:
            return {"scales": pairwise["scales"],
                    "offsets": {name: 0.0 for name in names},
                    "method": "pairwise_scale_only",
                    "init": "pairwise", "views": {},
                    "truncation": {"start_m": cfg["truncation_start_m"],
                                   "end_m": cfg["truncation_end_m"]},
                    "pairs": pairwise.get("pairs", {})}
        lo, hi = np.asarray(bbox[0], dtype=float), np.asarray(bbox[1], dtype=float)
        center = (lo + hi) / 2.0
        half = np.maximum(0.5 * (hi - lo) * 2.5, 0.15)
        bbox_min, bbox_max = center - half, center + half
        init = {"scales": pairwise["scales"], "init": "pairwise"}
    else:
        visual = visual_hull_scales(depths, views, masks, bbox_min, bbox_max,
                                    resolution=resolution)
        init = {"scales": visual["scales"], "init": "visual_hull",
                "hull_points": visual.get("hull_points")}

    def _cross_view_samples(target_name: str, scales: dict[str, float],
                            offsets: dict[str, float], rng: np.random.Generator
                            ) -> tuple[np.ndarray, np.ndarray]:
        """(raw depth in target view, depth predicted by other views)."""
        target_view = by_name[target_name]
        depth_target = depths[target_name]
        kk = np.asarray(target_view["K"], dtype=np.float64)
        kk_t = np.asarray(target_view["T_world_to_cam"], dtype=np.float64)
        discontinuities = _discontinuity_mask(
            depth_target, masks[target_name],
            max_gradient_m=float(cfg["max_depth_gradient_m"]))
        raw_out: list[np.ndarray] = []
        pred_out: list[np.ndarray] = []
        for source_name in names:
            if source_name == target_name:
                continue
            source_view = by_name[source_name]
            mask = np.asarray(masks[source_name], dtype=bool)
            depth = np.asarray(depths[source_name], dtype=np.float64)
            ys, xs = np.nonzero(mask & np.isfinite(depth) & (depth > 1e-6))
            if len(xs) == 0:
                continue
            if len(xs) > int(cfg["samples_per_pair"]):
                pick = rng.choice(len(xs), size=int(cfg["samples_per_pair"]),
                                  replace=False)
                xs, ys = xs[pick], ys[pick]
            kj = np.asarray(source_view["K"], dtype=np.float64)
            kj_t = np.asarray(source_view["T_world_to_cam"], dtype=np.float64)
            x = (xs + 0.5 - kj[0, 2]) * depth[ys, xs] / kj[0, 0]
            y = (ys + 0.5 - kj[1, 2]) * depth[ys, xs] / kj[1, 1]
            z = depth[ys, xs]
            corrected = scales.get(source_name, 1.0) * z + offsets.get(source_name, 0.0)
            cam = np.stack([x / z * corrected, y / z * corrected, corrected], axis=1)
            world = (cam - kj_t[:3, 3]) @ kj_t[:3, :3]
            cam_k = world @ kk_t[:3, :3].T + kk_t[:3, 3]
            z_pred = cam_k[:, 2]
            valid = z_pred > 1e-6
            if not valid.any():
                continue
            u = kk[0, 0] * cam_k[:, 0] / z_pred + kk[0, 2]
            v = kk[1, 1] * cam_k[:, 1] / z_pred + kk[1, 2]
            ui = np.rint(u).astype(np.int64)
            vi = np.rint(v).astype(np.int64)
            h, w = depth_target.shape
            ok = (valid & (ui >= 0) & (ui < w) & (vi >= 0) & (vi < h))
            if not ok.any():
                continue
            ui, vi, zok = ui[ok], vi[ok], z_pred[ok]
            observed = depth_target[vi, ui].astype(np.float64)
            keep = (np.isfinite(observed) & (observed > 1e-6)
                    & discontinuities[vi, ui])
            if keep.any():
                raw_out.append(observed[keep])
                pred_out.append(zok[keep])
        if not raw_out:
            return np.empty(0), np.empty(0)
        return np.concatenate(raw_out), np.concatenate(pred_out)

    def _fit_round(initial_scales: dict[str, float],
                   rounds: int) -> dict[str, Any]:
        # Cross-view predictions use the metric visual-hull / pairwise scales as
        # a fixed reference; each view is fitted once and only accepted when it
        # improves the median cross-view residual.  This keeps the offsets from
        # drifting to their bounds on noisy views.
        scales = {name: float(initial_scales.get(name, 1.0)) for name in names}
        offsets = {name: 0.0 for name in names}
        per_view: dict[str, Any] = {}
        rng = np.random.default_rng(seed)
        fixed_offsets = {name: 0.0 for name in names}
        for target_name in names:
            raw_d, predicted = _cross_view_samples(target_name, scales,
                                                   fixed_offsets, rng)
            base_scale = float(scales.get(target_name, 1.0))
            if len(raw_d) >= int(cfg["min_valid_pixels"]):
                baseline_residual = float(np.median(
                    np.abs(predicted - base_scale * raw_d)))
            else:
                baseline_residual = None
            low_fraction, high_fraction = cfg.get("scale_fraction_bounds", [0.7, 1.3])
            fit = fit_scale_offset(
                raw_d, predicted,
                truncation_start=float(cfg["truncation_start_m"]),
                truncation_end=float(cfg["truncation_end_m"]),
                iterations=int(cfg["iterations"]),
                min_samples=int(cfg["min_valid_pixels"]),
                scale_bounds=(base_scale * float(low_fraction),
                              base_scale * float(high_fraction)),
                offset_bounds=tuple(cfg["offset_bounds_m"]))
            offset_limit = float(max(abs(cfg["offset_bounds_m"][0]),
                                     abs(cfg["offset_bounds_m"][1])))
            at_bound = (fit is not None
                        and abs(float(fit["offset"])) >= offset_limit - 1e-6)
            clear_improvement = (fit is not None and baseline_residual is not None
                                 and fit["median_abs_residual_m"]
                                 <= baseline_residual * 0.75)
            small_offset = fit is not None and abs(float(fit["offset"])) <= 0.025
            if (fit is None or baseline_residual is None
                    or at_bound or not clear_improvement or not small_offset):
                per_view[target_name] = {
                    "fallback": "kept_initial_scale",
                    "pixels": int(len(raw_d)),
                    "initial_scale": base_scale,
                    "baseline_residual_m": baseline_residual,
                    "at_bound": at_bound,
                    "fit": fit,
                }
            else:
                scales[target_name] = fit["scale"]
                offsets[target_name] = fit["offset"]
                per_view[target_name] = fit
        return {"scales": scales, "offsets": offsets, "views": per_view}

    fitted = _fit_round(init["scales"], int(cfg["consistent_rounds"]))
    return {
        "scales": fitted["scales"],
        "offsets": fitted["offsets"],
        "method": "annealed_scale_offset",
        "init": init["init"],
        "refined_bbox": bool(auto_bbox),
        "views": fitted["views"],
        "hull_points": init.get("hull_points"),
        "truncation": {"start_m": float(cfg["truncation_start_m"]),
                       "end_m": float(cfg["truncation_end_m"]),
                       "iterations": int(cfg["iterations"]),
                       "rounds": int(cfg["consistent_rounds"])},
        "ratios": init["scales"],
        "pairs": pairwise.get("pairs", {}),
    }
