"""Phase 6 P4: observed-pixel <-> rendered-geom alignment.

Phase 5 sampled observed RGB under *rendered* geom masks; when geometry and
pixels are offset (mask/geometry misalignment) those samples contain adjacent
surfaces or background, so the appearance consistency gate rejected every
material candidate.  This module aligns observed pixels to rendered geoms in
3D instead:

1. back-project each observed pixel with the (free-object calibrated) scene
   depth into world coordinates;
2. project that world point into every view and look up the rendered geom id
   and depth at the projected pixel;
3. accept a geom vote when the projected depth and rendered depth agree
   within ``depth_tolerance_m``; the geom with the most consistent votes wins.

The result is per-geom, per-view observed RGB samples that do not depend on
the rendered mask pixel footprint.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np


def _calibrated_observed_depths(scene_input: Path,
                                cameras: Mapping[str, Any]
                                ) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    from p2s.measurement.scene_fixtures import calibrate_depth_from_free_objects

    calibration = calibrate_depth_from_free_objects(
        scene_input, cameras, loose_color_fallback=True)
    scales = calibration.get("scales") or {}
    depths = {}
    for view in cameras.get("views") or []:
        name = str(view["name"])
        path = scene_input / "depth" / f"{name}.npy"
        if path.exists():
            depths[name] = (np.load(path).astype(np.float64)
                            * float(scales.get(name, 1.0)))
    return depths, calibration


def _project(points_world: np.ndarray, view: Mapping[str, Any]
             ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    t = np.asarray(view["T_world_to_cam"], dtype=float)
    k = np.asarray(view["K"], dtype=float)
    cam = points_world @ t[:3, :3].T + t[:3, 3]
    z = cam[:, 2]
    positive = z > 1e-6
    u = np.full(len(points_world), -1.0)
    v = np.full(len(points_world), -1.0)
    u[positive] = k[0, 0] * cam[positive, 0] / z[positive] + k[0, 2]
    v[positive] = k[1, 1] * cam[positive, 1] / z[positive] + k[1, 2]
    return u, v, z


def align_observed_pixels_to_geoms(
        observed_rgb: Mapping[str, np.ndarray],
        scene_input: str | Path,
        cameras: Mapping[str, Any] | str | Path,
        rendered: Mapping[str, Any],
        geom_ids_allowed: Sequence[int] | set[int] | None = None,
        *, stride: int = 3,
        depth_tolerance_m: float = 0.07,
        min_votes: int = 1,
        max_points_per_view: int = 12000) -> dict[str, Any]:
    """Return ``{geom_id: {view: observed RGB pixels (N,3)}}`` plus diagnostics."""
    scene_input = Path(scene_input)
    if isinstance(cameras, (str, Path)):
        cameras = json.loads(Path(cameras).read_text(encoding="utf-8"))
    obs_depths, calibration = _calibrated_observed_depths(scene_input, cameras)
    views = list(cameras.get("views") or [])
    rendered_depth = rendered.get("depth") or {}
    rendered_seg = rendered.get("segmentation") or {}
    allowed = (set(int(v) for v in geom_ids_allowed)
               if geom_ids_allowed is not None else None)
    # Pre-index rendered geom ids and depths per view.
    target_data = []
    for view in views:
        name = str(view["name"])
        seg = rendered_seg.get(name)
        depth = rendered_depth.get(name)
        if seg is None or depth is None:
            continue
        geom_map = seg[..., 0] if np.ndim(seg) == 3 else seg
        target_data.append((view, np.asarray(geom_map), np.asarray(depth,
                                                                    dtype=float)))
    result: dict[str, dict[str, np.ndarray]] = {}
    diagnostics: dict[str, Any] = {"views": {}, "calibration": calibration}
    rng = np.random.default_rng(0)
    for view in views:
        name = str(view["name"])
        rgb_image = observed_rgb.get(name)
        depth = obs_depths.get(name)
        if rgb_image is None or depth is None:
            continue
        rgb = np.asarray(rgb_image, dtype=np.float32)
        height, width = depth.shape
        valid = np.isfinite(depth) & (depth > 0.05)
        ys, xs = np.nonzero(valid)
        if len(xs) == 0:
            continue
        # Deterministic uniform subsample over the valid frame.
        if stride > 1:
            keep_step = (ys % stride == 0) & (xs % stride == 0)
            ys, xs = ys[keep_step], xs[keep_step]
        if len(xs) > max_points_per_view:
            pick = rng.choice(len(xs), size=max_points_per_view, replace=False)
            ys, xs = ys[pick], xs[pick]
        if len(xs) == 0:
            continue
        k = np.asarray(view["K"], dtype=float)
        t = np.asarray(view["T_world_to_cam"], dtype=float)
        rotation = t[:3, :3]
        z = depth[ys, xs]
        x = (xs + 0.5 - k[0, 2]) * z / k[0, 0]
        y = (ys + 0.5 - k[1, 2]) * z / k[1, 1]
        cam_points = np.stack([x, y, z], axis=1)
        world = (cam_points - t[:3, 3]) @ rotation
        votes = np.zeros((len(world), 0), dtype=np.uint8)
        geom_index: dict[int, int] = {}
        vote_counts: list[np.ndarray] = []
        for target_view, geom_map, r_depth in target_data:
            u, v, z_proj = _project(world, target_view)
            height_t, width_t = geom_map.shape
            ui = np.rint(u).astype(np.int64)
            vi = np.rint(v).astype(np.int64)
            ok = ((z_proj > 0.05) & (ui >= 0) & (ui < width_t)
                  & (vi >= 0) & (vi < height_t))
            if not ok.any():
                continue
            idx = np.nonzero(ok)[0]
            geom_at = geom_map[vi[idx], ui[idx]].astype(np.int64)
            depth_at = r_depth[vi[idx], ui[idx]]
            consistent = (np.isfinite(depth_at) & (depth_at > 0.05)
                          & (np.abs(z_proj[idx] - depth_at)
                             <= float(depth_tolerance_m)))
            if allowed is not None:
                consistent &= np.isin(geom_at, list(allowed))
            idx = idx[consistent]
            geom_at = geom_at[consistent]
            if len(idx) == 0:
                continue
            # Accumulate one vote per (point, geom) pair.
            unique = np.unique(np.stack([idx, geom_at], axis=1), axis=0)
            for point_i, geom_id in unique:
                gi = geom_index.get(int(geom_id))
                if gi is None:
                    gi = len(geom_index)
                    geom_index[int(geom_id)] = gi
                    vote_counts.append(np.zeros(len(world), dtype=np.uint8))
                vote_counts[gi][int(point_i)] += 1
        if not geom_index:
            diagnostics["views"][name] = {"points": int(len(world)),
                                          "aligned": 0, "geoms": 0}
            continue
        votes = np.stack(vote_counts, axis=1)
        best_index = np.argmax(votes, axis=1)
        best_votes = votes[np.arange(len(world)), best_index]
        matched = best_votes >= int(min_votes)
        inverse = {index: geom_id for geom_id, index in geom_index.items()}
        aligned = 0
        for gi, geom_id in inverse.items():
            mask = matched & (best_index == gi)
            if not mask.any():
                continue
            pixels = rgb[ys[mask], xs[mask]]
            if len(pixels) == 0:
                continue
            result.setdefault(str(int(geom_id)), {})[name] = pixels.astype(np.float32)
            aligned += int(mask.sum())
        diagnostics["views"][name] = {
            "points": int(len(world)), "aligned": aligned,
            "geoms": len({int(geom) for geom in
                          np.unique([inverse[g] for g in best_index[matched]])})
            if matched.any() else 0,
            "multi_view_agreement_fraction": (float(np.mean(best_votes >= 2))
                                              if matched.any() else 0.0),
        }
    return {"observed_pixels": result, "diagnostics": diagnostics}


def segment_aligned_pixels(observed_pixels: Mapping[str, Mapping[str, np.ndarray]],
                           *, k: int = 6, seed: int = 0,
                           max_samples: int = 60000) -> dict[str, Any]:
    """Segment all aligned observed pixels into CIELAB regions."""
    from p2s.appearance.segmentation import segment_pixels

    chunks = []
    for per_view in observed_pixels.values():
        for pixels in per_view.values():
            array = np.asarray(pixels, dtype=np.float64).reshape(-1, 3)
            if len(array):
                chunks.append(array)
    if not chunks:
        raise ValueError("no aligned pixels to segment")
    pooled = np.concatenate(chunks, axis=0)
    if len(pooled) > max_samples:
        step = max(1, len(pooled) // max_samples)
        pooled = pooled[::step]
    return segment_pixels(pooled, k=k, seed=seed, max_samples=max_samples)


def geom_region_assignments(observed_pixels: Mapping[str, Mapping[str, np.ndarray]],
                            centers: np.ndarray, *, min_pixels: int = 30
                            ) -> dict[str, Any]:
    """Assign each geom to a CIELAB region using its aligned samples."""
    from p2s.appearance.segmentation import srgb_to_lab

    centers = np.asarray(centers, dtype=float)
    assignments: dict[str, dict[str, Any]] = {}
    for geom_id, per_view in observed_pixels.items():
        chunks = [np.asarray(pixels, dtype=float).reshape(-1, 3)
                  for pixels in per_view.values() if len(pixels)]
        if not chunks:
            continue
        all_pixels = np.concatenate(chunks, axis=0)
        if len(all_pixels) < min_pixels:
            continue
        median_rgb = np.median(all_pixels, axis=0)
        median_lab = srgb_to_lab(median_rgb[None, :])[0]
        region = int(np.argmin(np.sum((centers - median_lab[None, :]) ** 2,
                                      axis=1)))
        assignments[str(geom_id)] = {
            "region": region,
            "median_rgb": [float(v) for v in median_rgb],
            "pixels": int(len(all_pixels)),
            "views": sorted(per_view),
        }
    return {"assignments": assignments,
            "regions": sorted({int(item["region"])
                               for item in assignments.values()})}


def observed_medians_by_geom_view(
        observed_pixels: Mapping[str, Mapping[str, np.ndarray]],
        *, min_pixels: int = 20) -> dict[str, dict[str, list[float]]]:
    out: dict[str, dict[str, list[float]]] = {}
    for geom_id, per_view in observed_pixels.items():
        for view, pixels in per_view.items():
            array = np.asarray(pixels, dtype=float).reshape(-1, 3)
            if len(array) < int(min_pixels):
                continue
            out.setdefault(view, {})[str(geom_id)] = [
                float(v) for v in np.median(array, axis=0)]
    return out
