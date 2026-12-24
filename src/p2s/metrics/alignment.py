"""Evaluation-side scene-frame alignment instruments (Phase 10 P0/P1).

Two similarity instruments map the runtime (estimated-camera) frame to the GT
scene frame for placement evaluation:

* ``umeyama`` - Phase 8/9 instrument: least-squares similarity on the 16
  camera centres (Umeyama 1991);
* ``plane_anchored`` - Phase 10 instrument (protocol v4): the floor plane is
  fitted from runtime depth (GT-free: only estimated cameras + MoGe depth),
  the orbit camera rig plane gives the up axis, the floor plane anchors z to
  the GT floor plane and metric scale from the GT orbit camera height; yaw
  and horizontal translation use the camera rig centroid (same information
  class as Umeyama).  GT is used only on the evaluation side to define the
  anchor (GT floor plane / GT orbit camera height); the runtime chain stays
  GT-free.

Both return the same ``{"rotation", "scale", "translation", "rms_m"}`` schema
consumed by ``tools/phase8/gap_closure_eval.py``.
"""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

import numpy as np


def center_and_rotation(view: Mapping[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    T = np.asarray(view["T_world_to_cam"], dtype=np.float64)
    R_wc = T[:3, :3]
    t_wc = T[:3, 3]
    return -R_wc.T @ t_wc, R_wc


def fit_similarity(src: np.ndarray, dst: np.ndarray) -> dict[str, Any]:
    """Least-squares similarity ``dst ~= s * R @ src + t`` (Umeyama 1991)."""
    src = np.asarray(src, dtype=np.float64)
    dst = np.asarray(dst, dtype=np.float64)
    n = src.shape[0]
    mu_src = src.mean(axis=0)
    mu_dst = dst.mean(axis=0)
    x = src - mu_src
    y = dst - mu_dst
    cov = (y.T @ x) / n
    u, singular, vt = np.linalg.svd(cov)
    d = np.eye(3)
    if np.linalg.det(u) * np.linalg.det(vt) < 0:
        d[2, 2] = -1.0
    rotation = u @ d @ vt
    var_src = float(np.sum(x ** 2) / n)
    scale = float(np.trace(np.diag(singular) @ d) / var_src) if var_src > 1e-15 else 1.0
    translation = mu_dst - scale * rotation @ mu_src
    residual = scale * (src @ rotation.T) + translation - dst
    return {"rotation": rotation.tolist(), "scale": scale,
            "translation": translation.tolist(),
            "rms_m": float(np.sqrt(np.mean(np.sum(residual ** 2, axis=1))))}


def _views_by_name(cameras: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    return {str(v["name"]): v for v in cameras.get("views") or []}


def _orbit_names(views: Mapping[str, Any]) -> list[str]:
    names = [n for n in views if n.startswith("orbit")]
    return names or list(views)


def _camera_rig(cameras: Mapping[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    views = _views_by_name(cameras)
    centers, downs = [], []
    for name in _orbit_names(views):
        c, R = center_and_rotation(views[name])
        centers.append(c)
        downs.append(R[1])
    return np.stack(centers), np.stack(downs)


def _orbit_up(down_axes: np.ndarray, centers: np.ndarray) -> np.ndarray:
    mu = centers.mean(axis=0)
    _, _, vt = np.linalg.svd(centers - mu)
    up = vt[-1]
    if float(np.dot(up, -down_axes.mean(axis=0))) < 0:
        up = -up
    return up


def _minimal_rotation_to_z(up: np.ndarray) -> np.ndarray:
    up = np.asarray(up, dtype=np.float64)
    up = up / max(float(np.linalg.norm(up)), 1e-12)
    z = np.array([0.0, 0.0, 1.0])
    cross = np.cross(up, z)
    norm = float(np.linalg.norm(cross))
    dot = float(np.clip(np.dot(up, z), -1.0, 1.0))
    if norm < 1e-12:
        if dot > 0:
            return np.eye(3)
        return np.diag([1.0, -1.0, -1.0])
    axis = cross / norm
    angle = math.atan2(norm, dot)
    K = np.array([[0, -axis[2], axis[1]],
                  [axis[2], 0, -axis[0]],
                  [-axis[1], axis[0], 0]])
    return np.eye(3) + math.sin(angle) * K + (1.0 - math.cos(angle)) * (K @ K)


def _rz(theta: float) -> np.ndarray:
    c, s = math.cos(theta), math.sin(theta)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def align_umeyama(estimated_cameras: Mapping[str, Any],
                  gt_cameras: Mapping[str, Any]) -> dict[str, Any]:
    est = _views_by_name(estimated_cameras)
    gt = _views_by_name(gt_cameras)
    names = [n for n in gt if n in est]
    if not names:
        raise ValueError("no common camera views for alignment")
    src = np.stack([center_and_rotation(est[n])[0] for n in names])
    dst = np.stack([center_and_rotation(gt[n])[0] for n in names])
    result = fit_similarity(src, dst)
    result["views"] = names
    result["method"] = "umeyama"
    return result


def fit_runtime_floor_plane(estimated_cameras: Mapping[str, Any],
                            depths: Mapping[str, np.ndarray], *,
                            gt_camera_height: float | None = None,
                            max_planes: int = 14, iterations: int = 350,
                            min_inliers: int = 80, tol_m: float = 0.02,
                            min_support_views: int = 6,
                            seed: int = 0) -> dict[str, Any] | None:
    """Fit the floor plane from runtime depth (GT-free).

    Returns ``{"normal", "offset", "distance_below_centroid", ...}`` with the
    normal oriented upward, or ``None`` when no plausible floor plane exists.
    """
    from p2s.measurement.planes import fit_planes

    views = _views_by_name(estimated_cameras)
    orbit = _orbit_names(views)
    centers, downs = _camera_rig(estimated_cameras)
    up = _orbit_up(downs, centers)
    mu = centers.mean(axis=0)
    # Downsample depth 2x for speed (K scaled accordingly).
    ds_depths: dict[str, np.ndarray] = {}
    ds_cameras = {"views": []}
    for view in estimated_cameras.get("views") or []:
        name = str(view["name"])
        if name not in depths:
            continue
        depth = np.asarray(depths[name], dtype=np.float64)
        ds_depths[name] = depth[::2, ::2]
        k = np.asarray(view["K"], dtype=float).copy()
        k[0, 0] *= 0.5
        k[1, 1] *= 0.5
        k[0, 2] = (k[0, 2] + 0.5) / 2.0 - 0.25
        k[1, 2] = (k[1, 2] + 0.5) / 2.0 - 0.25
        # keep the exact half-pixel mapping of pixel centres: u' = (u+0.5)/2 - 0.5
        k[0, 2] = (float(np.asarray(view["K"])[0, 2]) + 0.5) / 2.0 - 0.5
        k[1, 2] = (float(np.asarray(view["K"])[1, 2]) + 0.5) / 2.0 - 0.5
        ds_cameras["views"].append(dict(view, K=k.tolist()))
    if len(ds_depths) < 2:
        return None
    res = fit_planes(ds_depths, ds_cameras, tol_m=tol_m,
                     max_planes=max_planes, iterations=iterations,
                     min_inliers=min_inliers, seed=seed)
    candidates = []
    for plane in res.get("planes") or []:
        n = np.asarray(plane["normal"], dtype=float)
        d = float(plane["offset"])
        du = float(np.dot(n, up))
        if abs(du) < 0.90:
            continue
        if du < 0:
            n, d, du = -n, -d, -du
        dist = float(np.dot(n, mu) + d)  # signed distance from rig centroid
        if not (0.4 <= dist <= 3.2):
            continue
        if gt_camera_height is not None and not (
                0.70 * gt_camera_height <= dist <= 1.45 * gt_camera_height):
            continue
        if plane["inlier_count"] < max(500, int(0.01 * res.get("n_points", 0))):
            continue
        if plane.get("support_views", 0) < min_support_views:
            continue
        candidates.append({
            "normal": n.tolist(),
            "offset": d,
            "distance_below_centroid": dist,
            "inlier_count": int(plane["inlier_count"]),
            "support_views": int(plane.get("support_views", 0)),
            "dot_up": du,
        })
    if not candidates:
        return None
    # Floor = the lowest horizontal structural plane below the camera rig.
    candidates.sort(key=lambda c: (-c["distance_below_centroid"], -c["inlier_count"]))
    best = candidates[0]
    best["candidates"] = len(candidates)
    best["all_support_views"] = int(res.get("n_points", 0))
    return best


def align_plane_anchored(estimated_cameras: Mapping[str, Any],
                         gt_cameras: Mapping[str, Any],
                         depths: Mapping[str, np.ndarray], *,
                         gt_floor_z: float = 0.0,
                         fallback_umeyama: bool = True) -> dict[str, Any]:
    """Phase 10 primary instrument: floor-plane anchored similarity."""
    umeyama = align_umeyama(estimated_cameras, gt_cameras)
    est_centers, _ = _camera_rig(estimated_cameras)
    gt_centers, _ = _camera_rig(gt_cameras)
    gt_height = float(np.mean(gt_centers[:, 2]) - float(gt_floor_z))
    floor = fit_runtime_floor_plane(estimated_cameras, depths,
                                    gt_camera_height=gt_height)
    if floor is None:
        if not fallback_umeyama:
            raise ValueError("no floor plane found and fallback disabled")
        result = dict(umeyama)
        result["method"] = "plane_anchored_fallback_umeyama"
        result["fallback"] = True
        result["floor_plane"] = None
        return result
    n_up = np.asarray(floor["normal"], dtype=float)
    d_up = float(floor["offset"])
    # scale: GT orbit camera height above the GT floor / runtime floor distance
    scale = gt_height / float(floor["distance_below_centroid"])
    # rotation: map floor normal to GT +z, keep Umeyama horizontal yaw
    R_up = _minimal_rotation_to_z(n_up)
    A_rot = np.asarray(umeyama["rotation"], dtype=float)
    M = A_rot @ R_up.T
    theta = math.atan2(float(M[1, 0]), float(M[0, 0]))
    R_pa = _rz(theta) @ R_up
    # translation: floor plane -> GT floor z, orbit centroid xy -> GT centroid xy
    rt_mu = est_centers.mean(axis=0)
    gt_mu = gt_centers.mean(axis=0)
    p0 = -d_up * n_up  # closest point on runtime floor plane to origin
    mapped_centroid = scale * (R_pa @ rt_mu)
    t = np.zeros(3)
    t[0] = gt_mu[0] - mapped_centroid[0]
    t[1] = gt_mu[1] - mapped_centroid[1]
    t[2] = float(gt_floor_z) - scale * float((R_pa @ p0)[2])
    # camera-centre rms of the plane-anchored transform
    mapped_centers = scale * (est_centers @ R_pa.T) + t
    rms = float(np.sqrt(np.mean(np.sum((mapped_centers - gt_centers) ** 2, axis=1))))
    return {
        "rotation": R_pa.tolist(),
        "scale": float(scale),
        "translation": t.tolist(),
        "rms_m": rms,
        "views": umeyama.get("views"),
        "method": "plane_anchored",
        "fallback": False,
        "floor_plane": floor,
        "gt_floor_z": float(gt_floor_z),
        "gt_orbit_height": gt_height,
        "umeyama_scale": float(umeyama["scale"]),
        "umeyama_rms_m": float(umeyama["rms_m"]),
    }


def gt_floor_plane_z(gt_scene_xml: str) -> float:
    """GT floor plane z (evaluation-side anchor definition)."""
    import xml.etree.ElementTree as ET

    tree = ET.parse(gt_scene_xml)
    root = tree.getroot()
    # Look for the room floor geom and compute its top surface z.
    try:
        import mujoco

        model = mujoco.MjModel.from_xml_path(str(gt_scene_xml))
        data = mujoco.MjData(model)
        mujoco.mj_forward(model, data)
        for gid in range(int(model.ngeom)):
            name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_GEOM, gid) or ""
            if name.startswith("floor_room") and "backing" not in name:
                pos = np.asarray(data.geom_xpos[gid], dtype=float)
                size = np.asarray(model.geom_size[gid], dtype=float)
                if int(model.geom_type[gid]) == int(mujoco.mjtGeom.mjGEOM_BOX):
                    return float(pos[2] + size[2])
    except Exception:
        pass
    _ = root
    return 0.0
