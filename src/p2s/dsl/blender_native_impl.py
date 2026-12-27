"""Phase 17 P3b: Blender-native geometry materialization (runs inside Blender).

Unlike the Phase 2 path (``_write_twin_meshes`` host tensor evaluation ->
npz transfer -> Blender export), this module interprets the DSL ``AssetSpec``
solid primitives natively inside Blender: primitives are constructed with
Blender's own bmesh operators (cube/cone/uvsphere/bevel) and Blender Python
mesh assembly, then exported per link.  No host-computed mesh arrays are
consumed.  Only ``bpy``, ``bmesh`` and numpy (bundled with Blender) are used.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import bpy
import bmesh
import numpy as np

from p2s.dsl.spec import AssetSpec

CYLINDER_SEGMENTS = 64
SPHERE_U = 48
SPHERE_V = 24
ROUNDED_BOX_SEGMENTS = 8
TUBE_DEFAULT_SEGMENTS = 24


def reset_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _rot_matrix(rpy: Any) -> np.ndarray:
    r, p, y = (float(v) for v in rpy)
    cr, sr = math.cos(r), math.sin(r)
    cp, sp = math.cos(p), math.sin(p)
    cy, sy = math.cos(y), math.sin(y)
    rx = np.array([[1, 0, 0], [0, cr, -sr], [0, sr, cr]], dtype=float)
    ry = np.array([[cp, 0, sp], [0, 1, 0], [-sp, 0, cp]], dtype=float)
    rz = np.array([[cy, -sy, 0], [sy, cy, 0], [0, 0, 1]], dtype=float)
    # frame convention: extrinsic XYZ = Rz(yaw) @ Ry(pitch) @ Rx(roll)
    return rz @ ry @ rx


def _pose_arrays(verts: np.ndarray, faces: list[tuple[int, ...]],
                 center: Any, rpy: Any) -> tuple[np.ndarray, list[tuple[int, ...]]]:
    rot = _rot_matrix(rpy)
    out = verts @ rot.T + np.asarray(center, dtype=float)[None, :]
    return out, faces


def _bm_arrays(bm: bmesh.types.BMesh) -> tuple[np.ndarray, list[tuple[int, ...]]]:
    bm.verts.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    index = {v: i for i, v in enumerate(bm.verts)}
    verts = np.array([tuple(v.co) for v in bm.verts], dtype=float)
    faces = [tuple(index[v] for v in f.verts) for f in bm.faces]
    return verts, faces


def _prim_box(p: dict[str, Any]) -> tuple[np.ndarray, list[tuple[int, ...]]]:
    sx, sy, sz = (float(v) for v in p["size"])
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= sx
        v.co.y *= sy
        v.co.z *= sz
    out = _bm_arrays(bm)
    bm.free()
    return out


def _prim_rounded_box(p: dict[str, Any]
                      ) -> tuple[np.ndarray, list[tuple[int, ...]]]:
    sx, sy, sz = (float(v) for v in p["size"])
    radius = float(p["radius"])
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= sx
        v.co.y *= sy
        v.co.z *= sz
    if radius > 1e-9:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=radius,
                        segments=ROUNDED_BOX_SEGMENTS, profile=0.5,
                        affect="EDGES", clamp_overlap=True)
    out = _bm_arrays(bm)
    bm.free()
    return out


def _prim_cylinder(p: dict[str, Any]) -> tuple[np.ndarray, list[tuple[int, ...]]]:
    radius = float(p["radius"])
    height = float(p["height"])
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False,
                          segments=CYLINDER_SEGMENTS, radius1=radius,
                          radius2=radius, depth=height)
    out = _bm_arrays(bm)
    bm.free()
    return out


def _prim_sphere(p: dict[str, Any]) -> tuple[np.ndarray, list[tuple[int, ...]]]:
    radius = float(p["radius"])
    bm = bmesh.new()
    try:
        bmesh.ops.create_uvsphere(bm, u_segments=SPHERE_U,
                                  v_segments=SPHERE_V, radius=radius)
    except TypeError:
        bmesh.ops.create_uvsphere(bm, u_segments=SPHERE_U,
                                  v_segments=SPHERE_V, diameter=2.0 * radius)
    out = _bm_arrays(bm)
    bm.free()
    return out


def _normalize(v: np.ndarray, eps: float = 1e-12) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return v / max(n, eps)


def _prim_tube(p: dict[str, Any]) -> tuple[np.ndarray, list[tuple[int, ...]]]:
    """Sweep a circular cross-section along a polyline in Blender Python."""
    pts = np.asarray(p["path"], dtype=float)
    radius = float(p["radius"])
    segments = int(p.get("segments", TUBE_DEFAULT_SEGMENTS))
    closed = bool(p.get("closed", False))
    n = len(pts)
    if n < 2:
        raise ValueError("tube.path needs at least 2 points")
    if closed:
        prev = np.roll(pts, 1, axis=0)
        nxt = np.roll(pts, -1, axis=0)
    else:
        prev = pts[np.clip(np.arange(n) - 1, 0, n - 1)]
        nxt = pts[np.clip(np.arange(n) + 1, 0, n - 1)]
    tangents = np.asarray([_normalize(v) for v in (nxt - prev)])
    t0 = _normalize(pts[1] - pts[0])
    ref = np.array([0.0, 0.0, 1.0])
    if abs(float(np.dot(t0, ref))) > 0.9:
        ref = np.array([1.0, 0.0, 0.0])
    normals = [_normalize(np.cross(tangents[0], ref))]
    for i in range(1, n):
        t_prev, t_cur = tangents[i - 1], tangents[i]
        axis = np.cross(t_prev, t_cur)
        sin = float(np.linalg.norm(axis))
        cos = float(np.clip(np.dot(t_prev, t_cur), -1.0, 1.0))
        axis_hat = axis / max(sin, 1e-12)
        n_prev = normals[-1]
        rotated = (n_prev * cos + np.cross(axis_hat, n_prev) * sin
                   + axis_hat * np.dot(axis_hat, n_prev) * (1.0 - cos))
        normals.append(_normalize(n_prev if sin < 1e-9 else rotated))
    normals = np.stack(normals)
    binormals = np.asarray([_normalize(np.cross(tangents[i], normals[i]))
                            for i in range(n)])
    thetas = np.arange(segments) * (2.0 * math.pi / segments)
    ring = np.zeros((n, segments, 3))
    for i in range(n):
        for k, theta in enumerate(thetas):
            ring[i, k] = (pts[i]
                          + radius * (math.cos(theta) * normals[i]
                                      + math.sin(theta) * binormals[i]))
    verts = [ring.reshape(-1, 3)]
    faces: list[tuple[int, ...]] = []
    pairs = [(i, i + 1) for i in range(n - 1)]
    if closed:
        pairs.append((n - 1, 0))
    for a, b in pairs:
        a0, b0 = a * segments, b * segments
        for k in range(segments):
            k2 = (k + 1) % segments
            faces.append((a0 + k, a0 + k2, b0 + k2, b0 + k))
    if not closed:
        start_id, end_id = n * segments, n * segments + 1
        verts.append(np.stack([pts[0], pts[-1]]))
        end_base = (n - 1) * segments
        for k in range(segments):
            k2 = (k + 1) % segments
            faces.append((start_id, k2, k))
            faces.append((end_id, end_base + k, end_base + k2))
    return np.concatenate(verts, axis=0), faces


def _prim_extrude(p: dict[str, Any]) -> tuple[np.ndarray, list[tuple[int, ...]]]:
    holes = list(p.get("holes") or [])
    if holes:
        raise ValueError("native extrude with holes unsupported")
    height = float(p["height"])
    profile = [(float(x), float(y)) for x, y in p["profile"]]
    area = 0.0
    for i, (x0, y0) in enumerate(profile):
        x1, y1 = profile[(i + 1) % len(profile)]
        area += x0 * y1 - x1 * y0
    if area < 0:
        profile = list(reversed(profile))
    n = len(profile)
    bottom = [[x, y, 0.0] for x, y in profile]
    top = [[x, y, height] for x, y in profile]
    verts = np.asarray(bottom + top, dtype=float)
    faces: list[tuple[int, ...]] = []
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, j, n + j, n + i))
    if bool(p.get("cap", True)):
        faces.append(tuple(reversed(range(n))))
        faces.append(tuple(range(n, 2 * n)))
    return verts, faces


def _solid_arrays(solid: Any) -> tuple[np.ndarray, list[tuple[int, ...]]]:
    prim = solid.primitive
    params = dict(solid.params or {})
    if prim == "box":
        verts, faces = _prim_box(params)
    elif prim == "rounded_box":
        verts, faces = _prim_rounded_box(params)
    elif prim == "cylinder":
        verts, faces = _prim_cylinder(params)
    elif prim == "sphere":
        verts, faces = _prim_sphere(params)
    elif prim == "tube":
        verts, faces = _prim_tube(params)
    elif prim == "extrude":
        verts, faces = _prim_extrude(params)
    else:
        raise ValueError(f"native materialization unsupported primitive {prim!r}")
    return _pose_arrays(verts, faces,
                        getattr(solid.pose, "xyz", (0, 0, 0)),
                        getattr(solid.pose, "rpy", (0, 0, 0)))


def _material_for(spec: AssetSpec, name: str | None) -> bpy.types.Material:
    key = name or "default"
    existing = bpy.data.materials.get(key)
    if existing is not None:
        return existing
    props = dict((spec.materials or {}).get(key, {}))
    mat = bpy.data.materials.new(key)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf is not None:
        color = props.get("color", (0.62, 0.62, 0.62, 1.0))
        if len(color) == 3:
            color = (*color, 1.0)
        bsdf.inputs["Base Color"].default_value = tuple(float(c) for c in color)
        if "roughness" in props:
            bsdf.inputs["Roughness"].default_value = float(props["roughness"])
        if "metallic" in props:
            bsdf.inputs["Metallic"].default_value = float(props["metallic"])
    return mat


def _new_mesh_object(name: str, vertices: np.ndarray,
                     faces: list[tuple[int, ...]]) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([tuple(map(float, v)) for v in vertices], [],
                     [tuple(map(int, f)) for f in faces])
    if len(mesh.polygons) != len(faces):
        raise RuntimeError(
            f"native materialization lost faces for {name!r}: "
            f"{len(mesh.polygons)} of {len(faces)} polygons created")
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    return obj


def _select_only(obj: bpy.types.Object) -> None:
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def _obj_stats(obj: bpy.types.Object) -> dict[str, Any]:
    mesh = obj.data
    verts = np.array([obj.matrix_world @ v.co for v in mesh.vertices])
    bbox_min = verts.min(axis=0).tolist() if len(verts) else [0, 0, 0]
    bbox_max = verts.max(axis=0).tolist() if len(verts) else [0, 0, 0]
    return {"triangles": len(mesh.polygons),
            "bbox_min": [round(float(v), 6) for v in bbox_min],
            "bbox_max": [round(float(v), 6) for v in bbox_max]}


def export_link(obj: bpy.types.Object, out_path: Path) -> dict[str, Any]:
    _select_only(obj)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    kwargs = dict(filepath=str(out_path), export_selected_objects=True,
                  apply_modifiers=True, export_materials=False,
                  export_normals=False, export_uv=False,
                  forward_axis="Y", up_axis="Z")
    try:
        bpy.ops.wm.obj_export(export_triangulated_mesh=True, **kwargs)
    except TypeError:
        bpy.ops.wm.obj_export(**kwargs)
    return _obj_stats(obj)


def materialize_asset_native(spec: AssetSpec, out_dir: str | Path
                             ) -> dict[str, Any]:
    out_dir = Path(out_dir)
    reset_scene()
    results: dict[str, Any] = {}
    for link in spec.links:
        link_verts: list[np.ndarray] = []
        link_faces: list[tuple[int, ...]] = []
        offset = 0
        for solid in link.solids:
            verts, faces = _solid_arrays(solid)
            link_verts.append(verts)
            link_faces.extend(tuple(i + offset for i in face) for face in faces)
            offset += len(verts)
        if not link_verts:
            raise ValueError(f"link {link.name!r} has no solids")
        all_verts = np.concatenate(link_verts, axis=0)
        obj = _new_mesh_object(link.name, all_verts, link_faces)
        obj.data.materials.append(_material_for(spec, link.material))
        results[link.name] = export_link(
            obj, out_dir / "meshes" / "visual" / f"{link.name}.obj")
    return results
