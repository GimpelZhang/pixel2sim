"""Phase 10 P2: parametric room structure geometry (walls / floor / counters).

Multi-view runtime depth is back-projected through the estimated cameras and
fitted with RANSAC planes (GT-free runtime; no GT is read here).  The orbit
camera rig's centre plane defines "up"; the lowest horizontal structural plane
is the floor, vertical planes are walls, and horizontal planes 0.55-1.15 m
above the floor are counter tops.  Each plane's inlier points provide the
extent of a thin parametric box (extruded slab/prism).  Entities are emitted
as MJCF bodies with:

* a visual box geom (group=2, contype=0/conaffinity=0, flat parametric rgba,
  NO observation textures / backdrops — clean-render discipline);
* a collision box geom (group=3) with contact-semantic flags
  (floor/counter/wall contype=1 conaffinity=1, margin 0).

Output manifest: ``{"scene_id", "entities": [...], "structure_area_ratio",
"present": {"floor": bool, "walls": int, "counter": int}}``.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

from p2s.measurement.carving import backproject_view

FLOOR_GAP_RANGE_M = (0.5, 3.2)
COUNTER_HEIGHT_RANGE_M = (0.55, 1.15)
WALL_THICKNESS_M = 0.04
SLAB_THICKNESS_M = 0.04
STRUCTURE_COLORS = {
    "floor": "0.52 0.44 0.34 1",   # warm wood/tile
    "wall": "0.86 0.84 0.80 1",    # neutral plaster
    "counter": "0.72 0.72 0.70 1",  # stone / laminate
}
FLOOR_COLLISION_CONTYPE = 1
FLOOR_COLLISION_CONAFFINITY = 1


def _views(cameras: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    return {str(v["name"]): v for v in cameras.get("views") or []}


def orbit_up(cameras: Mapping[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    """Up axis (unit) and orbit-rig centroid from the estimated cameras."""
    views = _views(cameras)
    names = [n for n in views if n.startswith("orbit")] or list(views)
    centers, downs = [], []
    for name in names:
        T = np.asarray(views[name]["T_world_to_cam"], dtype=float)
        R, t = T[:3, :3], T[:3, 3]
        centers.append(-R.T @ t)
        downs.append(R[1])
    centers = np.stack(centers)
    mu = centers.mean(axis=0)
    _, _, vt = np.linalg.svd(centers - mu)
    up = vt[-1]
    if float(np.dot(up, -np.stack(downs).mean(axis=0))) < 0:
        up = -up
    return up / max(float(np.linalg.norm(up)), 1e-12), mu


def fit_planes_with_inliers(depths: Mapping[str, np.ndarray],
                            cameras: Mapping[str, Any], *,
                            tol_m: float = 0.02, max_planes: int = 12,
                            iterations: int = 300, min_inliers: int = 80,
                            max_points: int = 120000,
                            seed: int = 0) -> dict[str, Any]:
    """RANSAC plane extraction that retains inlier points for extents."""
    rng = np.random.default_rng(seed)
    views = _views(cameras)
    chunks: list[np.ndarray] = []
    view_ids: list[np.ndarray] = []
    for idx, name in enumerate(sorted(depths)):
        if name not in views:
            continue
        depth = np.asarray(depths[name], dtype=float)
        mask = np.isfinite(depth) & (depth > 1e-6)
        pts = backproject_view(mask, depth, views[name])
        if len(pts):
            chunks.append(pts)
            view_ids.append(np.full(len(pts), idx, dtype=np.int32))
    if not chunks:
        raise ValueError("no valid depth points")
    pts = np.concatenate(chunks, axis=0)
    ids = np.concatenate(view_ids, axis=0)
    if len(pts) > max_points:
        pick = rng.choice(len(pts), size=max_points, replace=False)
        pts, ids = pts[pick], ids[pick]
    remaining = np.arange(len(pts))
    planes: list[dict[str, Any]] = []
    for _ in range(max_planes):
        if len(remaining) < max(3, min_inliers):
            break
        pool = pts[remaining]
        best = None
        for _ in range(iterations):
            sample = rng.choice(len(pool), size=3, replace=False)
            p0, p1, p2 = pool[sample]
            normal = np.cross(p1 - p0, p2 - p0)
            norm = float(np.linalg.norm(normal))
            if norm < 1e-9:
                continue
            normal = normal / norm
            d = -float(normal @ p0)
            dist = np.abs(pool @ normal + d)
            inl = np.nonzero(dist <= tol_m)[0]
            if best is None or len(inl) > len(best[1]):
                best = (normal, inl, d)
        if best is None or len(best[1]) < min_inliers:
            break
        normal, inl_local, d = best
        inlier_global = remaining[inl_local]
        inlier_pts = pts[inlier_global]
        inlier_ids = ids[inlier_global]
        # Refit plane by SVD on inliers.
        centroid = inlier_pts.mean(axis=0)
        _, _, vt = np.linalg.svd(inlier_pts - centroid)
        normal = vt[-1]
        d = -float(normal @ centroid)
        planes.append({
            "normal": normal.tolist(),
            "offset": d,
            "inlier_count": int(len(inlier_global)),
            "support_views": int(len(np.unique(inlier_ids))),
            "points": inlier_pts,
        })
        remaining = np.setdiff1d(remaining, inlier_global, assume_unique=False)
    return {"planes": planes, "n_points": int(len(pts))}


def _plane_basis(normal: np.ndarray, up: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """In-plane axes (t horizontal, v vertical-ish) for an oriented plane."""
    if abs(float(normal @ up)) > 0.5:
        # horizontal plane: pick an arbitrary in-plane axis
        ref = np.array([1.0, 0.0, 0.0])
        if abs(float(ref @ normal)) > 0.9:
            ref = np.array([0.0, 1.0, 0.0])
        t = ref - (ref @ normal) * normal
        t /= np.linalg.norm(t)
        v = np.cross(normal, t)
        return t, v
    t = np.cross(up, normal)
    t /= max(float(np.linalg.norm(t)), 1e-12)
    v = up - (up @ normal) * normal
    v /= max(float(np.linalg.norm(v)), 1e-12)
    return t, v


def _extent_box(points: np.ndarray, normal: np.ndarray, up: np.ndarray, *,
                thickness: float, outward: np.ndarray,
                lo_pct: float = 1.0, hi_pct: float = 99.0) -> dict[str, Any]:
    """Thin box around the in-plane extent of ``points``."""
    t_axis, v_axis = _plane_basis(normal, up)
    centroid = points.mean(axis=0)
    rel = points - centroid
    u = rel @ t_axis
    v = rel @ v_axis
    u_lo, u_hi = np.percentile(u, [lo_pct, hi_pct])
    v_lo, v_hi = np.percentile(v, [lo_pct, hi_pct])
    u_mid, v_mid = (u_lo + u_hi) / 2.0, (v_lo + v_hi) / 2.0
    length_u = max(float(u_hi - u_lo), 0.05)
    length_v = max(float(v_hi - v_lo), 0.05)
    center = centroid + u_mid * t_axis + v_mid * v_axis + outward * (thickness / 2.0)
    size = np.array([length_u, length_v, thickness])
    # right-handed orthonormal frame for the box (the box is symmetric in z;
    # ``outward`` already positions the slab on the correct side of the plane)
    third = np.cross(t_axis, v_axis)
    third /= max(float(np.linalg.norm(third)), 1e-12)
    v_axis = np.cross(third, t_axis)
    axes = np.stack([t_axis, v_axis, third], axis=1)  # columns
    return {
        "center": center.tolist(),
        "size": (length_u, length_v, thickness),
        "axes": axes.tolist(),
        "surface_area": float(length_u * length_v),
    }


def extract_room_structure(scene_id: str, cameras: Mapping[str, Any],
                           depths: Mapping[str, np.ndarray], *,
                           structure_planes: dict[str, Any] | None = None
                           ) -> dict[str, Any]:
    """Extract parametric floor / walls / counters from runtime depth."""
    up, rig_centroid = orbit_up(cameras)
    if structure_planes is None:
        fitted = fit_planes_with_inliers(depths, cameras)
    else:
        fitted = structure_planes
    horizontal: list[dict[str, Any]] = []
    vertical: list[dict[str, Any]] = []
    for plane in fitted["planes"]:
        n = np.asarray(plane["normal"], dtype=float)
        d = float(plane["offset"])
        du = float(np.dot(n, up))
        if abs(du) >= 0.88:
            if du < 0:
                n, d, du = -n, -d, -du
            gap = float(np.dot(n, rig_centroid) + d)  # centroid above plane
            horizontal.append({**plane, "normal": n.tolist(), "offset": d,
                               "gap": gap})
        elif abs(du) <= 0.25:
            # orient normal toward the rig (inward)
            if float(np.dot(n, rig_centroid) + d) < 0:
                n, d = -n, -d
            vertical.append({**plane, "normal": n.tolist(), "offset": d})

    entities: list[dict[str, Any]] = []
    floor = None
    candidates = [h for h in horizontal
                  if FLOOR_GAP_RANGE_M[0] <= h["gap"] <= FLOOR_GAP_RANGE_M[1]
                  and h["support_views"] >= 2 and h["inlier_count"] >= 400]
    if candidates:
        candidates.sort(key=lambda h: (-h["gap"], -h["inlier_count"]))
        floor = candidates[0]
        box = _extent_box(floor["points"], np.asarray(floor["normal"]),
                          up, thickness=SLAB_THICKNESS_M,
                          outward=-np.asarray(floor["normal"]))
        entities.append({
            "id": "room__floor", "name": "room__floor", "kind": "floor",
            "center": box["center"], "size": box["size"],
            "axes": box["axes"], "surface_area": box["surface_area"],
            "plane": {"normal": floor["normal"], "offset": floor["offset"],
                      "gap": floor["gap"]},
            "inlier_count": floor["inlier_count"],
            "support_views": floor["support_views"],
        })

    # walls: dedupe similar planes, keep dominant vertical planes
    walls: list[dict[str, Any]] = []
    for plane in sorted(vertical, key=lambda p: (-p["inlier_count"],)):
        if plane["inlier_count"] < 500 or plane["support_views"] < 2:
            continue
        n = np.asarray(plane["normal"])
        duplicate = False
        for existing in walls:
            ne = np.asarray(existing["normal"])
            if abs(float(n @ ne)) > 0.985 and abs(plane["offset"] - existing["offset"]) < 0.15:
                duplicate = True
                break
        if duplicate:
            continue
        walls.append(plane)
        if len(walls) >= 4:
            break
    for index, wall in enumerate(walls):
        n = np.asarray(wall["normal"], dtype=float)
        away = -n  # outward (behind the wall surface)
        box = _extent_box(wall["points"], n, up,
                          thickness=WALL_THICKNESS_M, outward=away)
        entities.append({
            "id": f"room__wall_{index}", "name": f"room__wall_{index}",
            "kind": "wall", "center": box["center"], "size": box["size"],
            "axes": box["axes"], "surface_area": box["surface_area"],
            "plane": {"normal": wall["normal"], "offset": wall["offset"]},
            "inlier_count": wall["inlier_count"],
            "support_views": wall["support_views"],
        })

    # counters: horizontal slabs at counter height above the floor
    if floor is not None:
        floor_points = floor["points"]
        counters: list[dict[str, Any]] = []
        for h in sorted(horizontal, key=lambda p: -p["inlier_count"]):
            if h is floor:
                continue
            height = floor["gap"] - h["gap"]
            if not (COUNTER_HEIGHT_RANGE_M[0] <= height
                    <= COUNTER_HEIGHT_RANGE_M[1]):
                continue
            if h["inlier_count"] < 1200 or h["support_views"] < 2:
                continue
            duplicate = False
            for existing in counters:
                if abs(existing["gap"] - h["gap"]) < 0.06:
                    duplicate = True
                    break
            if duplicate:
                continue
            counters.append(h)
            if len(counters) >= 3:
                break
        _ = floor_points
        for index, counter in enumerate(counters):
            n_down = -np.asarray(counter["normal"])
            box = _extent_box(counter["points"], np.asarray(counter["normal"]),
                              up, thickness=SLAB_THICKNESS_M, outward=n_down)
            entities.append({
                "id": f"room__counter_{index}",
                "name": f"room__counter_{index}", "kind": "counter",
                "center": box["center"], "size": box["size"],
                "axes": box["axes"], "surface_area": box["surface_area"],
                "plane": {"normal": counter["normal"],
                          "offset": counter["offset"],
                          "height_above_floor": floor["gap"] - counter["gap"]},
                "inlier_count": counter["inlier_count"],
                "support_views": counter["support_views"],
            })

    present = {
        "floor": bool(floor is not None),
        "walls": int(sum(1 for e in entities if e["kind"] == "wall")),
        "counters": int(sum(1 for e in entities if e["kind"] == "counter")),
    }
    return {
        "scene_id": scene_id,
        "up": up.tolist(),
        "rig_centroid": rig_centroid.tolist(),
        "n_planes_fitted": int(len(fitted["planes"])),
        "present": present,
        "entities": entities,
        "structure_area": sum(float(e["surface_area"]) for e in entities),
        "structure_triangle_area": sum(float(e["surface_area"]) for e in entities),
        "method": "ransac_planes_extruded_box_prism",
        "observation_backdrop": False,
        "observation_textures": [],
    }


def _mat_to_quat(axes: np.ndarray) -> list[float]:
    """Rotation matrix (columns = body axes) to MuJoCo quat (w, x, y, z)."""
    from scipy.spatial.transform import Rotation

    # MuJoCo geom box axes: local (x,y,z) map to world axes columns.
    quat = Rotation.from_matrix(axes).as_quat()  # x y z w
    return [float(quat[3]), float(quat[0]), float(quat[1]), float(quat[2])]


def structure_mjcf(entities: Sequence[Mapping[str, Any]]) -> str:
    lines: list[str] = []
    for entity in entities:
        axes = np.asarray(entity["axes"], dtype=float)
        quat = _mat_to_quat(axes)
        size = np.asarray(entity["size"], dtype=float) / 2.0
        center = [float(v) for v in entity["center"]]
        rgba = STRUCTURE_COLORS.get(str(entity["kind"]), "0.7 0.7 0.7 1")
        name = str(entity["name"])
        lines.append(
            f'    <body name="{name}" pos="{" ".join(f"{v:.9g}" for v in center)}">'
            f'<geom name="{name}__vis" type="box" '
            f'size="{" ".join(f"{v:.9g}" for v in size)}" '
            f'quat="{" ".join(f"{v:.9g}" for v in quat)}" '
            f'group="2" contype="0" conaffinity="0" rgba="{rgba}" mass="0"/>'
            f'<geom name="{name}__col" type="box" '
            f'size="{" ".join(f"{v:.9g}" for v in size)}" '
            f'quat="{" ".join(f"{v:.9g}" for v in quat)}" '
            f'group="3" contype="{FLOOR_COLLISION_CONTYPE}" '
            f'conaffinity="{FLOOR_COLLISION_CONAFFINITY}" '
            f'friction="0.8 0.005 0.0001" margin="0"/>'
            f'</body>'
        )
    return "\n".join(lines)


def inject_structure(scene_xml: str | Path, entities: Sequence[Mapping[str, Any]],
                     *, out_path: str | Path | None = None
                     ) -> dict[str, Any]:
    """Insert parametric structure bodies into a scene.xml (clean)."""
    import xml.etree.ElementTree as ET

    scene_xml = Path(scene_xml)
    out_path = Path(out_path) if out_path else scene_xml
    tree = ET.parse(scene_xml)
    root = tree.getroot()
    worldbody = root.find("worldbody")
    if worldbody is None:
        raise ValueError(f"{scene_xml}: missing worldbody")
    # remove pre-existing room__ bodies (re-entrant)
    for body in list(worldbody.findall("body")):
        if str(body.get("name") or "").startswith("room__"):
            worldbody.remove(body)
    fragment = ET.fromstring(
        f"<worldbody>{structure_mjcf(entities)}</worldbody>")
    for child in list(fragment):
        worldbody.append(child)
    ET.indent(tree, space="  ")
    tree.write(out_path, encoding="utf-8", xml_declaration=False)
    return {"scene_xml": str(out_path), "n_entities": len(entities)}


def write_structure_manifest(path: str | Path, structure: Mapping[str, Any],
                             *, structure_area_ratio: float | None = None
                             ) -> None:
    payload = dict(structure)
    if structure_area_ratio is not None:
        payload["structure_area_ratio"] = float(structure_area_ratio)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                               default=float) + "\n", encoding="utf-8")
