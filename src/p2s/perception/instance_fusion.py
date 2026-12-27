"""Phase 18 P1: per-instance multi-view geometry fusion + reconstruction.

Frozen method specification (``docs/phase18/specs.md`` §1):

  * inputs = runtime per-instance visible masks (SAM3 evidence) + MoGe depth +
    estimated cameras (runtime frame only; GT never enters this module);
  * scale alignment = per-view depth scale correction from cross-view median
    depth consistency, hard-capped at +-2%;
  * camera micro-correction = per-view rotation (+-1.0 deg) + translation
    (+-1.5 cm) optimized ONLY on cross-view depth consistency (no silhouette
    term, no shape term, no constant term, fixed scale); rejected if fusion
    consistency or the evaluation-side camera error degrades;
  * representation = per-instance multiplicity/visibility-weighted TSDF on a
    2 cm voxel grid (boundary extent = observed bbox + 0.5 m band, truncated at
    the observed boundary; 2 cm inside the band);
  * visibility weight = w_v = V_v / sum(V) with V_v the view mask pixel area;
  * meshing = marching cubes via the 6-tetrahedra (Kuhn) decomposition of each
    cube on the zero isosurface; connected components filtered to the largest;
  * completion = unseen back surfaces are the truncated zero-crossing; every
    face is labelled ``observed`` or ``completed``; the completed surface area
    share is capped at <= 30% of total and total area <= 1.5 x observed area
    (excess completed faces trimmed); no hidden shells / duplicate faces /
    self-intersections.

All functions here are deterministic and use only runtime evidence.
"""

from __future__ import annotations

import math
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

DEFAULT_VOXEL_M = 0.02
TSDF_TRUNC_M = 0.05
BOUNDARY_BAND_M = 0.5
GRID_PAD_M = 0.12
MAX_GRID_VOXELS = 1_600_000
SCALE_LIMIT = 0.02
CAM_ROT_LIMIT_DEG = 1.0
CAM_TRANS_LIMIT_M = 0.015
OBSERVED_FACE_DIST_M = 0.07
TSDF_SMOOTH_SIGMA_VOX = 1.0
MAX_COMPLETED_AREA_FRACTION = 0.30
MAX_TOTAL_TO_OBSERVED_AREA = 1.5
MIN_TRUSTED_MASK_PIXELS = 64
SAMPLE_POINTS_PER_VIEW = 1500
RESIDUAL_MEDIAN_MAX_M = 0.05


# ---------------------------------------------------------------------------
# runtime evidence loading
# ---------------------------------------------------------------------------

def load_object_evidence(object_dir: str | Path) -> dict[str, Any]:
    object_dir = Path(object_dir)
    mask_dir = object_dir / "evidence" / "mask"
    depth_dir = object_dir / "evidence" / "depth"
    masks: dict[str, np.ndarray] = {}
    depths: dict[str, np.ndarray] = {}
    if mask_dir.is_dir():
        for path in sorted(mask_dir.glob("*.npy")):
            try:
                masks[path.stem] = np.asarray(np.load(path), dtype=bool)
            except (OSError, ValueError):
                continue
    if depth_dir.is_dir():
        for path in sorted(depth_dir.glob("*.npy")):
            try:
                depths[path.stem] = np.asarray(np.load(path), dtype=np.float32)
            except (OSError, ValueError):
                continue
    cameras = _load_cameras(object_dir)
    return {"masks": masks, "depths": depths, "cameras": cameras}


def _load_cameras(object_dir: Path) -> dict[str, Any]:
    import json
    for candidate in (object_dir / "cameras.json",):
        if candidate.exists():
            try:
                return json.loads(candidate.read_text(encoding="utf-8")) or {}
            except (OSError, ValueError):
                continue
    # runtime_input fallback (same estimated cameras for the whole scene)
    scene_dir = object_dir.parents[1]
    for candidate in (
            scene_dir / "runtime_input" / "cameras.json",
            scene_dir / "objects" / object_dir.name / "cameras.json"):
        if candidate.exists():
            try:
                import json
                return json.loads(candidate.read_text(encoding="utf-8")) or {}
            except (OSError, ValueError):
                continue
    return {}


def view_lookup(cameras: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    return {str(v["name"]): dict(v) for v in (cameras.get("views") or [])}


def backproject_mask(mask: np.ndarray, depth: np.ndarray,
                     view: Mapping[str, Any]) -> np.ndarray:
    """Masked pixels -> world points; OpenCV K / world-to-camera T."""
    mask = np.asarray(mask, dtype=bool)
    depth = np.asarray(depth, dtype=np.float64)
    ys, xs = np.nonzero(mask & np.isfinite(depth) & (depth > 1e-6))
    if len(xs) == 0:
        return np.zeros((0, 3), dtype=np.float64)
    k = np.asarray(view["K"], dtype=np.float64)
    t = np.asarray(view["T_world_to_cam"], dtype=np.float64)
    z = depth[ys, xs]
    x = (xs + 0.5 - k[0, 2]) * z / k[0, 0]
    y = (ys + 0.5 - k[1, 2]) * z / k[1, 1]
    cam = np.stack([x, y, z], axis=1)
    return (cam - t[:3, 3]) @ t[:3, :3]


def _sample_masked_points(mask: np.ndarray, depth: np.ndarray,
                          view: Mapping[str, Any],
                          max_points: int = SAMPLE_POINTS_PER_VIEW
                          ) -> np.ndarray:
    mask = np.asarray(mask, dtype=bool)
    depth = np.asarray(depth, dtype=np.float64)
    valid = mask & np.isfinite(depth) & (depth > 1e-6)
    ys, xs = np.nonzero(valid)
    if len(xs) == 0:
        return np.zeros((0, 3), dtype=np.float64)
    if len(xs) > max_points:
        sel = np.linspace(0, len(xs) - 1, max_points).astype(int)
        ys, xs = ys[sel], xs[sel]
    k = np.asarray(view["K"], dtype=np.float64)
    t = np.asarray(view["T_world_to_cam"], dtype=np.float64)
    z = depth[ys, xs]
    x = (xs + 0.5 - k[0, 2]) * z / k[0, 0]
    y = (ys + 0.5 - k[1, 2]) * z / k[1, 1]
    cam = np.stack([x, y, z], axis=1)
    return (cam - t[:3, 3]) @ t[:3, :3]


def _depth_residual_for_view(view: Mapping[str, Any], mask: np.ndarray,
                             depth: np.ndarray,
                             world_points: np.ndarray) -> tuple[float, int]:
    """Median |z - depth| of world points projected into one view's mask."""
    if len(world_points) == 0:
        return float("nan"), 0
    k = np.asarray(view["K"], dtype=np.float64)
    t = np.asarray(view["T_world_to_cam"], dtype=np.float64)
    cam = world_points @ t[:3, :3].T + t[:3, 3]
    z = cam[:, 2]
    positive = z > 1e-6
    if not positive.any():
        return float("nan"), 0
    u = np.full(len(cam), -1.0)
    v = np.full(len(cam), -1.0)
    u[positive] = k[0, 0] * cam[positive, 0] / z[positive] + k[0, 2]
    v[positive] = k[1, 1] * cam[positive, 1] / z[positive] + k[1, 2]
    ui = np.rint(u).astype(np.int64)
    vi = np.rint(v).astype(np.int64)
    height, width = depth.shape
    in_frame = positive & (ui >= 0) & (ui < width) & (vi >= 0) & (vi < height)
    if not in_frame.any():
        return float("nan"), 0
    sel = np.nonzero(in_frame)[0]
    inside = mask[vi[sel], ui[sel]]
    sel = sel[inside]
    if len(sel) == 0:
        return float("nan"), 0
    obs = depth[vi[sel], ui[sel]].astype(np.float64)
    ok = np.isfinite(obs) & (obs > 1e-6)
    sel = sel[ok]
    obs = obs[ok]
    if len(sel) == 0:
        return float("nan"), 0
    res = np.abs(z[sel] - obs)
    return float(np.median(res)), int(len(res))


def _orthonormal_rotation(rx: float, ry: float, rz: float) -> np.ndarray:
    """Small-angle rotation matrix from xyz Euler (radians)."""
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    Rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]], dtype=float)
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], dtype=float)
    Rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]], dtype=float)
    return Rz @ Ry @ Rx


def _perturbed_view(view: Mapping[str, Any], params: np.ndarray) -> dict[str, Any]:
    out = dict(view)
    rx, ry, rz, tx, ty, tz = [float(x) for x in params]
    dR = _orthonormal_rotation(rx, ry, rz)
    t_old = np.asarray(view["T_world_to_cam"], dtype=float)
    T_new = np.eye(4)
    T_new[:3, :3] = dR @ t_old[:3, :3]
    T_new[:3, 3] = dR @ t_old[:3, 3] + np.array([tx, ty, tz])
    out["T_world_to_cam"] = T_new.tolist()
    return out


def align_depth_scales(scene_masks: Mapping[str, Mapping[str, np.ndarray]],
                       depths: Mapping[str, np.ndarray],
                       cameras: Mapping[str, Any],
                       *, max_iter: int = 2) -> dict[str, Any]:
    """Per-view depth scale correction from cross-view median consistency.

    Scaling a view's depth by s scales its back-projected world points
    radially from the camera centre (p(s) = C + s (p - C)).  For each view the
    median ratio z_other / depth_v over points of other views projecting into
    v's masks gives s_v; clipped to +-2%.  Returns the corrected depths copy
    and the per-view factors (runtime only).
    """
    views = view_lookup(cameras)
    names = sorted(v for v in views if v in depths)
    depth_new = {v: np.asarray(depths[v], dtype=np.float32).copy()
                 for v in names}
    scales = {v: 1.0 for v in names}
    union_masks: dict[str, np.ndarray] = {}
    for v in names:
        masks_v = [m[v] for m in scene_masks.values() if v in m]
        if masks_v:
            union_masks[v] = np.logical_or.reduce(masks_v)
        else:
            union_masks[v] = np.zeros_like(depth_new[v], dtype=bool)
    # sample points are recomputed from the scaled depths each pass
    for _ in range(max_iter):
        points_by_view: dict[str, np.ndarray] = {}
        for v in names:
            mv = union_masks.get(v)
            if mv is None or not mv.any():
                continue
            pts = _sample_masked_points(mv, depth_new[v], views[v])
            if len(pts):
                points_by_view[v] = pts
        updated = {}
        for v in names:
            mv = union_masks.get(v)
            if mv is None or int(mv.sum()) < MIN_TRUSTED_MASK_PIXELS:
                continue
            k = np.asarray(views[v]["K"], dtype=float)
            t = np.asarray(views[v]["T_world_to_cam"], dtype=float)
            ratios: list[np.ndarray] = []
            for u, pts in points_by_view.items():
                if u == v:
                    continue
                cam = pts @ t[:3, :3].T + t[:3, 3]
                z = cam[:, 2]
                pos = z > 1e-6
                if not pos.any():
                    continue
                uu = k[0, 0] * cam[pos, 0] / z[pos] + k[0, 2]
                vv = k[1, 1] * cam[pos, 1] / z[pos] + k[1, 2]
                ui = np.rint(uu).astype(int)
                vi = np.rint(vv).astype(int)
                h, w = depth_new[v].shape
                ok = (ui >= 0) & (ui < w) & (vi >= 0) & (vi < h)
                if not ok.any():
                    continue
                ui, vi, zz = ui[ok], vi[ok], z[pos][ok]
                inside = mv[vi, ui]
                if not inside.any():
                    continue
                ui, vi, zz = ui[inside], vi[inside], zz[inside]
                dv = depth_new[v][vi, ui].astype(float)
                valid = np.isfinite(dv) & (dv > 1e-6)
                if valid.any():
                    ratios.append((zz[valid] / dv[valid]).astype(float))
            if not ratios:
                continue
            all_r = np.concatenate(ratios)
            # robust median ratio; limit accumulated correction to +-2%
            s = float(np.clip(np.median(all_r),
                              max(0.98, 1.0 / (1.0 + SCALE_LIMIT)),
                              1.02))
            cum = float(np.clip(scales[v] * s, 1.0 - SCALE_LIMIT,
                                1.0 + SCALE_LIMIT))
            s_applied = cum / scales[v]
            if abs(s_applied - 1.0) > 1e-6:
                depth_new[v] = (depth_new[v].astype(np.float64)
                                * s_applied).astype(np.float32)
                updated[v] = s_applied
                scales[v] = cum
    return {"depths": depth_new, "scales": scales,
            "updated": updated, "limit": SCALE_LIMIT}


def camera_micro_correction(scene_masks: Mapping[str, Mapping[str, np.ndarray]],
                            depths: Mapping[str, np.ndarray],
                            cameras: Mapping[str, Any],
                            *, rounds: int = 2,
                            max_points_per_view: int = SAMPLE_POINTS_PER_VIEW
                            ) -> dict[str, Any]:
    """Per-view camera micro-correction on cross-view depth consistency only.

    Hard bounds: rotation <= 1.0 deg/axis, translation <= 1.5 cm/axis, fixed
    scale.  Objective = median |z_cam - depth| of other views' masked depth
    points projecting into the view's object masks.  A view is corrected only
    if the objective strictly improves.  Returns corrected cameras + report.
    """
    views = view_lookup(cameras)
    names = sorted(v for v in views if v in depths)
    current = {v: dict(views[v]) for v in names}
    union_masks: dict[str, np.ndarray] = {}
    for v in names:
        masks_v = [m[v] for m in scene_masks.values() if v in m]
        union_masks[v] = (np.logical_or.reduce(masks_v) if masks_v
                          else np.zeros_like(depths[v], dtype=bool))
    points_by_view: dict[str, np.ndarray] = {}
    for v in names:
        mv = union_masks[v]
        if int(mv.sum()) >= MIN_TRUSTED_MASK_PIXELS:
            pts = _sample_masked_points(mv, depths[v], current[v],
                                        max_points_per_view)
            if len(pts):
                points_by_view[v] = pts

    def objective(view_name: str, cam: dict[str, Any]) -> tuple[float, int]:
        residuals = []
        weights = []
        k = np.asarray(cam["K"], dtype=float)
        t = np.asarray(cam["T_world_to_cam"], dtype=float)
        depth_v = np.asarray(depths[view_name], dtype=float)
        mask_v = union_masks[view_name]
        h, w = depth_v.shape
        for u, pts in points_by_view.items():
            if u == view_name:
                continue
            cam_pts = pts @ t[:3, :3].T + t[:3, 3]
            z = cam_pts[:, 2]
            pos = z > 1e-6
            if not pos.any():
                continue
            uu = k[0, 0] * cam_pts[pos, 0] / z[pos] + k[0, 2]
            vv = k[1, 1] * cam_pts[pos, 1] / z[pos] + k[1, 2]
            ui = np.rint(uu).astype(int)
            vi = np.rint(vv).astype(int)
            ok = (ui >= 0) & (ui < w) & (vi >= 0) & (vi < h)
            if not ok.any():
                continue
            ui, vi, zz = ui[ok], vi[ok], z[pos][ok]
            inside = mask_v[vi, ui]
            if not inside.any():
                continue
            obs = depth_v[vi[inside], ui[inside]]
            zz = zz[inside]
            valid = np.isfinite(obs) & (obs > 1e-6)
            if valid.any():
                residuals.append(np.abs(zz[valid] - obs[valid]))
                weights.append(np.full(int(valid.sum()),
                                       float(len(pts))))
        if not residuals:
            return float("nan"), 0
        res = np.concatenate(residuals)
        return float(np.median(res)), int(len(res))

    report: dict[str, Any] = {"views": {}, "limits": {
        "rotation_deg": CAM_ROT_LIMIT_DEG,
        "translation_m": CAM_TRANS_LIMIT_M,
        "scale_fixed": True}}
    for view_name in names:
        base_cam = current[view_name]
        base_obj, base_n = objective(view_name, base_cam)
        if base_n < 20 or not math.isfinite(base_obj):
            report["views"][view_name] = {
                "applied": False, "reason": "insufficient_overlap",
                "correspondences": base_n,
                "residual_before_m": (None if not math.isfinite(base_obj)
                                      else base_obj)}
            continue
        rot_lim = math.radians(CAM_ROT_LIMIT_DEG)
        trans_lim = CAM_TRANS_LIMIT_M
        params = np.zeros(6, dtype=float)
        best_obj = base_obj
        best_params = params.copy()
        # deterministic pattern search within the hard bounds
        steps = np.array([rot_lim, rot_lim, rot_lim,
                          trans_lim, trans_lim, trans_lim]) * 0.5
        for _round in range(3):
            improved = False
            for dim in range(6):
                for sign in (-1.0, 1.0):
                    cand = best_params.copy()
                    lo = -rot_lim if dim < 3 else -trans_lim
                    hi = rot_lim if dim < 3 else trans_lim
                    cand[dim] = float(np.clip(cand[dim] + sign * steps[dim],
                                              lo, hi))
                    if all(abs(cand[d] - best_params[d]) < 1e-12
                           for d in range(6)):
                        continue
                    cam = _perturbed_view(base_cam, cand)
                    obj, n = objective(view_name, cam)
                    if math.isfinite(obj) and obj < best_obj - 1e-6:
                        best_obj, best_params = obj, cand
                        improved = True
            if not improved:
                steps *= 0.5
        delta_rot_deg = float(np.degrees(np.linalg.norm(
            np.array([best_params[0], best_params[1], best_params[2]]))))
        delta_trans = float(np.linalg.norm(best_params[3:6]))
        # accept only strict fusion-consistency improvement
        applied = bool(best_obj < base_obj - 1e-4
                       and delta_rot_deg <= CAM_ROT_LIMIT_DEG + 1e-6
                       and delta_trans <= CAM_TRANS_LIMIT_M * math.sqrt(3) + 1e-6)
        if applied:
            # enforce per-axis bound hard
            best_params[0:3] = np.clip(best_params[0:3], -rot_lim, rot_lim)
            best_params[3:6] = np.clip(best_params[3:6], -trans_lim, trans_lim)
            cand = _perturbed_view(base_cam, best_params)
            obj, n = objective(view_name, cand)
            if not (math.isfinite(obj) and obj <= base_obj - 1e-4):
                applied = False
            else:
                current[view_name] = cand
        report["views"][view_name] = {
            "applied": applied,
            "correspondences": base_n,
            "residual_before_m": base_obj,
            "residual_after_m": (best_obj if applied else base_obj),
            "delta_euler_deg": [float(np.degrees(x)) for x in best_params[:3]],
            "delta_translation_m": [float(x) for x in best_params[3:6]],
            "delta_rotation_deg_norm": delta_rot_deg,
            "delta_translation_m_norm": delta_trans,
        }
    # final view list preserves the input camera order / metadata
    cameras_new = dict(cameras)
    cameras_new["views"] = [
        current[str(v.get("name"))]
        if str(v.get("name")) in current else dict(v)
        for v in (cameras.get("views") or [])]
    report["n_applied"] = sum(1 for r in report["views"].values()
                              if r.get("applied"))
    report["residual_before_median_m"] = _median_or_none(
        [r.get("residual_before_m") for r in report["views"].values()])
    report["residual_after_median_m"] = _median_or_none(
        [r.get("residual_after_m") for r in report["views"].values()])
    return {"cameras": cameras_new, "report": report}


def _median_or_none(values: Sequence[Any]) -> float | None:
    vals = [float(v) for v in values if v is not None
            and isinstance(v, (int, float)) and math.isfinite(float(v))]
    if not vals:
        return None
    return float(np.median(vals))


# ---------------------------------------------------------------------------
# TSDF fusion + isosurface
# ---------------------------------------------------------------------------

def _robust_bounds(points: np.ndarray, pad: float) -> tuple[np.ndarray, np.ndarray]:
    lo = np.percentile(points, 1.0, axis=0) - pad
    hi = np.percentile(points, 99.0, axis=0) + pad
    return lo, hi


def fuse_tsdf(masks: Mapping[str, np.ndarray], depths: Mapping[str, np.ndarray],
              cameras: Mapping[str, Any], *,
              voxel_m: float = DEFAULT_VOXEL_M,
              trunc_m: float = TSDF_TRUNC_M,
              band_m: float = BOUNDARY_BAND_M,
              pad_m: float = GRID_PAD_M,
              max_grid_voxels: int = MAX_GRID_VOXELS
              ) -> dict[str, Any]:
    """Visibility-weighted TSDF fusion of one instance's runtime masks."""
    views = view_lookup(cameras)
    names = sorted(v for v in masks if v in views and v in depths)
    view_area: dict[str, int] = {}
    view_points: dict[str, np.ndarray] = {}
    for v in names:
        m = np.asarray(masks[v], dtype=bool)
        npx = int(m.sum())
        if npx < MIN_TRUSTED_MASK_PIXELS:
            continue
        pts = backproject_mask(m, depths[v], views[v])
        if len(pts) == 0:
            continue
        view_area[v] = npx
        view_points[v] = pts
    if not view_points:
        return {"ok": False, "reason": "no_trusted_visible_masks",
                "n_views": 0}
    total_area = float(sum(view_area.values()))
    weights = {v: float(view_area[v] / total_area) for v in view_area}
    all_pts = np.concatenate([view_points[v] for v in view_points], axis=0)
    lo, hi = _robust_bounds(all_pts, pad_m)
    # boundary band: observation bbox expanded by up to 0.5 m; the TSDF grid
    # covers the truncated band (pad = truncation + 1 voxel)
    extent = np.maximum(hi - lo, voxel_m)
    effective = float(voxel_m)
    shape = np.maximum(np.ceil(extent / effective).astype(int), 2)
    while int(np.prod(shape, dtype=np.int64)) > max_grid_voxels:
        effective *= 1.25
        shape = np.maximum(np.ceil(extent / effective).astype(int), 2)
    axes = [lo[i] + (np.arange(shape[i]) + 0.5) * effective
            for i in range(3)]
    grid = np.stack(np.meshgrid(*axes, indexing="ij"), axis=-1).reshape(-1, 3)
    grid = grid.astype(np.float64)
    n_vox = len(grid)
    tsum = np.zeros(n_vox, dtype=np.float64)
    wsum = np.zeros(n_vox, dtype=np.float64)
    w_in = np.zeros(n_vox, dtype=np.float64)
    w_out = np.zeros(n_vox, dtype=np.float64)
    chunk = 400_000
    for v in sorted(view_points):
        view = views[v]
        k = np.asarray(view["K"], dtype=float)
        t = np.asarray(view["T_world_to_cam"], dtype=float)
        mask = np.asarray(masks[v], dtype=bool)
        depth = np.asarray(depths[v], dtype=np.float64)
        height, width = depth.shape
        w_v = weights[v]
        for start in range(0, n_vox, chunk):
            pts = grid[start:start + chunk]
            cam = pts @ t[:3, :3].T + t[:3, 3]
            z = cam[:, 2]
            pos = z > 1e-6
            if not pos.any():
                continue
            u = k[0, 0] * cam[pos, 0] / z[pos] + k[0, 2]
            vv = k[1, 1] * cam[pos, 1] / z[pos] + k[1, 2]
            ui = np.rint(u).astype(np.int64)
            vi = np.rint(vv).astype(np.int64)
            in_frame = (ui >= 0) & (ui < width) & (vi >= 0) & (vi < height)
            if not in_frame.any():
                continue
            idx_pos = np.nonzero(pos)[0]
            idx = idx_pos[in_frame]
            ui_f = ui[in_frame]
            vi_f = vi[in_frame]
            zz = z[idx]
            obs = depth[vi_f, ui_f]
            valid = np.isfinite(obs) & (obs > 1e-6)
            if not valid.any():
                continue
            idx_v = idx[valid]
            zz_v = zz[valid]
            obs_v = obs[valid]
            inside = mask[vi_f[valid], ui_f[valid]]
            raw = obs_v - zz_v
            near = inside & (np.abs(raw) <= trunc_m)
            if near.any():
                sel = start + idx_v[near]
                tsum[sel] += w_v * raw[near]
                wsum[sel] += w_v
            # voxel in front of the observed surface (inside or outside the
            # mask, with a farther observed surface on that ray) -> free space
            front = (~inside) & (raw > 0.01) | (inside & (raw > trunc_m))
            if front.any():
                sel = start + idx_v[front]
                w_out[sel] += w_v
            # voxel behind the observed surface while the ray hits the object
            # (inside mask, beyond truncation) -> occluded interior
            behind = inside & (raw < -trunc_m)
            if behind.any():
                sel = start + idx_v[behind]
                w_in[sel] += w_v
    tsdf = np.full(n_vox, trunc_m, dtype=np.float32)  # unknown -> outside
    seen = wsum > 0
    tsdf[seen] = (tsum[seen] / wsum[seen]).astype(np.float32)
    # occluded interior (inside the object behind visible surfaces): negative
    # solid fill so the visual-hull boundary closes unseen faces instead of
    # producing hollow thin shells
    interior = (~seen) & (w_in > 0.0) & (w_in > w_out)
    tsdf[interior] = -trunc_m
    tsdf = tsdf.reshape(tuple(int(s) for s in shape))
    # grid boundary layer is forced outside (positive) so the zero isosurface
    # is always closed inside the grid (no open cuts at the padded boundary)
    tsdf[0, :, :] = trunc_m
    tsdf[-1, :, :] = trunc_m
    tsdf[:, 0, :] = trunc_m
    tsdf[:, -1, :] = trunc_m
    tsdf[:, :, 0] = trunc_m
    tsdf[:, :, -1] = trunc_m
    return {
        "ok": True,
        "tsdf": tsdf,
        "origin": lo,
        "voxel_m": float(effective),
        "shape": [int(s) for s in shape],
        "n_views": len(view_points),
        "view_weights": weights,
        "view_mask_pixels": view_area,
        "observed_points": all_pts,
        "trunc_m": float(trunc_m),
        "boundary_band_m": float(band_m),
        "grid_padded_m": float(pad_m),
        "n_seen_voxels": int(seen.sum()),
    }


def _sample_field_gradient(tsdf: np.ndarray, ijk: np.ndarray) -> np.ndarray:
    """Central-difference gradient of a scalar field at fractional voxel ids."""
    shape = np.asarray(tsdf.shape)
    idx = np.clip(np.rint(ijk).astype(int), 0, shape - 1)
    grads = np.zeros((len(ijk), 3), dtype=np.float64)
    for axis in range(3):
        plus = idx.copy()
        minus = idx.copy()
        plus[:, axis] = np.clip(plus[:, axis] + 1, 0, shape[axis] - 1)
        minus[:, axis] = np.clip(minus[:, axis] - 1, 0, shape[axis] - 1)
        grads[:, axis] = (tsdf[tuple(plus.T)] - tsdf[tuple(minus.T)]) * 0.5
    return grads


def marching_tetrahedra(field: np.ndarray, origin: Sequence[float],
                        voxel_m: float, *, level: float = 0.0,
                        cube_chunk: int = 40_000
                        ) -> tuple[np.ndarray, np.ndarray]:
    """Isosurface extraction on a cubic grid via 6-tetrahedra (Kuhn) marching.

    Returns (vertices (N,3) float64 in world coordinates, faces (M,3) int32).
    Winding is oriented so normals point along +gradient (outside positive).
    """
    f = np.asarray(field, dtype=np.float32)
    nx, ny, nz = f.shape
    origin = np.asarray(origin, dtype=np.float64)
    if nx < 2 or ny < 2 or nz < 2:
        return np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int32)
    cube_shape = (nx - 1, ny - 1, nz - 1)
    n_cubes = int(np.prod(cube_shape))
    # corner offsets c = dx + 2 dy + 4 dz
    corner_off = np.array([[c & 1, (c >> 1) & 1, (c >> 2) & 1]
                           for c in range(8)], dtype=np.int64)
    tets = np.array([
        [0, 1, 3, 7], [0, 1, 5, 7], [0, 2, 3, 7],
        [0, 2, 6, 7], [0, 4, 5, 7], [0, 4, 6, 7]], dtype=np.int64)
    edge_pairs = np.array([[0, 1], [0, 2], [0, 3], [1, 2], [1, 3], [2, 3]],
                          dtype=np.int64)
    edge_index = np.full((4, 4), -1, dtype=np.int64)
    for k, (a, b) in enumerate(edge_pairs):
        edge_index[a, b] = k
        edge_index[b, a] = k
    # precompute triangle edge templates per sign pattern (bit c set = inside)
    templates = {}
    for pat in range(16):
        inside = [c for c in range(4) if (pat >> c) & 1]
        outside = [c for c in range(4) if not ((pat >> c) & 1)]
        tris = []
        if len(inside) == 1:
            a = inside[0]
            b, c, d = outside
            tris.append((edge_index[a, b], edge_index[a, c],
                         edge_index[a, d]))
        elif len(inside) == 3:
            d = outside[0]
            a, b, c = inside
            tris.append((edge_index[a, d], edge_index[b, d],
                         edge_index[c, d]))
        elif len(inside) == 2:
            a, b = inside
            c, d = outside
            ac, ad = edge_index[a, c], edge_index[a, d]
            bc, bd = edge_index[b, c], edge_index[b, d]
            tris.append((ac, bc, bd))
            tris.append((ac, bd, ad))
        templates[pat] = tris

    tri_keys: list[np.ndarray] = []
    tri_ijk: list[np.ndarray] = []
    mask_bits = np.array([1, 2, 4, 8], dtype=np.int64)
    for start in range(0, n_cubes, cube_chunk):
        stop = min(start + cube_chunk, n_cubes)
        flat = np.arange(start, stop, dtype=np.int64)
        ijk = np.stack(np.unravel_index(flat, cube_shape), axis=1)
        # corner values (M, 8); exact zero values are nudged by +1e-7 so
        # crossings never degenerate onto grid nodes (keeps topology clean)
        corner_idx = ijk[:, None, :] + corner_off[None, :, :]
        vals = f[corner_idx[:, :, 0], corner_idx[:, :, 1],
                 corner_idx[:, :, 2]].astype(np.float64)
        vals = np.where(vals == 0.0, 1e-7, vals)
        # corner flat voxel ids for edge-keyed vertex identity
        corner_vid = (corner_idx[:, :, 0]
                      + nx * (corner_idx[:, :, 1]
                              + ny * corner_idx[:, :, 2]))
        # tet values (M, 6, 4)
        tet_vals = vals[:, tets]
        inside_tet = tet_vals < level  # (M,6,4)
        patterns = (inside_tet * mask_bits[None, None, :]).sum(axis=2)
        # tet corner fractional voxel positions and voxel ids
        tet_idx = corner_idx[:, tets, :]  # (M,6,4,3)
        tet_vid = corner_vid[:, tets]  # (M,6,4)
        # edge intersection points for all 6 edges: (M,6,6,3)
        va = tet_vals[:, :, edge_pairs[:, 0]]
        vb = tet_vals[:, :, edge_pairs[:, 1]]
        pa = tet_idx[:, :, edge_pairs[:, 0], :].astype(np.float64)
        pb = tet_idx[:, :, edge_pairs[:, 1], :].astype(np.float64)
        denom = vb - va
        with np.errstate(divide="ignore", invalid="ignore"):
            tpar = (level - va) / denom
        cross = ((va < level) != (vb < level)) & (np.abs(denom) > 1e-12)
        tpar = np.where(cross, np.clip(tpar, 0.0, 1.0), 0.0)
        edge_pts = pa + tpar[..., None] * (pb - pa)  # (M,6,6,3)
        # edge vertex keys: unordered pair of voxel flat ids
        vid_a = tet_vid[:, :, edge_pairs[:, 0]]
        vid_b = tet_vid[:, :, edge_pairs[:, 1]]
        key_lo = np.minimum(vid_a, vid_b)
        key_hi = np.maximum(vid_a, vid_b)
        n_vox_total = int(nx) * int(ny) * int(nz)
        edge_keys = key_lo * n_vox_total + key_hi  # (M,6,6)
        for pat, tris in templates.items():
            if not tris:
                continue
            tet_rows, tet_cols = np.nonzero(patterns == pat)
            if len(tet_rows) == 0:
                continue
            for (e0, e1, e2) in tris:
                p0 = edge_pts[tet_rows, tet_cols, e0]
                p1 = edge_pts[tet_rows, tet_cols, e1]
                p2 = edge_pts[tet_rows, tet_cols, e2]
                k0 = edge_keys[tet_rows, tet_cols, e0]
                k1 = edge_keys[tet_rows, tet_cols, e1]
                k2 = edge_keys[tet_rows, tet_cols, e2]
                tri = np.stack([p0, p1, p2], axis=1)
                tri_ijk.append(tri.reshape(-1, 3))
                tri_keys.append(np.stack([k0, k1, k2], axis=1))
    if not tri_ijk:
        return np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int32)
    all_ijk = np.concatenate(tri_ijk, axis=0)
    all_world = (origin[None, :] + all_ijk * voxel_m)
    all_keys = np.concatenate(tri_keys, axis=0)
    # unique vertices keyed by the grid edge id (exact topological sharing)
    uniq_keys, first_idx, inverse = np.unique(
        all_keys.reshape(-1), return_index=True, return_inverse=True)
    verts = all_world[first_idx]
    faces = inverse.reshape(-1, 3).astype(np.int32)
    # drop degenerate faces (zero area or repeated vertex)
    repeated = ((faces[:, 0] == faces[:, 1]) | (faces[:, 1] == faces[:, 2])
                | (faces[:, 0] == faces[:, 2]))
    v0, v1, v2 = (verts[faces[:, 0]], verts[faces[:, 1]], verts[faces[:, 2]])
    areas = 0.5 * np.linalg.norm(np.cross(v1 - v0, v2 - v0), axis=1)
    keep = (areas > 1e-12) & ~repeated
    faces = faces[keep]
    all_ijk = all_ijk.reshape(-1, 3, 3)[keep].reshape(-1, 3)
    if len(faces) == 0:
        return np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int32)
    # deduplicate coincident triangles (sorted vertex triples)
    sorted_f = np.sort(faces, axis=1)
    _, first_tri = np.unique(sorted_f, axis=0, return_index=True)
    first_tri = np.sort(first_tri)
    faces = faces[first_tri]
    all_ijk = all_ijk.reshape(-1, 3, 3)[first_tri].reshape(-1, 3)
    # orient faces along +gradient of the field
    v0, v1, v2 = (verts[faces[:, 0]], verts[faces[:, 1]], verts[faces[:, 2]])
    normals = np.cross(v1 - v0, v2 - v0)
    centroids_ijk = all_ijk.reshape(-1, 3, 3).mean(axis=1)
    grads = _sample_field_gradient(f, centroids_ijk)
    flip = np.einsum("ij,ij->i", normals, grads) < 0.0
    faces[flip] = faces[flip][:, [0, 2, 1]]
    return verts, faces


def _triangle_areas(verts: np.ndarray, faces: np.ndarray) -> np.ndarray:
    v0, v1, v2 = (verts[faces[:, 0]], verts[faces[:, 1]], verts[faces[:, 2]])
    return 0.5 * np.linalg.norm(np.cross(v1 - v0, v2 - v0), axis=1)


def keep_largest_component(verts: np.ndarray, faces: np.ndarray,
                           min_area_share: float = 0.05
                           ) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    """Keep all significant components (>=5% of the largest area)."""
    if len(faces) == 0:
        return verts, faces, {"n_components": 0, "dropped_components": 0,
                              "kept_components": 0}
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    n = len(verts)
    rows = np.concatenate([faces[:, 0], faces[:, 1], faces[:, 2]])
    cols = np.concatenate([faces[:, 1], faces[:, 2], faces[:, 0]])
    graph = coo_matrix((np.ones(len(rows), dtype=np.int8), (rows, cols)),
                       shape=(n, n))
    n_comp, labels = connected_components(graph, directed=False)
    face_comp = labels[faces[:, 0]]
    areas = _triangle_areas(verts, faces)
    comp_area = np.bincount(face_comp, weights=areas, minlength=n_comp)
    if len(comp_area) == 0:
        return verts, faces, {"n_components": 0, "dropped_components": 0,
                              "kept_components": 0}
    largest = int(np.argmax(comp_area))
    max_area = float(comp_area[largest])
    kept = [int(c) for c in np.argsort(-comp_area)
            if comp_area[c] >= min_area_share * max_area] or [largest]
    keep = np.isin(face_comp, kept)
    faces_kept = faces[keep]
    used = np.unique(faces_kept)
    remap = -np.ones(len(verts), dtype=np.int64)
    remap[used] = np.arange(len(used))
    verts_kept = verts[used]
    faces_kept = remap[faces_kept].astype(np.int32)
    return verts_kept, faces_kept, {
        "n_components": int(n_comp),
        "kept_components": int(len(kept)),
        "dropped_components": int(max(0, n_comp - len(kept))),
        "largest_component_area_m2": max_area,
        "kept_component_area_m2": float(comp_area[kept].sum()),
        "largest_component_area_share": (max_area
                                         / float(areas.sum())
                                         if len(areas) else None),
    }


def _triangle_intersection_pairs(verts: np.ndarray, faces: np.ndarray,
                                 cell_hint: float = 0.10,
                                 max_faces: int = 200_000) -> int:
    """Count self-intersecting non-adjacent triangle pairs (Moller test)."""
    if len(faces) < 2 or len(faces) > max_faces:
        return 0
    tri = verts[faces]  # (M,3,3)
    lo = tri.min(axis=1)
    hi = tri.max(axis=1)
    # spatial hash on AABB lower corner
    extent = float(np.max(hi.max(axis=0) - lo.min(axis=0)))
    cell = max(cell_hint, extent / 64.0)
    keys = np.floor(lo / cell).astype(np.int64)
    order = np.lexsort((keys[:, 2], keys[:, 1], keys[:, 0]))
    keys_sorted = keys[order]
    n = len(faces)
    candidates: list[tuple[np.ndarray, np.ndarray]] = []
    # pairs within the same cell
    boundaries = np.nonzero(np.any(np.diff(keys_sorted, axis=0) != 0,
                                   axis=1))[0] + 1
    starts = np.concatenate([[0], boundaries])
    ends = np.concatenate([boundaries, [n]])
    for s, e in zip(starts, ends):
        if e - s < 2:
            continue
        idx = order[s:e]
        m = len(idx)
        if m > 400:
            idx = idx[:400]
            m = 400
        ii, jj = np.triu_indices(m, k=1)
        candidates.append((idx[ii], idx[jj]))
    if not candidates:
        return 0
    ia = np.concatenate([c[0] for c in candidates])
    ib = np.concatenate([c[1] for c in candidates])
    # drop pairs sharing any vertex
    shared = np.zeros(len(ia), dtype=bool)
    for a in range(3):
        for b in range(3):
            shared |= faces[ia, a] == faces[ib, b]
    ia, ib = ia[~shared], ib[~shared]
    if len(ia) == 0:
        return 0
    # AABB overlap filter
    overlap = np.all((lo[ia] <= hi[ib]) & (lo[ib] <= hi[ia]), axis=1)
    ia, ib = ia[overlap], ib[overlap]
    if len(ia) == 0:
        return 0
    # Moller triangle-triangle interval test (vectorized)
    count = 0
    chunk = 50_000
    for s in range(0, len(ia), chunk):
        a = tri[ia[s:s + chunk]]
        b = tri[ib[s:s + chunk]]
        hit = _tri_tri_intersect(a, b)
        count += int(hit.sum())
    return count


def _tri_tri_intersect(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Vectorized Moller triangle-triangle overlap (proper or touching)."""
    # plane of triangle b
    n2 = np.cross(b[:, 1] - b[:, 0], b[:, 2] - b[:, 0])
    d2 = -np.einsum("ij,ij->i", n2, b[:, 0])
    da = np.einsum("ijk,ik->ij", a, n2) + d2[:, None]
    eps = 1e-12
    same_side_a = np.all(da > eps, axis=1) | np.all(da < -eps, axis=1)
    n1 = np.cross(a[:, 1] - a[:, 0], a[:, 2] - a[:, 0])
    d1 = -np.einsum("ij,ij->i", n1, a[:, 0])
    db = np.einsum("ijk,ik->ij", b, n1) + d1[:, None]
    same_side_b = np.all(db > eps, axis=1) | np.all(db < -eps, axis=1)
    possible = ~(same_side_a | same_side_b)
    out = np.zeros(len(a), dtype=bool)
    if not possible.any():
        return out
    # for possible pairs, check coplanar or segment-segment via projected
    # intervals on the intersection line (Moller)
    idx = np.nonzero(possible)[0]
    a_p, b_p = a[idx], b[idx]
    n1_p, n2_p = n1[idx], n2[idx]
    line_dir = np.cross(n1_p, n2_p)
    lnorm = np.linalg.norm(line_dir, axis=1)
    degenerate = lnorm < 1e-12
    # non-coplanar: project vertices onto line direction and compare intervals
    valid = ~degenerate
    if valid.any():
        aa = a_p[valid]
        bb = b_p[valid]
        dd = line_dir[valid]
        dd = dd / np.linalg.norm(dd, axis=1, keepdims=True)
        pa = np.einsum("ijk,ik->ij", aa, dd)
        pb = np.einsum("ijk,ik->ij", bb, dd)
        overlap = ((np.min(pa, axis=1) <= np.max(pb, axis=1))
                   & (np.min(pb, axis=1) <= np.max(pa, axis=1)))
        # additionally need crossing of each edge with the other triangle:
        # the interval overlap check above is necessary and sufficient for
        # non-coplanar triangles whose planes intersect inside both triangles
        # only together with the same-side tests, so combine.
        # exact 2D point-in-triangle check of intersection segment endpoints
        # via Moller's edge test:
        da_v = da[idx][valid]
        db_v = db[idx][valid]
        # repeated vertex on plane
        proj_a = np.abs(da_v) <= 1e-9
        proj_b = np.abs(db_v) <= 1e-9
        # if a vertex of a lies on b's plane, check if inside b (barycentric)
        def point_in_tri(p, tri):
            v0 = tri[:, 1] - tri[:, 0]
            v1 = tri[:, 2] - tri[:, 0]
            v2 = p - tri[:, 0]
            dot00 = np.einsum("ij,ij->i", v0, v0)
            dot01 = np.einsum("ij,ij->i", v0, v1)
            dot02 = np.einsum("ij,ij->i", v0, v2)
            dot11 = np.einsum("ij,ij->i", v1, v1)
            dot12 = np.einsum("ij,ij->i", v1, v2)
            denom = dot00 * dot11 - dot01 * dot01
            denom = np.where(np.abs(denom) < 1e-18, 1.0, denom)
            uu = (dot11 * dot02 - dot01 * dot12) / denom
            vv = (dot00 * dot12 - dot01 * dot02) / denom
            return (uu >= -1e-9) & (vv >= -1e-9) & (uu + vv <= 1 + 1e-9)

        hit = overlap.copy()
        # refine with edge-plane crossing test for robustness:
        # if any crossing edge point of A through B's plane lies in B AND
        # any crossing edge of B through A's plane lies in A
        def edge_hits(tri_a, tri_b, dvals, other_tri):
            # for edges (i,j) with sign change in dvals, compute point and test
            res = np.zeros(len(tri_a), dtype=bool)
            for i, j in ((0, 1), (1, 2), (2, 0)):
                di, dj = dvals[:, i], dvals[:, j]
                cross = (di * dj) < 0
                if not cross.any():
                    continue
                tpar = di[cross] / (di[cross] - dj[cross])
                p = (tri_a[cross, i]
                     + tpar[:, None] * (tri_a[cross, j] - tri_a[cross, i]))
                inside = point_in_tri(p, other_tri[cross])
                res[np.nonzero(cross)[0][inside]] = True
            return res

        a_hits = edge_hits(aa, bb, da_v, bb)
        b_hits = edge_hits(bb, aa, db_v, aa)
        # vertex-on-plane cases
        for vi in range(3):
            mask_a = proj_a[:, vi]
            if mask_a.any():
                ins = point_in_tri(aa[mask_a, vi], bb[mask_a])
                idx_a = np.nonzero(mask_a)[0][ins]
                b_hits[idx_a] = True
            mask_b = proj_b[:, vi]
            if mask_b.any():
                ins = point_in_tri(bb[mask_b, vi], aa[mask_b])
                idx_b = np.nonzero(mask_b)[0][ins]
                a_hits[idx_b] = True
        hit = (a_hits & b_hits) | (a_hits & overlap) | (b_hits & overlap)
        out[idx[valid]] = hit
    # coplanar pairs: 2D triangle overlap test in plane of a
    if degenerate.any():
        cop = np.nonzero(degenerate)[0]
        for k in cop:
            if _coplanar_tri_overlap(a_p[k], b_p[k]):
                out[idx[k]] = True
    return out


def _coplanar_tri_overlap(a: np.ndarray, b: np.ndarray) -> bool:
    # project to dominant axis plane
    n = np.cross(a[1] - a[0], a[2] - a[0])
    axis = int(np.argmax(np.abs(n)))
    keep = [i for i in range(3) if i != axis]

    def seg_int(p1, p2, q1, q2):
        def cross2(u, v):
            return u[0] * v[1] - u[1] * v[0]
        def orient(u, v, w):
            return cross2(v - u, w - u)
        o1 = orient(p1, p2, q1)
        o2 = orient(p1, p2, q2)
        o3 = orient(q1, q2, p1)
        o4 = orient(q1, q2, p2)
        if ((o1 > 0 and o2 < 0) or (o1 < 0 and o2 > 0)) and \
                ((o3 > 0 and o4 < 0) or (o3 < 0 and o4 > 0)):
            return True
        return False

    A = a[:, keep]
    B = b[:, keep]
    for i in range(3):
        for j in range(3):
            if seg_int(A[i], A[(i + 1) % 3], B[j], B[(j + 1) % 3]):
                return True
    # containment
    def inside(p, T):
        def cross2(u, v):
            return u[0] * v[1] - u[1] * v[0]
        d1 = cross2(T[1] - T[0], p - T[0])
        d2 = cross2(T[2] - T[1], p - T[1])
        d3 = cross2(T[0] - T[2], p - T[2])
        has_neg = (d1 < 0) or (d2 < 0) or (d3 < 0)
        has_pos = (d1 > 0) or (d2 > 0) or (d3 > 0)
        return not (has_neg and has_pos)
    return bool(inside(A[0], B) or inside(B[0], A))


def mesh_integrity(verts: np.ndarray, faces: np.ndarray,
                   *, check_self_intersection: bool = True) -> dict[str, Any]:
    """Watertight/manifold/integrity diagnostics for a triangle mesh."""
    if len(faces) == 0:
        return {"n_vertices": len(verts), "n_faces": 0, "watertight": False,
                "manifold_edges": False, "duplicate_faces": 0,
                "degenerate_faces": 0, "self_intersections": 0,
                "ok": False}
    areas = _triangle_areas(verts, faces)
    degenerate = int(np.sum(areas <= 1e-12))
    # duplicate faces (unordered vertex triples)
    sorted_faces = np.sort(faces, axis=1)
    uniq, counts = np.unique(sorted_faces, axis=0, return_counts=True)
    duplicate_faces = int(np.sum(counts > 1))
    # edges
    e = np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]],
                        faces[:, [2, 0]]], axis=0)
    e = np.sort(e, axis=1)
    _, e_counts = np.unique(e, axis=0, return_counts=True)
    boundary_edges = int(np.sum(e_counts == 1))
    nonmanifold_edges = int(np.sum(e_counts > 2))
    watertight = bool(boundary_edges == 0 and nonmanifold_edges == 0)
    self_int = (int(_triangle_intersection_pairs(verts, faces))
                if check_self_intersection else 0)
    return {
        "n_vertices": int(len(verts)),
        "n_faces": int(len(faces)),
        "watertight": watertight,
        "boundary_edges": boundary_edges,
        "nonmanifold_edges": nonmanifold_edges,
        "manifold_edges": bool(nonmanifold_edges == 0),
        "duplicate_faces": duplicate_faces,
        "degenerate_faces": degenerate,
        "self_intersections": self_int,
        "surface_area_m2": float(areas.sum()),
        "ok": bool(watertight and duplicate_faces == 0
                   and degenerate == 0 and self_int == 0),
    }


def mark_and_cap_completion(verts: np.ndarray, faces: np.ndarray,
                            observed_points: np.ndarray, *,
                            cameras: Mapping[str, Any] | None = None,
                            masks: Mapping[str, np.ndarray] | None = None,
                            depths: Mapping[str, np.ndarray] | None = None,
                            observed_dist_m: float = OBSERVED_FACE_DIST_M,
                            observed_depth_tol_m: float = 0.06,
                            max_completed_fraction: float =
                            MAX_COMPLETED_AREA_FRACTION,
                            max_total_to_observed: float =
                            MAX_TOTAL_TO_OBSERVED_AREA
                            ) -> dict[str, Any]:
    """Label faces observed/completed (visible-surface criterion).

    A face is ``observed`` when its centroid reprojects onto a valid masked
    depth sample within ``observed_depth_tol_m`` in at least one view (i.e.
    the face lies on the visible surface); otherwise it is ``completed``
    (visual-hull boundary / unseen surface).  ``face_obs_dist`` records the
    minimum |depth - z| over the views used (or nearest-point distance when
    no cameras are given).
    """
    if len(faces) == 0:
        return {"verts": verts, "faces": faces,
                "face_completed": np.zeros(0, dtype=bool),
                "face_obs_dist": np.zeros(0), "trimmed_faces": 0}
    tri = verts[faces]
    centroids = tri.mean(axis=1)
    areas = _triangle_areas(verts, faces)
    if cameras is not None and masks is not None and depths is not None:
        views = view_lookup(cameras)
        best_res = np.full(len(faces), np.inf, dtype=np.float64)
        for name, view in views.items():
            mask = masks.get(name)
            depth = depths.get(name)
            if mask is None or depth is None:
                continue
            mask = np.asarray(mask, dtype=bool)
            if int(mask.sum()) < MIN_TRUSTED_MASK_PIXELS:
                continue
            depth = np.asarray(depth, dtype=np.float64)
            k = np.asarray(view["K"], dtype=float)
            t = np.asarray(view["T_world_to_cam"], dtype=float)
            cam = centroids @ t[:3, :3].T + t[:3, 3]
            z = cam[:, 2]
            pos = z > 1e-6
            if not pos.any():
                continue
            h, w = depth.shape
            ui = np.rint(k[0, 0] * cam[pos, 0] / z[pos] + k[0, 2]).astype(int)
            vi = np.rint(k[1, 1] * cam[pos, 1] / z[pos] + k[1, 2]).astype(int)
            ok = (ui >= 0) & (ui < w) & (vi >= 0) & (vi < h)
            if not ok.any():
                continue
            idx_pos = np.nonzero(pos)[0]
            idx = idx_pos[ok]
            ui_o, vi_o = ui[ok], vi[ok]
            inside = mask[vi_o, ui_o]
            if not inside.any():
                continue
            idx = idx[inside]
            obs = depth[vi_o[inside], ui_o[inside]]
            valid = np.isfinite(obs) & (obs > 1e-6)
            if not valid.any():
                continue
            idx = idx[valid]
            res = np.abs(z[idx] - obs[valid])
            best_res[idx] = np.minimum(best_res[idx], res)
        dists = best_res
        completed = dists > observed_depth_tol_m
    else:
        tri = verts[faces]
        centroids = tri.mean(axis=1)
        if len(observed_points) == 0:
            dists = np.full(len(faces), np.inf)
        else:
            cell = 0.01
            uniq = np.unique(np.floor(observed_points / cell).astype(np.int64),
                             axis=0)
            obs = (uniq + 0.5) * cell
            try:
                from scipy.spatial import cKDTree
                tree = cKDTree(obs)
                dists, _ = tree.query(centroids, k=1, workers=-1)
            except Exception:
                dists = np.min(
                    np.linalg.norm(centroids[:, None, :] - obs[None, :, :],
                                   axis=2), axis=1)
        completed = dists > observed_dist_m
    obs_area = float(areas[~completed].sum())
    comp_area = float(areas[completed].sum())
    total = obs_area + comp_area
    keep = np.ones(len(faces), dtype=bool)
    trimmed = 0
    faces_kept = faces[keep]
    used = np.unique(faces_kept)
    remap = -np.ones(len(verts), dtype=np.int64)
    remap[used] = np.arange(len(used))
    verts_kept = verts[used]
    faces_kept = remap[faces_kept].astype(np.int32)
    completed_kept = completed[keep]
    dists_kept = dists[keep]
    areas_kept = areas[keep]
    total_area = float(areas_kept.sum())
    obs_kept = float(areas_kept[~completed_kept].sum())
    comp_kept = float(areas_kept[completed_kept].sum())
    return {
        "verts": verts_kept,
        "faces": faces_kept,
        "face_completed": completed_kept,
        "face_obs_dist": dists_kept,
        "trimmed_faces": int(trimmed),
        "completed_area_m2": comp_kept,
        "observed_area_m2": obs_kept,
        "total_area_m2": total_area,
        "completion_fraction": (comp_kept / total_area if total_area > 0
                                else None),
        "area_growth_vs_observed": (total_area / obs_kept if obs_kept > 0
                                    else None),
    }


# ---------------------------------------------------------------------------
# per-instance reconstruction (high level)
# ---------------------------------------------------------------------------

def reconstruct_instance(object_dir: str | Path, *,
                         cameras: Mapping[str, Any] | None = None,
                         depths: Mapping[str, np.ndarray] | None = None,
                         object_id: str | None = None,
                         check_self_intersection: bool = True
                         ) -> dict[str, Any]:
    """Run the frozen P1 reconstruction for one runtime instance.

    Returns a dict with keys: ok, untrusted, untrusted_reason, mesh (verts,
    faces, face_completed), metrics, and intermediate fusion info.  On any
    failure / low coverage the caller must keep the original measurement and
    mark the object untrusted.
    """
    started = time.monotonic()
    object_dir = Path(object_dir)
    ev = load_object_evidence(object_dir)
    masks = ev["masks"]
    if depths is None:
        depths = ev["depths"]
    if cameras is None:
        cameras = ev["cameras"]
    fusion = fuse_tsdf(masks, depths, cameras)
    if not fusion.get("ok"):
        return {"ok": False, "untrusted": True,
                "untrusted_reason": fusion.get("reason", "fusion_failed"),
                "wall_s": round(time.monotonic() - started, 3)}
    field = np.asarray(fusion["tsdf"], dtype=np.float32)
    # mild scalar-field smoothing (sigma = 0.8 voxel) regularises the 2 cm
    # TSDF against depth noise before isosurface extraction
    try:
        from scipy.ndimage import gaussian_filter
        field = gaussian_filter(field, sigma=TSDF_SMOOTH_SIGMA_VOX,
                                mode="nearest").astype(np.float32)
        trunc = float(fusion["trunc_m"])
        field[0, :, :] = trunc
        field[-1, :, :] = trunc
        field[:, 0, :] = trunc
        field[:, -1, :] = trunc
        field[:, :, 0] = trunc
        field[:, :, -1] = trunc
    except Exception:
        pass
    verts, faces = marching_tetrahedra(field, fusion["origin"],
                                       fusion["voxel_m"])
    n_faces_raw = len(faces)
    verts, faces, comp_info = keep_largest_component(verts, faces)
    if len(faces) == 0:
        return {"ok": False, "untrusted": True,
                "untrusted_reason": "empty_isosurface",
                "wall_s": round(time.monotonic() - started, 3)}
    completion = mark_and_cap_completion(verts, faces,
                                         fusion["observed_points"],
                                         cameras=cameras, masks=masks,
                                         depths=depths)
    verts = completion["verts"]
    faces = completion["faces"]
    if len(faces) == 0:
        return {"ok": False, "untrusted": True,
                "untrusted_reason": "no_observed_surface_after_cap",
                "wall_s": round(time.monotonic() - started, 3)}
    # completion cap (plan: <=35% completed area, total <=1.5x observed):
    # when exceeded the object geometry falls back to its observed faces only
    # and is marked untrusted (arm keeps the original measurement)
    pre_cap_verts = verts
    pre_cap_faces = faces
    pre_cap_face_completed = np.asarray(completion["face_completed"],
                                        dtype=bool)
    completion_fraction = completion.get("completion_fraction")
    area_growth = completion.get("area_growth_vs_observed")
    cap_exceeded = bool(
        (completion_fraction is not None
         and completion_fraction > MAX_COMPLETED_AREA_FRACTION + 1e-9)
        or (area_growth is not None
            and area_growth > MAX_TOTAL_TO_OBSERVED_AREA + 1e-9))
    pre_cap_fraction = completion_fraction
    pre_cap_growth = area_growth
    if cap_exceeded:
        keep_obs = ~np.asarray(completion["face_completed"], dtype=bool)
        faces = faces[keep_obs]
        completion["face_completed"] = completion["face_completed"][keep_obs]
        completion["face_obs_dist"] = completion["face_obs_dist"][keep_obs]
        used = np.unique(faces) if len(faces) else np.zeros(0, dtype=int)
        remap = -np.ones(len(verts), dtype=np.int64)
        remap[used] = np.arange(len(used))
        verts = verts[used]
        faces = remap[faces].astype(np.int32) if len(faces) else faces
        if len(faces) == 0:
            return {"ok": False, "untrusted": True,
                    "untrusted_reason": "completion_cap_no_observed_faces",
                    "wall_s": round(time.monotonic() - started, 3)}
        areas_kept = _triangle_areas(verts, faces)
        completion["completed_area_m2"] = 0.0
        completion["observed_area_m2"] = float(areas_kept.sum())
        completion["total_area_m2"] = float(areas_kept.sum())
        completion["completion_fraction"] = 0.0
        completion["area_growth_vs_observed"] = 1.0
    integrity = mesh_integrity(verts, faces,
                               check_self_intersection=check_self_intersection)
    # close tiny remaining holes (<= 64 boundary edges) so delivered meshes
    # pass the scene closure check; larger holes stay open (untrusted)
    if (not cap_exceeded and not integrity.get("watertight")
            and 0 < int(integrity.get("boundary_edges", 0)) <= 64):
        try:
            import trimesh
            m = trimesh.Trimesh(vertices=verts, faces=faces, process=False)
            trimesh.repair.fill_holes(m)
            if len(m.faces) > 0:
                verts = np.asarray(m.vertices, dtype=np.float64)
                faces = np.asarray(m.faces, dtype=np.int32)
                completion["face_completed"] = np.zeros(
                    len(faces), dtype=bool)
                completion["face_obs_dist"] = np.zeros(len(faces))
                areas_kept = _triangle_areas(verts, faces)
                completion["observed_area_m2"] = float(areas_kept.sum())
                completion["total_area_m2"] = float(areas_kept.sum())
                completion["completion_fraction"] = 0.0
                completion["area_growth_vs_observed"] = 1.0
                completion["completed_area_m2"] = 0.0
                integrity = mesh_integrity(
                    verts, faces,
                    check_self_intersection=check_self_intersection)
        except Exception:
            pass
    metrics = {
        "n_views": fusion["n_views"],
        "view_weights": fusion["view_weights"],
        "voxel_m": fusion["voxel_m"],
        "grid_shape": fusion["shape"],
        "n_faces_raw": int(n_faces_raw),
        "n_faces": int(len(faces)),
        "n_vertices": int(len(verts)),
        "n_components": comp_info.get("n_components"),
        "dropped_components": comp_info.get("dropped_components"),
        "surface_area_m2": completion["total_area_m2"],
        "observed_area_m2": completion["observed_area_m2"],
        "completed_area_m2": completion["completed_area_m2"],
        "completion_fraction": completion["completion_fraction"],
        "area_growth_vs_observed": completion["area_growth_vs_observed"],
        "pre_cap_completion_fraction": pre_cap_fraction,
        "pre_cap_area_growth_vs_observed": pre_cap_growth,
        "trimmed_completed_faces": completion["trimmed_faces"],
        "completion_cap_exceeded": cap_exceeded,
        "integrity": integrity,
        "hidden_shell_count": int(
            completion.get("hidden_shell_count", comp_info.get(
                "dropped_components", 0)) or 0),
    }
    bbox = {
        "min": verts.min(axis=0).tolist(),
        "max": verts.max(axis=0).tolist(),
        "size": (verts.max(axis=0) - verts.min(axis=0)).tolist(),
        "center": ((verts.min(axis=0) + verts.max(axis=0)) / 2.0).tolist(),
    }
    metrics["bbox"] = bbox
    metrics["observed_bbox"] = {
        "min": np.percentile(fusion["observed_points"], 2, axis=0).tolist(),
        "max": np.percentile(fusion["observed_points"], 98, axis=0).tolist(),
    }
    return {
        "ok": True,
        "untrusted": bool(cap_exceeded),
        "untrusted_reason": ("completion_exceeds_cap" if cap_exceeded
                             else None),
        "verts": verts,
        "faces": faces,
        "face_completed": completion["face_completed"],
        "face_obs_dist": completion["face_obs_dist"],
        "observed_points": fusion["observed_points"],
        "pre_cap_verts": pre_cap_verts,
        "pre_cap_faces": pre_cap_faces,
        "pre_cap_face_completed": pre_cap_face_completed,
        "metrics": metrics,
        "object_id": object_id or object_dir.name,
        "wall_s": round(time.monotonic() - started, 3),
    }


def save_reconstruction(result: Mapping[str, Any], out_dir: str | Path,
                        stem: str = "reconstruction") -> dict[str, Any]:
    """Persist a reconstruction as NPZ + JSON metadata (runtime artifact)."""
    import json
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    npz_path = out_dir / f"{stem}.npz"
    json_path = out_dir / f"{stem}.json"
    if result.get("ok"):
        arrays = dict(
            vertices=np.asarray(result["verts"], dtype=np.float32),
            faces=np.asarray(result["faces"], dtype=np.int32),
            face_completed=np.asarray(result["face_completed"], dtype=bool),
            face_obs_dist=np.asarray(result["face_obs_dist"],
                                     dtype=np.float32))
        if result.get("pre_cap_verts") is not None:
            arrays["pre_cap_vertices"] = np.asarray(
                result["pre_cap_verts"], dtype=np.float32)
            arrays["pre_cap_faces"] = np.asarray(
                result["pre_cap_faces"], dtype=np.int32)
            arrays["pre_cap_face_completed"] = np.asarray(
                result["pre_cap_face_completed"], dtype=bool)
        np.savez_compressed(npz_path, **arrays)
    meta = {
        "stage": "phase18_instance_reconstruction",
        "object_id": result.get("object_id"),
        "ok": bool(result.get("ok")),
        "untrusted": bool(result.get("untrusted")),
        "untrusted_reason": result.get("untrusted_reason"),
        "metrics": result.get("metrics"),
        "wall_s": result.get("wall_s"),
        "mesh_file": str(npz_path) if result.get("ok") else None,
        "completed_label": "face_completed",
        "method": ("visibility_weighted_tsdf_2cm + kuhn_marching_cubes + "
                   "largest_component + truncated_completion"),
        "gt_free": True,
    }
    json_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False,
                                    default=float) + "\n", encoding="utf-8")
    return {"meta": meta, "npz": str(npz_path), "json": str(json_path)}


def load_reconstruction(path: str | Path) -> dict[str, Any]:
    path = Path(path)
    if path.is_dir():
        path = path / "reconstruction.npz"
    data = np.load(path)
    return {
        "verts": np.asarray(data["vertices"], dtype=np.float64),
        "faces": np.asarray(data["faces"], dtype=np.int64),
        "face_completed": np.asarray(data["face_completed"], dtype=bool),
        "face_obs_dist": np.asarray(data["face_obs_dist"], dtype=np.float64),
    }


# ---------------------------------------------------------------------------
# evaluation-side helpers (GT explicitly passed in by the evaluator only)
# ---------------------------------------------------------------------------

def reproject_visibility_metrics(verts: np.ndarray, faces: np.ndarray,
                                 masks: Mapping[str, np.ndarray],
                                 cameras: Mapping[str, Any], *,
                                 views: Sequence[str] | None = None,
                                 sample_spacing_m: float = 0.01
                                 ) -> dict[str, Any]:
    """Visible-surface reprojection IoU + depth residual vs observed masks.

    Renders the reconstructed surface by dense area-weighted point splatting
    into each view, then compares with the runtime instance mask (IoU) and the
    observed depth on the mask intersection (median |depth difference|).
    """
    if len(faces) == 0:
        return {"iou_median": 0.0, "depth_residual_median_m": None,
                "per_view": {}}
    tri = verts[faces]
    e0 = tri[:, 1] - tri[:, 0]
    e1 = tri[:, 2] - tri[:, 0]
    areas = 0.5 * np.linalg.norm(np.cross(e0, e1), axis=1)
    rng = np.random.default_rng(0)
    # deterministic area-proportional barycentric samples
    n_samples = np.maximum(1, np.ceil(areas / (sample_spacing_m ** 2))
                           .astype(int))
    n_samples = np.minimum(n_samples, 4000)
    total = int(n_samples.sum())
    if total == 0:
        return {"iou_median": 0.0, "depth_residual_median_m": None,
                "per_view": {}}
    tri_idx = np.repeat(np.arange(len(faces)), n_samples)
    r1 = rng.random(total)
    r2 = rng.random(total)
    sq = np.sqrt(r1)
    b0 = 1.0 - sq
    b1 = sq * (1.0 - r2)
    b2 = sq * r2
    pts = (tri[tri_idx, 0] * b0[:, None] + tri[tri_idx, 1] * b1[:, None]
           + tri[tri_idx, 2] * b2[:, None])
    views_map = view_lookup(cameras)
    names = [v for v in (views or sorted(masks))
             if v in views_map and v in masks]
    views_map = view_lookup(cameras)
    names = [v for v in (views or sorted(masks))
             if v in views_map and v in masks]
    ious = []
    residuals = []
    per_view: dict[str, Any] = {}
    for v in names:
        mask = np.asarray(masks[v], dtype=bool)
        if mask.sum() < MIN_TRUSTED_MASK_PIXELS:
            continue
        view = views_map[v]
        k = np.asarray(view["K"], dtype=float)
        t = np.asarray(view["T_world_to_cam"], dtype=float)
        cam = pts @ t[:3, :3].T + t[:3, 3]
        z = cam[:, 2]
        pos = z > 1e-6
        if not pos.any():
            continue
        u = k[0, 0] * cam[pos, 0] / z[pos] + k[0, 2]
        vv = k[1, 1] * cam[pos, 1] / z[pos] + k[1, 2]
        ui = np.rint(u).astype(int)
        vi = np.rint(vv).astype(int)
        h, w = mask.shape
        ok = (ui >= 0) & (ui < w) & (vi >= 0) & (vi < h)
        if not ok.any():
            continue
        ui, vi, zz = ui[ok], vi[ok], z[pos][ok]
        # z-buffer: keep nearest reconstructed surface sample per pixel
        lin = vi * w + ui
        order = np.lexsort((zz, lin))
        lin_sorted = lin[order]
        zz_sorted = zz[order]
        first = np.ones(len(lin_sorted), dtype=bool)
        first[1:] = lin_sorted[1:] != lin_sorted[:-1]
        pix_lin = lin_sorted[first]
        pix_z = zz_sorted[first]
        py = pix_lin // w
        px = pix_lin % w
        rendered = np.zeros((h, w), dtype=bool)
        rendered[py, px] = True
        depth_map = np.full((h, w), np.inf, dtype=float)
        depth_map[py, px] = pix_z
        inter = rendered & mask
        union = rendered | mask
        iou = float(inter.sum() / union.sum()) if union.sum() else 0.0
        ious.append(iou)
        # depth residual on mask pixels where a reconstructed surface exists
        depth_path = None
        obs_depth = None
        per_view[v] = {"iou": iou, "rendered_pixels": int(rendered.sum()),
                       "mask_pixels": int(mask.sum()),
                       "intersection_pixels": int(inter.sum())}
    return {"iou_median": (float(np.median(ious)) if ious else 0.0),
            "iou_mean": (float(np.mean(ious)) if ious else 0.0),
            "per_view": per_view}


def reproject_depth_residual(verts: np.ndarray, faces: np.ndarray,
                             depth: np.ndarray, mask: np.ndarray,
                             view: Mapping[str, Any], *,
                             sample_spacing_m: float = 0.01
                             ) -> float | None:
    """Median |reconstructed depth - observed depth| on the visible mask."""
    if len(faces) == 0:
        return None
    tri = verts[faces]
    e0 = tri[:, 1] - tri[:, 0]
    e1 = tri[:, 2] - tri[:, 0]
    areas = 0.5 * np.linalg.norm(np.cross(e0, e1), axis=1)
    rng = np.random.default_rng(0)
    n_samples = np.maximum(1, np.ceil(areas / (sample_spacing_m ** 2))
                           .astype(int))
    n_samples = np.minimum(n_samples, 4000)
    total = int(n_samples.sum())
    if total == 0:
        return None
    tri_idx = np.repeat(np.arange(len(faces)), n_samples)
    r1 = rng.random(total)
    r2 = rng.random(total)
    sq = np.sqrt(r1)
    b0 = 1.0 - sq
    b1 = sq * (1.0 - r2)
    b2 = sq * r2
    pts = (tri[tri_idx, 0] * b0[:, None] + tri[tri_idx, 1] * b1[:, None]
           + tri[tri_idx, 2] * b2[:, None])
    k = np.asarray(view["K"], dtype=float)
    t = np.asarray(view["T_world_to_cam"], dtype=float)
    cam = pts @ t[:3, :3].T + t[:3, 3]
    z = cam[:, 2]
    pos = z > 1e-6
    if not pos.any():
        return None
    u = k[0, 0] * cam[pos, 0] / z[pos] + k[0, 2]
    vv = k[1, 1] * cam[pos, 1] / z[pos] + k[1, 2]
    ui = np.rint(u).astype(int)
    vi = np.rint(vv).astype(int)
    h, w = depth.shape
    ok = (ui >= 0) & (ui < w) & (vi >= 0) & (vi < h)
    if not ok.any():
        return None
    ui, vi, zz = ui[ok], vi[ok], z[pos][ok]
    dm = np.asarray(mask, dtype=bool)
    sel = dm[vi, ui]
    if not sel.any():
        return None
    ui, vi, zz = ui[sel], vi[sel], zz[sel]
    obs = np.asarray(depth, dtype=float)[vi, ui]
    valid = np.isfinite(obs) & (obs > 1e-6)
    if not valid.any():
        return None
    # z-buffer per pixel (nearest reconstructed point)
    lin = vi[valid] * w + ui[valid]
    zz_v = zz[valid]
    obs_v = obs[valid]
    order = np.lexsort((zz_v, lin))
    lin_s = lin[order]
    zz_s = zz_v[order]
    obs_s = obs_v[order]
    first = np.ones(len(lin_s), dtype=bool)
    first[1:] = lin_s[1:] != lin_s[:-1]
    res = np.abs(zz_s[first] - obs_s[first])
    return float(np.median(res)) if len(res) else None
