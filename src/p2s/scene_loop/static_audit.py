"""Phase 5 P3: static audits from paper A.2.3.

Two report-only checks are implemented here and wired into the Phase 4 issue
ledger / audit path:

* **Silhouette audit** - per object, the observed object mask and the rendered
  model mask are measured along the object's wall-parallel width axis.  A
  relative width difference above 12% becomes an issue (height/depth are not
  reported because neighbouring masks confound them).
* **Edge readings** - for each view a straight 3D edge is fitted to the mask
  boundary back-projected with observed depth when at least half of the edge
  pixels agree within 2 cm.  Rays from viewing directions at least 12 degrees
  apart are intersected by least squares; three or more rays must meet within
  3 cm (two-ray readings are kept but flagged unchecked).  The fitted face
  offset against the model depth above 3 cm becomes an issue.

Both checks are intentionally report-only: they never edit programs or meshes.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

SILHOUETTE_WIDTH_REL_TOL = 0.12
EDGE_ROW_AGREE_M = 0.02
EDGE_MIN_RAY_ANGLE_DEG = 12.0
EDGE_MIN_RAYS = 3
EDGE_INTERSECTION_TOL_M = 0.03
FACE_OFFSET_TOL_M = 0.03


# --------------------------------------------------------------------------
# silhouette audit
# --------------------------------------------------------------------------

def _image_direction(view: Mapping[str, Any], world_dir: Sequence[float]
                     ) -> np.ndarray:
    """Project a world-space direction into the view's 2D pixel direction."""
    t = np.asarray(view["T_world_to_cam"], dtype=float)
    k = np.asarray(view["K"], dtype=float)
    cam_dir = t[:3, :3] @ np.asarray(world_dir, dtype=float)
    focal = float(k[0, 0])
    du = cam_dir[0] * focal
    dv = cam_dir[1] * focal
    if abs(du) < 1e-12 and abs(dv) < 1e-12:
        return np.array([1.0, 0.0])
    norm = math.hypot(du, dv)
    return np.array([du / norm, dv / norm])


def mask_width_pixels(mask: np.ndarray, direction: Sequence[float]) -> float:
    """Extent of a binary mask projected onto a 2D pixel direction."""
    mask = np.asarray(mask, dtype=bool)
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return 0.0
    direction = np.asarray(direction, dtype=float)
    norm = float(np.linalg.norm(direction))
    if norm <= 1e-12:
        direction = np.array([1.0, 0.0])
    else:
        direction = direction / norm
    projection = xs * direction[0] + ys * direction[1]
    return float(projection.max() - projection.min() + 1.0)


def silhouette_width_issue(model_mask: np.ndarray, observed_mask: np.ndarray,
                           direction: Sequence[float],
                           *, tolerance: float = SILHOUETTE_WIDTH_REL_TOL
                           ) -> dict[str, Any]:
    """Compare model and observed silhouette widths along ``direction``."""
    model_width = mask_width_pixels(model_mask, direction)
    observed_width = mask_width_pixels(observed_mask, direction)
    if observed_width <= 1e-9:
        return {"issue": False, "reason": "empty observed mask",
                "model_width_px": model_width, "observed_width_px": observed_width,
                "relative_error": None}
    relative = abs(model_width - observed_width) / observed_width
    return {"issue": bool(relative > float(tolerance)),
            "reason": (f"width differs by {relative:.3f} > {tolerance:.2f}"
                       if relative > tolerance else "within tolerance"),
            "model_width_px": model_width,
            "observed_width_px": observed_width,
            "relative_error": float(relative)}


def nearest_wall_width_axis(object_size: Sequence[float]) -> list[float]:
    """World direction of the width axis parallel to the nearest wall.

    The smaller horizontal extent is the depth away from the nearest wall; the
    larger horizontal extent is the width read along that wall.
    """
    sx, sy = float(object_size[0]), float(object_size[1])
    return [1.0, 0.0, 0.0] if sx >= sy else [0.0, 1.0, 0.0]


def _load_mask(path: Path) -> np.ndarray | None:
    try:
        if path.suffix == ".npy":
            return np.asarray(np.load(path), dtype=bool)
        from PIL import Image

        return np.asarray(Image.open(path).convert("L")) > 127
    except (OSError, ValueError):
        return None


def _lift_observed_mask(mask: np.ndarray, object_dir: Path,
                        scene_view: Mapping[str, Any]
                        ) -> np.ndarray | None:
    """Place a cropped object-evidence mask into the full scene frame.

    Phase 3 object evidence may be cropped to the planner region; the object's
    cameras.json carries the shifted principal point and resolution.  The
    canonical full-scene view has the scene resolution and K; recover the crop
    offset from the principal-point shift and paste the mask there.
    """
    mask = np.asarray(mask, dtype=bool)
    k_scene = np.asarray(scene_view["K"], dtype=float)
    height = int(scene_view.get("image_size", [0, 0])[1]
                 if scene_view.get("image_size") else 2 * k_scene[1, 2])
    width = int(scene_view.get("image_size", [0, 0])[0]
                if scene_view.get("image_size") else 2 * k_scene[0, 2])
    if mask.shape == (height, width):
        return mask
    cameras_path = object_dir / "cameras.json"
    if not cameras_path.exists():
        return None
    try:
        cameras = json.loads(cameras_path.read_text(encoding="utf-8"))
        resolution = cameras.get("resolution") or [mask.shape[1], mask.shape[0]]
        width_obj, height_obj = int(resolution[0]), int(resolution[1])
        if mask.shape != (height_obj, width_obj):
            return None
        object_view = next((v for v in cameras.get("views") or []
                            if str(v.get("name")) == str(scene_view.get("name"))),
                           (cameras.get("views") or [None])[0])
        if object_view is None:
            return None
        k_obj = np.asarray(object_view["K"], dtype=float)
        x0 = int(round(float(k_scene[0, 2]) - float(k_obj[0, 2])))
        y0 = int(round(float(k_scene[1, 2]) - float(k_obj[1, 2])))
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return None
    if x0 < 0 or y0 < 0 or x0 + width_obj > width or y0 + height_obj > height:
        return None
    full = np.zeros((height, width), dtype=bool)
    full[y0:y0 + height_obj, x0:x0 + width_obj] = mask
    return full


def silhouette_audit(run_dir: str | Path, scene_input: str | Path, *,
                     views: Sequence[str] | None = None,
                     tolerance: float = SILHOUETTE_WIDTH_REL_TOL,
                     object_masks: Mapping[str, Mapping[str, np.ndarray]] | None = None,
                     object_sizes: Mapping[str, Sequence[float]] | None = None,
                     camera_views: Mapping[str, Mapping[str, Any]] | None = None
                     ) -> dict[str, Any]:
    """Run the silhouette audit on a scene run (or on supplied masks)."""
    run_dir = Path(run_dir)
    scene_input = Path(scene_input)
    if camera_views is None:
        cameras = json.loads((scene_input / "cameras.json").read_text(encoding="utf-8"))
        camera_views = {str(view["name"]): view for view in cameras.get("views") or []}
    if object_masks is None or object_sizes is None:
        from p2s.scene_loop.render import object_pixel_maps, render_scene

        rendered = render_scene(run_dir, scene_input / "cameras.json",
                                views=list(views) if views else None,
                                modes=("segmentation",))
        import mujoco

        model = mujoco.MjModel.from_xml_path(str(run_dir / "scene" / "scene.xml"))
        object_masks = {}
        for view, segmentation in (rendered.get("segmentation") or {}).items():
            maps = object_pixel_maps(model, segmentation)["objects"]
            object_masks[str(view)] = dict(maps)
        object_sizes = {}
        for object_dir in sorted((run_dir / "objects").iterdir()):
            facts_path = object_dir / "facts.json"
            if facts_path.exists():
                try:
                    facts = json.loads(facts_path.read_text(encoding="utf-8"))
                    size = (facts.get("bbox") or {}).get("size")
                    if size:
                        object_sizes[object_dir.name] = [float(v) for v in size]
                except (OSError, ValueError):
                    pass
    entries: list[dict[str, Any]] = []
    issues: list[dict[str, Any]] = []
    objects_dir = run_dir / "objects"
    view_names = list(views) if views else sorted(camera_views)
    for object_dir in sorted(objects_dir.iterdir()) if objects_dir.is_dir() else []:
        object_id = object_dir.name
        if object_id not in (object_sizes or {}):
            continue
        width_axis = nearest_wall_width_axis(object_sizes[object_id])
        observed_dir = object_dir / "evidence" / "mask"
        if not observed_dir.is_dir():
            continue
        per_view = []
        bad_views = []
        for view_name in view_names:
            if view_name not in camera_views:
                continue
            observed = _load_mask(observed_dir / f"{view_name}.npy")
            if observed is None:
                observed = _load_mask(observed_dir / f"{view_name}.png")
            if observed is None:
                continue
            observed = _lift_observed_mask(observed, object_dir,
                                           camera_views[view_name])
            if observed is None:
                continue
            model_mask = (object_masks or {}).get(view_name, {}).get(object_id)
            if model_mask is None:
                continue
            model_mask = np.asarray(model_mask, dtype=bool)
            if model_mask.shape != observed.shape:
                continue
            direction = _image_direction(camera_views[view_name], width_axis)
            result = silhouette_width_issue(model_mask, observed, direction,
                                            tolerance=tolerance)
            per_view.append({"view": view_name, **result})
            if result["issue"]:
                bad_views.append(view_name)
        if bad_views:
            entry = {"object_id": object_id, "kind": "silhouette_width",
                     "views": sorted(bad_views), "width_axis": width_axis,
                     "per_view": per_view}
            entries.append(entry)
            issues.append(entry)
    return {"entries": entries, "issues": issues,
            "objects_checked": len({e["object_id"] for e in entries}),
            "threshold": tolerance}


# --------------------------------------------------------------------------
# edge readings
# --------------------------------------------------------------------------

def _backproject(uv: np.ndarray, depth: np.ndarray,
                 view: Mapping[str, Any]) -> np.ndarray:
    k = np.asarray(view["K"], dtype=float)
    t = np.asarray(view["T_world_to_cam"], dtype=float)
    fx, fy = float(k[0, 0]), float(k[1, 1])
    cx, cy = float(k[0, 2]), float(k[1, 2])
    x = (uv[:, 0] - cx) / fx * depth
    y = (uv[:, 1] - cy) / fy * depth
    z = depth
    cam = np.stack([x, y, z], axis=1)
    rotation = t[:3, :3]
    translation = t[:3, 3]
    return (cam - translation) @ rotation  # R^T (cam - t)


def fit_line(points: np.ndarray) -> dict[str, Any]:
    """Least-squares 3D line through points; returns point/direction/inliers."""
    points = np.asarray(points, dtype=float)
    if len(points) < 2:
        return {"ok": False, "reason": "too few points"}
    centroid = points.mean(axis=0)
    centered = points - centroid
    try:
        _u, _s, vh = np.linalg.svd(centered, full_matrices=False)
    except np.linalg.LinAlgError:
        return {"ok": False, "reason": "svd failed"}
    direction = vh[0]
    norm = float(np.linalg.norm(direction))
    if norm < 1e-12:
        return {"ok": False, "reason": "degenerate direction"}
    direction = direction / norm
    offsets = centered - (centered @ direction)[:, None] * direction[None, :]
    residuals = np.linalg.norm(offsets, axis=1)
    inliers = residuals <= EDGE_ROW_AGREE_M
    return {"ok": bool(inliers.mean() >= 0.5),
            "point": centroid, "direction": direction,
            "inlier_fraction": float(inliers.mean()),
            "residual_median": float(np.median(residuals)),
            "points": points[inliers]}


def mask_boundary_rays(mask: np.ndarray, depth: np.ndarray,
                       view: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Fit straight 3D edge rays to the left/right mask boundaries of one view."""
    mask = np.asarray(mask, dtype=bool)
    depth = np.asarray(depth, dtype=np.float32)
    height, width = mask.shape
    rays: list[dict[str, Any]] = []
    for side in ("left", "right"):
        uv_list = []
        depth_list = []
        for row in range(height):
            columns = np.nonzero(mask[row])[0]
            if len(columns) == 0:
                continue
            column = int(columns[0] if side == "left" else columns[-1])
            value = float(depth[row, column])
            if not np.isfinite(value) or value <= 0.05:
                continue
            uv_list.append([float(column), float(row)])
            depth_list.append(value)
        if len(uv_list) < 4:
            continue
        points = _backproject(np.asarray(uv_list, dtype=float),
                              np.asarray(depth_list, dtype=float), view)
        line = fit_line(points)
        if line.get("ok"):
            rays.append({"side": side, "point": line["point"],
                         "direction": line["direction"],
                         "inlier_fraction": line["inlier_fraction"],
                         "n_points": int(len(points))})
    return rays


def _view_direction(view: Mapping[str, Any]) -> np.ndarray:
    t = np.asarray(view["T_world_to_cam"], dtype=float)
    forward = t[:3, :3].T @ np.array([0.0, 0.0, 1.0])
    norm = float(np.linalg.norm(forward))
    return forward / norm if norm > 1e-12 else np.array([0.0, 0.0, 1.0])


def intersect_rays(rays: Sequence[Mapping[str, Any]],
                   view_directions: Sequence[Sequence[float]] | None = None,
                   *, min_angle_deg: float = EDGE_MIN_RAY_ANGLE_DEG,
                   tolerance: float = EDGE_INTERSECTION_TOL_M
                   ) -> dict[str, Any]:
    """Least-squares intersection of 3D rays; 3+ rays must meet within 3 cm."""
    if len(rays) < 2:
        return {"ok": False, "checked": False, "reason": "fewer than two rays",
                "rays": len(rays)}
    selected = []
    directions = []
    for index, ray in enumerate(rays):
        if view_directions is not None and index < len(view_directions):
            view_dir = np.asarray(view_directions[index], dtype=float)
        else:
            view_dir = np.asarray(ray.get("view_direction", [0, 0, 1]), dtype=float)
        compatible = True
        for other in directions:
            cosine = abs(float(np.dot(view_dir, other)) /
                         max(float(np.linalg.norm(view_dir) * np.linalg.norm(other)), 1e-12))
            angle = math.degrees(math.acos(min(1.0, cosine)))
            if angle < min_angle_deg:
                compatible = False
                break
        if compatible:
            selected.append(ray)
            directions.append(view_dir)
    if len(selected) < 2:
        return {"ok": False, "checked": False,
                "reason": "no two rays with sufficient view angle",
                "rays": len(selected)}
    a = np.zeros((3, 3))
    b = np.zeros(3)
    for ray in selected:
        point = np.asarray(ray["point"], dtype=float)
        direction = np.asarray(ray["direction"], dtype=float)
        norm = float(np.linalg.norm(direction))
        if norm < 1e-12:
            continue
        direction = direction / norm
        projection = np.eye(3) - np.outer(direction, direction)
        a += projection
        b += projection @ point
    try:
        solution = np.linalg.lstsq(a, b, rcond=None)[0]
    except np.linalg.LinAlgError:
        return {"ok": False, "checked": False, "reason": "singular system",
                "rays": len(selected)}
    residuals = []
    for ray in selected:
        point = np.asarray(ray["point"], dtype=float)
        direction = np.asarray(ray["direction"], dtype=float)
        direction = direction / max(float(np.linalg.norm(direction)), 1e-12)
        offset = solution - point
        perpendicular = offset - float(np.dot(offset, direction)) * direction
        residuals.append(float(np.linalg.norm(perpendicular)))
    max_residual = max(residuals)
    rms = float(np.sqrt(np.mean(np.square(residuals))))
    checked = len(selected) >= EDGE_MIN_RAYS
    return {"ok": bool((not checked) or max_residual <= tolerance),
            "checked": bool(checked),
            "point": solution.tolist(),
            "rays": len(selected),
            "max_residual_m": max_residual,
            "rms_residual_m": rms,
            "tolerance_m": tolerance,
            "flagged_unchecked": not checked}


def face_offset_issue(edge_point: Sequence[float],
                      observed_view: Mapping[str, Any],
                      model_depth: np.ndarray,
                      *, tolerance: float = FACE_OFFSET_TOL_M
                      ) -> dict[str, Any]:
    """Distance between an observed edge point and the model depth surface."""
    point = np.asarray(edge_point, dtype=float).reshape(3)
    t = np.asarray(observed_view["T_world_to_cam"], dtype=float)
    k = np.asarray(observed_view["K"], dtype=float)
    cam = t[:3, :3] @ point + t[:3, 3]
    if cam[2] <= 1e-6:
        return {"issue": False, "offset_m": None, "reason": "behind camera"}
    u = float(k[0, 0] * cam[0] / cam[2] + k[0, 2])
    v = float(k[1, 1] * cam[1] / cam[2] + k[1, 2])
    height, width = model_depth.shape[:2]
    ui = int(round(u))
    vi = int(round(v))
    if not (0 <= ui < width and 0 <= vi < height):
        return {"issue": False, "offset_m": None, "reason": "outside image"}
    predicted = float(model_depth[vi, ui])
    if not np.isfinite(predicted) or predicted <= 0.05:
        return {"issue": False, "offset_m": None, "reason": "no model depth"}
    offset = abs(float(cam[2]) - predicted)
    return {"issue": bool(offset > float(tolerance)), "offset_m": offset,
            "reason": (f"face offset {offset:.3f} m > {tolerance:.2f} m"
                       if offset > tolerance else "within tolerance")}


def edge_readings_audit(run_dir: str | Path, scene_input: str | Path, *,
                        views: Sequence[str] | None = None,
                        tolerance: float = FACE_OFFSET_TOL_M,
                        object_masks: Mapping[str, Mapping[str, np.ndarray]] | None = None,
                        observed_depths: Mapping[str, Mapping[str, np.ndarray]] | None = None,
                        model_depths: Mapping[str, Mapping[str, np.ndarray]] | None = None,
                        camera_views: Mapping[str, Mapping[str, Any]] | None = None
                        ) -> dict[str, Any]:
    """Run the edge-reading audit on a scene run (or supplied masks/depths)."""
    run_dir = Path(run_dir)
    scene_input = Path(scene_input)
    if camera_views is None:
        cameras = json.loads((scene_input / "cameras.json").read_text(encoding="utf-8"))
        camera_views = {str(view["name"]): view for view in cameras.get("views") or []}
    if object_masks is None or observed_depths is None or model_depths is None:
        from p2s.scene_loop.render import object_pixel_maps, render_scene

        rendered = render_scene(run_dir, scene_input / "cameras.json",
                                views=list(views) if views else None,
                                modes=("depth", "segmentation"))
        import mujoco

        model = mujoco.MjModel.from_xml_path(str(run_dir / "scene" / "scene.xml"))
        object_masks = {}
        model_depths = {}
        for view, segmentation in (rendered.get("segmentation") or {}).items():
            maps = object_pixel_maps(model, segmentation)["objects"]
            object_masks[str(view)] = dict(maps)
            model_depths[str(view)] = rendered["depth"].get(view)
        observed_depths = {}
        for path in sorted((scene_input / "depth").glob("*.npy")):
            observed_depths[path.stem] = np.load(path).astype(np.float32)
    issues: list[dict[str, Any]] = []
    entries: list[dict[str, Any]] = []
    objects_dir = run_dir / "objects"
    view_names = list(views) if views else sorted(camera_views)
    for object_dir in sorted(objects_dir.iterdir()) if objects_dir.is_dir() else []:
        object_id = object_dir.name
        observed_dir = object_dir / "evidence" / "mask"
        if not observed_dir.is_dir():
            continue
        for view_name in view_names:
            view = camera_views.get(view_name)
            if view is None or view_name not in observed_depths:
                continue
            mask = _load_mask(observed_dir / f"{view_name}.npy")
            if mask is None:
                mask = _load_mask(observed_dir / f"{view_name}.png")
            if mask is None:
                continue
            model_depth = model_depths.get(view_name)
            if model_depth is None:
                continue
            mask = _lift_observed_mask(mask, object_dir, view)
            if mask is None or mask.shape != np.asarray(model_depth).shape:
                continue
            rays = mask_boundary_rays(mask, observed_depths[view_name], view)
            if not rays:
                continue
            view_dirs = [_view_direction(view) for _ in rays]
            # Single-view rays are combined below per object; retain raw rays.
            entries[-len(rays):] = [
                {"object_id": object_id, "view": view_name, "side": ray["side"],
                 "ray": ray, "view_direction": view_dirs[i],
                 "inlier_fraction": ray["inlier_fraction"],
                 "n_points": ray["n_points"]}
                for i, ray in enumerate(rays)]
        # Object-level combination happens after collecting all views below.
    # Aggregate per object and side across views.
    by_object: dict[str, list[dict[str, Any]]] = {}
    for entry in entries:
        if "ray" in entry:
            by_object.setdefault(entry["object_id"], []).append(entry)
    for object_id, items in sorted(by_object.items()):
        sides = sorted({item["side"] for item in items})
        for side in sides:
            side_items = [item for item in items if item["side"] == side]
            rays = [item["ray"] for item in side_items]
            directions = [item["view_direction"] for item in side_items]
            combined = intersect_rays(rays, directions)
            if combined.get("point") is None:
                continue
            offsets = []
            for item in side_items:
                view_name = item["view"]
                model_depth = model_depths.get(view_name)
                if model_depth is None:
                    continue
                check = face_offset_issue(combined["point"],
                                          camera_views[view_name], model_depth,
                                          tolerance=tolerance)
                if check.get("offset_m") is not None:
                    offsets.append({**check, "view": view_name})
            max_offset = max((item["offset_m"] for item in offsets), default=None)
            issue = bool(max_offset is not None and max_offset > tolerance)
            result = {
                "object_id": object_id,
                "kind": "edge_reading",
                "side": side,
                "views": sorted({item["view"] for item in side_items}),
                "rays": combined["rays"],
                "checked": combined["checked"],
                "flagged_unchecked": combined.get("flagged_unchecked", False),
                "intersection_max_residual_m": combined.get("max_residual_m"),
                "face_offset_m": max_offset,
                "issue": issue,
                "offsets": offsets,
            }
            if issue:
                issues.append(result)
            entries.append(result)
    filtered = [entry for entry in entries if "ray" not in entry]
    return {"entries": filtered, "issues": issues,
            "threshold_m": tolerance}
