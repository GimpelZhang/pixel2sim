"""Phase 7 P2: real-domain absolute scale anchors for relative MoGe depth.

Two columns, kept strictly separate:

* **Engineering anchor** - align MoGe relative depth to the metric BOP sensor
  depth with a robust median ratio + iterative MAD trimming.  When no sensor
  depth exists, fall back to a table-plane RANSAC fit plus ``fixture_priors``
  size constraints (feasible-scale interval midpoint).  Sensor depth is used
  only for the engineering column and scoring, never mixed into the
  paper-faithful column.
* **Paper-faithful column** - pure MoGe cross-view alignment
  (``p2s.perception.align.align_scales``); report the scale dispersion
  (IQR / median) and never compare it numerically with the engineering column.

The held-out frame protocol for the F2 gate is leave-one-view-out: fit the
scale on the training views only and score ``|s_est / s_ref - 1|`` on the
held-out view, where ``s_ref`` is that frame's sensor/MoGe ratio.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_PRIORS = ROOT / "configs" / "fixture_priors.yaml"

MIN_VALID_PIXELS = 200
SCALE_BOUNDS = (0.05, 20.0)
MAD_MULTIPLIER = 3.0
TRIM_ITERATIONS = 5


# --------------------------------------------------------------------------
# sensor depth channel
# --------------------------------------------------------------------------

def load_sensor_depth(scene_dir: str | Path
                      ) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    scene_dir = Path(scene_dir)
    meta_path = scene_dir / "sensor_depth_meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) \
        if meta_path.exists() else {}
    depths: dict[str, np.ndarray] = {}
    depth_root = scene_dir / "sensor_depth"
    if depth_root.is_dir():
        for path in sorted(depth_root.glob("*.npy")):
            depths[path.stem] = np.load(path).astype(np.float32)
    return depths, meta


def _pair_depths(moge: np.ndarray, sensor: np.ndarray,
                 mask: np.ndarray | None = None
                 ) -> tuple[np.ndarray, np.ndarray]:
    moge = np.asarray(moge, dtype=np.float64)
    sensor = np.asarray(sensor, dtype=np.float64)
    valid = (np.isfinite(moge) & np.isfinite(sensor)
             & (moge > 0.05) & (sensor > 0.05) & (sensor < 5.0))
    if mask is not None:
        valid &= np.asarray(mask, dtype=bool)
    return moge[valid], sensor[valid]


def robust_ratio(moge: np.ndarray, sensor: np.ndarray, *,
                 mask: np.ndarray | None = None,
                 iterations: int = TRIM_ITERATIONS,
                 mad_multiplier: float = MAD_MULTIPLIER,
                 min_valid_pixels: int = MIN_VALID_PIXELS
                 ) -> dict[str, Any]:
    """Robust ``sensor / moge`` scale with iterative MAD trimming."""
    m, s = _pair_depths(moge, sensor, mask)
    n = int(len(m))
    if n < min_valid_pixels:
        return {"scale": None, "samples": n, "inliers": 0,
                "reason": f"too few valid pixels: {n} < {min_valid_pixels}"}
    ratio = s / m
    ratio = ratio[np.isfinite(ratio) & (ratio > SCALE_BOUNDS[0])
                  & (ratio < SCALE_BOUNDS[1])]
    if len(ratio) < min_valid_pixels:
        return {"scale": None, "samples": int(len(ratio)), "inliers": 0,
                "reason": "too few in-range ratios"}
    scale = float(np.median(ratio))
    inliers = ratio
    for _ in range(max(1, int(iterations))):
        median = float(np.median(inliers))
        mad = float(np.median(np.abs(inliers - median)))
        spread = max(1e-9, mad_multiplier * 1.4826 * mad)
        keep = np.abs(inliers - median) <= spread
        if keep.sum() < min_valid_pixels:
            break
        if keep.all():
            scale = median
            break
        inliers = inliers[keep]
        scale = float(np.median(inliers))
    return {
        "scale": float(scale),
        "samples": n,
        "inliers": int(len(inliers)),
        "inlier_fraction": float(len(inliers) / max(n, 1)),
        "residual_mad": float(np.median(np.abs(inliers - scale))),
    }


def sensor_reference_scales(scene_dir: str | Path,
                            cameras: Mapping[str, Any] | None = None
                            ) -> dict[str, dict[str, Any]]:
    """Per-view ``s_ref = median(sensor / MoGe)`` on observed depth pixels."""
    scene_dir = Path(scene_dir)
    sensor_depths, meta = load_sensor_depth(scene_dir)
    if cameras is None:
        cameras = json.loads((scene_dir / "cameras.json").read_text(encoding="utf-8"))
    out: dict[str, dict[str, Any]] = {}
    for view in cameras.get("views") or []:
        name = str(view["name"])
        sensor = sensor_depths.get(name)
        moge_path = scene_dir / "depth" / f"{name}.npy"
        if sensor is None or not moge_path.exists():
            continue
        moge = np.load(moge_path).astype(np.float32)
        if sensor.shape != moge.shape:
            continue
        robust = robust_ratio(moge, sensor)
        if robust.get("scale") is None:
            continue
        out[name] = {"view": name, **robust,
                     "unit_source": meta.get("unit", "m")}
    return out


# --------------------------------------------------------------------------
# engineering anchor: sensor-depth alignment (fit / score disjoint views)
# --------------------------------------------------------------------------

def fit_sensor_scale(scene_dir: str | Path, fit_views: Sequence[str],
                     cameras: Mapping[str, Any] | None = None,
                     *, refs: Mapping[str, Mapping[str, Any]] | None = None
                     ) -> dict[str, Any]:
    """Fit one scene-level scale from the training views' robust ratios."""
    refs = (refs if refs is not None
            else sensor_reference_scales(scene_dir, cameras))
    values = [float(refs[name]["scale"]) for name in fit_views
              if name in refs and refs[name].get("scale") is not None]
    if not values:
        return {"scale": None, "fit_views": [], "reason": "no sensor ratios"}
    arr = np.asarray(values, dtype=float)
    for _ in range(TRIM_ITERATIONS):
        median = float(np.median(arr))
        mad = float(np.median(np.abs(arr - median)))
        keep = np.abs(arr - median) <= max(1e-9, MAD_MULTIPLIER * 1.4826 * mad)
        if keep.sum() < 1 or keep.all():
            break
        arr = arr[keep]
    return {
        "scale": float(np.median(arr)),
        "fit_views": [name for name in fit_views if name in refs],
        "n_views": int(len(values)),
        "trimmed_views": int(len(arr)),
        "per_view_scales": {name: refs[name]["scale"] for name in fit_views
                            if name in refs},
    }


def leave_one_view_out_sensor(scene_dir: str | Path,
                              cameras: Mapping[str, Any] | None = None
                              ) -> dict[str, Any]:
    scene_dir = Path(scene_dir)
    if cameras is None:
        cameras = json.loads((scene_dir / "cameras.json").read_text(encoding="utf-8"))
    refs = sensor_reference_scales(scene_dir, cameras)
    names = sorted(refs)
    rows = []
    errors = []
    for held in names:
        train = [name for name in names if name != held]
        fit = fit_sensor_scale(scene_dir, train, cameras=cameras, refs=refs)
        if fit.get("scale") is None:
            continue
        s_est = float(fit["scale"])
        s_ref = float(refs[held]["scale"])
        error = abs(s_est / s_ref - 1.0) if s_ref else None
        rows.append({"view": held, "s_est": s_est, "s_ref": s_ref,
                     "rel_error": error})
        if error is not None:
            errors.append(error)
    return {
        "scene_id": scene_dir.name,
        "scheme": "leave_one_view_out",
        "views": rows,
        "median_rel_error": float(np.median(errors)) if errors else None,
        "max_rel_error": float(max(errors)) if errors else None,
        "n_views": len(rows),
    }


# --------------------------------------------------------------------------
# paper-faithful column: pure MoGe cross-view alignment dispersion
# --------------------------------------------------------------------------

def paper_faithful_dispersion(scene_dir: str | Path,
                              cameras: Mapping[str, Any] | None = None
                              ) -> dict[str, Any]:
    from p2s.perception.align import align_scales

    scene_dir = Path(scene_dir)
    if cameras is None:
        cameras = json.loads((scene_dir / "cameras.json").read_text(encoding="utf-8"))
    views = list(cameras.get("views") or [])
    depths: dict[str, np.ndarray] = {}
    masks: dict[str, np.ndarray] = {}
    for view in views:
        name = str(view["name"])
        path = scene_dir / "depth" / f"{name}.npy"
        if not path.exists():
            continue
        depth = np.load(path).astype(np.float32)
        depths[name] = depth
        masks[name] = np.isfinite(depth) & (depth > 0.05)
    views = [view for view in views if str(view["name"]) in depths]
    if len(views) < 2:
        return {"scene_id": scene_dir.name, "method": "pure_moge_cross_view",
                "scales": {}, "iqr_over_median": None,
                "reason": "fewer than two views"}
    result = align_scales(depths, views, masks)
    values = np.asarray([result["scales"][str(view["name"])]
                         for view in views], dtype=float)
    median = float(np.median(values))
    q25, q75 = np.percentile(values, [25, 75])
    iqr = float(q75 - q25)
    return {
        "scene_id": scene_dir.name,
        "method": "pure_moge_cross_view",
        "scales": {str(k): float(v) for k, v in result["scales"].items()},
        "median": median,
        "iqr": iqr,
        "iqr_over_median": float(iqr / median) if median else None,
        "note": ("relative scales only (no absolute metric anchor); "
                 "dispersion reported, not compared with engineering column"),
    }


# --------------------------------------------------------------------------
# fallback anchor: table plane RANSAC + fixture priors
# --------------------------------------------------------------------------

def _backproject(depth: np.ndarray, view: Mapping[str, Any]
                 ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    k = np.asarray(view["K"], dtype=float)
    t = np.asarray(view["T_world_to_cam"], dtype=float)
    height, width = depth.shape
    yy, xx = np.mgrid[0:height, 0:width]
    valid = np.isfinite(depth) & (depth > 0.05)
    ys, xs = np.nonzero(valid)
    z = depth[ys, xs].astype(np.float64)
    cam = np.stack([(xs + 0.5 - k[0, 2]) * z / k[0, 0],
                    (ys + 0.5 - k[1, 2]) * z / k[1, 1], z], axis=1)
    world = (cam - t[:3, 3]) @ t[:3, :3]
    return world, ys, xs


def table_plane_ransac(points: np.ndarray, *, iterations: int = 200,
                       inlier_threshold_rel: float = 0.008,
                       seed: int = 0) -> dict[str, Any] | None:
    """Dominant plane (normal, d) with ``normal . p + d = 0`` in world."""
    points = np.asarray(points, dtype=float)
    if len(points) < 100:
        return None
    rng = np.random.default_rng(seed)
    sub = points[rng.choice(len(points), min(len(points), 4000),
                            replace=False)]
    median_radius = float(np.median(
        np.linalg.norm(sub - np.median(sub, axis=0), axis=1)))
    threshold = max(1e-4, inlier_threshold_rel * median_radius)
    best = None
    for _ in range(int(iterations)):
        p0, p1, p2 = sub[rng.choice(len(sub), 3, replace=False)]
        normal = np.cross(p1 - p0, p2 - p0)
        norm = float(np.linalg.norm(normal))
        if norm < 1e-9:
            continue
        normal /= norm
        d = -float(normal @ p0)
        inliers = int((np.abs(sub @ normal + d) < threshold).sum())
        if best is None or inliers > best[0]:
            best = (inliers, normal, d)
    if best is None:
        return None
    _count, normal, d = best
    mask = np.abs(points @ normal + d) < threshold
    if int(mask.sum()) < 50:
        return None
    inside = points[mask]
    centroid = inside.mean(axis=0)
    _u, _s, vh = np.linalg.svd(inside - centroid, full_matrices=False)
    normal = vh[2]
    norm = float(np.linalg.norm(normal))
    if norm < 1e-9:
        return None
    normal = normal / norm
    d = -float(normal @ centroid)
    return {"normal": normal, "d": d, "threshold": threshold,
            "inlier_fraction": float(mask.sum() / len(points))}


def _load_tabletop_priors(priors_path: str | Path | None = None) -> dict[str, Any]:
    import yaml

    path = Path(priors_path) if priors_path else DEFAULT_PRIORS
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    categories = data.get("categories") or {}
    return {name: value for name, value in categories.items()
            if "tabletop" in (value.get("pose") or [])
            and value.get("extent_m")}


def _view_object_dims(depth: np.ndarray, view: Mapping[str, Any], *,
                      margin_rel: float = 0.02,
                      min_area_px: int = 250,
                      max_extent_rel: float = 0.60
                      ) -> list[list[float]]:
    from scipy import ndimage

    height, width = depth.shape
    world, ys, xs = _backproject(depth, view)
    if len(world) < 100:
        return []
    plane = table_plane_ransac(world)
    if plane is None or plane["inlier_fraction"] < 0.10:
        return []
    normal = plane["normal"]
    d = float(plane["d"])
    t = np.asarray(view["T_world_to_cam"], dtype=float)
    eye = -t[:3, :3].T @ t[:3, 3]
    eye_signed = float(eye @ normal + d)
    side = 1.0 if eye_signed > 0 else -1.0
    signed = (world @ normal + d) * side
    fg = signed > max(4.0 * float(plane["threshold"]),
                      margin_rel * abs(eye_signed))
    if int(fg.sum()) < min_area_px:
        return []
    mask = np.zeros((height, width), dtype=bool)
    mask[ys[fg], xs[fg]] = True
    mask = ndimage.binary_closing(mask, iterations=2)
    labels, count = ndimage.label(mask)
    basis = np.cross(normal, [0.0, 1.0, 0.0])
    if np.linalg.norm(basis) < 1e-6:
        basis = np.cross(normal, [1.0, 0.0, 0.0])
    basis = basis / np.linalg.norm(basis)
    basis_b = np.cross(normal, basis)
    dims_out: list[list[float]] = []
    max_extent = max_extent_rel * abs(eye_signed)
    for label in range(1, count + 1):
        component = labels == label
        area = int(component.sum())
        if area < min_area_px:
            continue
        points = world[component[ys, xs]]
        if len(points) < 100:
            continue
        proj_a = points @ basis
        proj_b = points @ basis_b
        proj_n = points @ normal
        dims = sorted([
            float(np.percentile(proj_a, 98) - np.percentile(proj_a, 2)),
            float(np.percentile(proj_b, 98) - np.percentile(proj_b, 2)),
            float(np.percentile(proj_n, 98) - np.percentile(proj_n, 2)),
        ], reverse=True)
        if dims[0] > max_extent:
            continue
        dims_out.append(dims)
    return dims_out


def feasible_scale_interval(dims_list: Sequence[Sequence[float]],
                            priors: Mapping[str, Any] | None = None
                            ) -> tuple[float, float]:
    """Intersection of scales under which every measured object fits a prior."""
    priors = priors if priors is not None else _load_tabletop_priors()
    low, high = 0.0, float("inf")
    for dims in dims_list:
        dmax, dmid, dmin = (max(float(v), 1e-6) for v in dims[:3])
        intervals = []
        for value in priors.values():
            extent = value.get("extent_m")
            height = value.get("height_m") or [0.01, 0.5]
            if not extent:
                continue
            slo = max(float(extent[0]) / dmax,
                      0.5 * float(extent[0]) / dmid,
                      float(height[0]) / dmin)
            shi = min(float(extent[1]) / dmax,
                      float(extent[1]) / dmid,
                      float(height[1]) / dmin)
            if slo <= shi:
                intervals.append((slo, shi))
        if not intervals:
            continue
        merged: list[tuple[float, float]] = []
        for a, b in sorted(intervals):
            if merged and a <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], b))
            else:
                merged.append((a, b))
        current = [(low, high)] if math.isfinite(high) else [(0.0, float("inf"))]
        updated = []
        for glo, ghi in current:
            for a, b in merged:
                lo = max(glo, a)
                hi = min(ghi, b)
                if lo <= hi:
                    updated.append((lo, hi))
        if not updated:
            continue
        low = min(item[0] for item in updated)
        high = max(item[1] for item in updated)
    return float(low), float(high)


def fallback_scale(scene_dir: str | Path, fit_views: Sequence[str],
                   cameras: Mapping[str, Any] | None = None,
                   priors: Mapping[str, Any] | None = None
                   ) -> dict[str, Any]:
    """Table-plane + fixture-prior fallback scale from the training views."""
    scene_dir = Path(scene_dir)
    if cameras is None:
        cameras = json.loads((scene_dir / "cameras.json").read_text(encoding="utf-8"))
    by_name = {str(view["name"]): view for view in cameras.get("views") or []}
    dims_list: list[list[float]] = []
    per_view: dict[str, int] = {}
    for name in fit_views:
        view = by_name.get(str(name))
        path = scene_dir / "depth" / f"{name}.npy"
        if view is None or not path.exists():
            continue
        depth = np.load(path).astype(np.float32)
        dims = _view_object_dims(depth, view)
        per_view[str(name)] = len(dims)
        dims_list.extend(dims)
    if not dims_list:
        return {"scale": None, "lo": None, "hi": None,
                "components": 0, "per_view_components": per_view,
                "reason": "no foreground components"}
    priors = priors if priors is not None else _load_tabletop_priors()
    low, high = feasible_scale_interval(dims_list, priors)
    if not (0.0 < low <= high < float("inf")):
        return {"scale": None, "lo": low if low > 0 else None,
                "hi": high if math.isfinite(high) else None,
                "components": len(dims_list), "per_view_components": per_view,
                "reason": "empty feasible interval"}
    scale = math.sqrt(low * high)
    return {"scale": float(scale), "lo": float(low), "hi": float(high),
            "components": len(dims_list),
            "per_view_components": per_view}


def leave_one_view_out_fallback(scene_dir: str | Path,
                                cameras: Mapping[str, Any] | None = None,
                                priors: Mapping[str, Any] | None = None
                                ) -> dict[str, Any]:
    """Withhold sensor depth from the anchor; score against withheld s_ref."""
    scene_dir = Path(scene_dir)
    if cameras is None:
        cameras = json.loads((scene_dir / "cameras.json").read_text(encoding="utf-8"))
    refs = sensor_reference_scales(scene_dir, cameras)
    names = sorted(refs)
    priors = priors if priors is not None else _load_tabletop_priors()
    by_name = {str(view["name"]): view for view in cameras.get("views") or []}
    dims_by_view: dict[str, list[list[float]]] = {}
    for name in names:
        view = by_name.get(name)
        path = scene_dir / "depth" / f"{name}.npy"
        if view is None or not path.exists():
            continue
        dims_by_view[name] = _view_object_dims(
            np.load(path).astype(np.float32), view)
    rows = []
    errors = []
    for held in names:
        train = [name for name in names if name != held]
        train_dims = [dims for name in train
                      for dims in dims_by_view.get(name, [])]
        if not train_dims:
            continue
        low, high = feasible_scale_interval(train_dims, priors)
        if not (0.0 < low <= high < float("inf")):
            continue
        fit = {"scale": math.sqrt(low * high), "lo": low, "hi": high}
        s_est = float(fit["scale"])
        s_ref = float(refs[held]["scale"])
        error = abs(s_est / s_ref - 1.0) if s_ref else None
        rows.append({"view": held, "s_est": s_est, "s_ref": s_ref,
                     "feasible": [fit.get("lo"), fit.get("hi")],
                     "rel_error": error})
        if error is not None:
            errors.append(error)
    return {
        "scene_id": scene_dir.name,
        "scheme": "leave_one_view_out_no_sensor",
        "sensor_used_by_anchor": False,
        "views": rows,
        "median_rel_error": float(np.median(errors)) if errors else None,
        "max_rel_error": float(max(errors)) if errors else None,
        "n_views": len(rows),
    }


# --------------------------------------------------------------------------
# measurement-chain integration
# --------------------------------------------------------------------------

def anchored_depth_maps(scene_dir: str | Path,
                        cameras: Mapping[str, Any] | None = None,
                        depths: Mapping[str, np.ndarray] | None = None
                        ) -> dict[str, Any]:
    """Return metric-anchored depth maps and diagnostics for a scene input.

    Sensor-depth alignment is preferred; without sensor depth the table-plane
    + fixture-prior fallback scale is applied to every view.
    """
    scene_dir = Path(scene_dir)
    if cameras is None:
        cameras = json.loads((scene_dir / "cameras.json").read_text(encoding="utf-8"))
    if depths is None:
        depths = {}
        for view in cameras.get("views") or []:
            name = str(view["name"])
            path = scene_dir / "depth" / f"{name}.npy"
            if path.exists():
                depths[name] = np.load(path).astype(np.float32)
    sensor_depths, meta = load_sensor_depth(scene_dir)
    if sensor_depths:
        scales: dict[str, float] = {}
        diagnostics: dict[str, Any] = {}
        for name, depth in depths.items():
            sensor = sensor_depths.get(name)
            if sensor is not None and sensor.shape == depth.shape:
                robust = robust_ratio(depth, sensor)
                if robust.get("scale") is not None:
                    scales[name] = float(robust["scale"])
                    diagnostics[name] = robust
        if scales:
            default = float(np.median(list(scales.values())))
            out = {}
            for name, depth in depths.items():
                scale = float(scales.get(name, default))
                out[name] = (np.asarray(depth, dtype=np.float32) * scale).astype(np.float32)
            return {"depths": out, "method": "sensor_depth_alignment",
                    "scales": scales, "default_scale": default,
                    "diagnostics": diagnostics, "meta": meta}
    fallback = fallback_scale(scene_dir, sorted(depths), cameras=cameras)
    scale = fallback.get("scale")
    if scale is None:
        return {"depths": {k: np.asarray(v, dtype=np.float32)
                           for k, v in depths.items()},
                "method": "unanchored", "scales": {}, "fallback": fallback}
    out = {name: (np.asarray(depth, dtype=np.float32) * float(scale)).astype(np.float32)
           for name, depth in depths.items()}
    return {"depths": out, "method": "table_plane_plus_fixture_priors",
            "scales": {name: float(scale) for name in depths},
            "default_scale": float(scale), "fallback": fallback}
