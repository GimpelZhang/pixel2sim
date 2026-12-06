"""Blender-side implementation of the DSL primitives (T4).

Runs only inside Blender's Python: `import bpy` / `bmesh` are allowed here.
Each Link becomes one OBJ in link-local coordinates, +Z up.  Solids of a link
may overlap; they are joined (never boolean-merged), then triangulated with
outward normals and exported.

All primitives are built in their canonical orientation (+Z axis for
cylinder/revolve/tube) and placed with the solid's pose (extrinsic XYZ rpy,
matching Blender's XYZ Euler).
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Iterable, Sequence

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Vector

from p2s.dsl.spec import AssetSpec, Pose, Solid


# --------------------------------------------------------------------------
# scene helpers
# --------------------------------------------------------------------------

def reset_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _new_mesh_object(name: str, vertices: Sequence[Sequence[float]],
                     faces: Sequence[Sequence[int]]) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([tuple(v) for v in vertices], [], [tuple(f) for f in faces])
    mesh.validate(verbose=False)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    return obj


def _new_bmesh_object(name: str, bm: bmesh.types.BMesh) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.validate(verbose=False)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    return obj


def _select_only(obj: bpy.types.Object) -> None:
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def _apply_pose(obj: bpy.types.Object, pose: Pose) -> None:
    obj.location = Vector(pose.xyz)
    obj.rotation_mode = "XYZ"
    obj.rotation_euler = Euler(pose.rpy, "XYZ")
    _select_only(obj)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)


def _finalize_mesh(obj: bpy.types.Object) -> None:
    _select_only(obj)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.remove_doubles(threshold=1e-9)
    bpy.ops.mesh.quads_convert_to_tris(quad_method="BEAUTY", ngon_method="BEAUTY")
    bpy.ops.mesh.normals_make_consistent(inside=False)
    bpy.ops.object.mode_set(mode="OBJECT")


# --------------------------------------------------------------------------
# primitives
# --------------------------------------------------------------------------

def _primitive_box(params: dict[str, Any]) -> bpy.types.Object:
    sx, sy, sz = [float(v) / 2 for v in params["size"]]
    verts = [[-sx, -sy, -sz], [sx, -sy, -sz], [sx, sy, -sz], [-sx, sy, -sz],
             [-sx, -sy, sz], [sx, -sy, sz], [sx, sy, sz], [-sx, sy, sz]]
    faces = [[0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4],
             [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]]
    return _new_mesh_object("box", verts, faces)


def _primitive_rounded_box(params: dict[str, Any]) -> bpy.types.Object:
    radius = float(params["radius"])
    obj = _primitive_box(params)
    if radius <= 0:
        return obj
    _select_only(obj)
    mod = obj.modifiers.new("bevel", "BEVEL")
    mod.width = radius
    mod.segments = 6
    mod.limit_method = "ANGLE"
    bpy.ops.object.modifier_apply(modifier=mod.name)
    return obj


def _primitive_cylinder(params: dict[str, Any]) -> bpy.types.Object:
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=64, radius=float(params["radius"]),
        depth=float(params["height"]), end_fill_type="NGON")
    return bpy.context.object


def _primitive_sphere(params: dict[str, Any]) -> bpy.types.Object:
    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=48, ring_count=24, radius=float(params["radius"]))
    return bpy.context.object


def _cap_fill(bm: bmesh.types.BMesh, ring_verts: list[bmesh.types.BMVert]) -> None:
    edges = []
    for i in range(len(ring_verts)):
        a, b = ring_verts[i], ring_verts[(i + 1) % len(ring_verts)]
        edge = bm.edges.get((a, b)) or bm.edges.new((a, b))
        edges.append(edge)
    bmesh.ops.triangle_fill(bm, use_beauty=True, edges=edges)


def _primitive_extrude(params: dict[str, Any]) -> bpy.types.Object:
    height = float(params["height"])
    bm = bmesh.new()
    for ring in [params["profile"], *params.get("holes", [])]:
        verts = [bm.verts.new((float(x), float(y), 0.0)) for x, y in ring]
        for i in range(len(verts)):
            bm.edges.new((verts[i], verts[(i + 1) % len(verts)]))
    filled = bmesh.ops.triangle_fill(bm, use_beauty=True, edges=bm.edges[:])["geom"]
    bottom_faces = [f for f in filled if isinstance(f, bmesh.types.BMFace)]
    if not bottom_faces:
        raise ValueError("extrude: could not fill the profile (check winding/holes)")
    bottom_verts = list(bm.verts)
    # Boundary of the bottom cap BEFORE adding the top cap (otherwise the top
    # boundary edges would also be stitched, duplicating the side walls).
    boundary = [e for e in bm.edges if len(e.link_faces) == 1]
    # Snapshot the vertex list: creating verts while iterating bm.verts loops
    # forever because the new vertices join the iterator.
    top = {v: bm.verts.new((v.co.x, v.co.y, v.co.z + height))
           for v in bottom_verts}
    for face in bottom_faces:
        bm.faces.new([top[v] for v in reversed(face.verts)])
    for edge in boundary:
        a, b = edge.verts
        try:
            bm.faces.new((a, b, top[b], top[a]))
        except ValueError:
            pass
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return _new_bmesh_object("extrude", bm)


def _primitive_revolve(params: dict[str, Any]) -> bpy.types.Object:
    profile = [(float(r), float(z)) for r, z in params["profile"]]
    angle = math.radians(float(params.get("angle_deg", 360.0)))
    segments = 64
    closed = abs(angle - 2 * math.pi) < 1e-9
    count = segments if closed else segments + 1
    bm = bmesh.new()
    rings: list[list[bmesh.types.BMVert]] = []
    for r, z in profile:
        if abs(r) < 1e-9:
            rings.append([bm.verts.new((0.0, 0.0, z))])
        else:
            ring = []
            for k in range(count):
                theta = angle * k / segments
                ring.append(bm.verts.new((r * math.cos(theta), r * math.sin(theta), z)))
            rings.append(ring)
    n = len(profile)
    for i in range(n):
        j = (i + 1) % n
        a_ring, b_ring = rings[i], rings[j]
        for k in range(segments):
            k2 = (k + 1) % count
            a1, a2 = a_ring[0] if len(a_ring) == 1 else a_ring[k], \
                     a_ring[0] if len(a_ring) == 1 else a_ring[k2]
            b1, b2 = b_ring[0] if len(b_ring) == 1 else b_ring[k], \
                     b_ring[0] if len(b_ring) == 1 else b_ring[k2]
            verts = []
            for v in (a1, a2, b2, b1):
                if v not in verts:
                    verts.append(v)
            if len(verts) >= 3:
                try:
                    bm.faces.new(verts)
                except ValueError:
                    pass
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return _new_bmesh_object("revolve", bm)


def _primitive_loft(params: dict[str, Any]) -> bpy.types.Object:
    profiles = [[(float(x), float(y)) for x, y in sec] for sec in params["profiles"]]
    if len({len(sec) for sec in profiles}) != 1:
        raise ValueError("loft: all sections need the same vertex count")
    zs = params.get("z_positions")
    if zs is None:
        zs = np.linspace(0.0, 1.0, len(profiles))
    bm = bmesh.new()
    rings = [[bm.verts.new((x, y, float(z))) for x, y in sec]
             for sec, z in zip(profiles, zs)]
    for a_ring, b_ring in zip(rings, rings[1:]):
        for i in range(len(a_ring)):
            j = (i + 1) % len(a_ring)
            try:
                bm.faces.new((a_ring[i], a_ring[j], b_ring[j], b_ring[i]))
            except ValueError:
                pass
    _cap_fill(bm, rings[0])
    _cap_fill(bm, rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return _new_bmesh_object("loft", bm)


def _primitive_tube(params: dict[str, Any]) -> bpy.types.Object:
    path = [np.asarray(p, dtype=float) for p in params["path"]]
    radius = float(params["radius"])
    segments = int(params.get("segments", 24))
    closed = bool(params.get("closed", False))
    n = len(path)
    tangents = []
    for i in range(n):
        if closed:
            prev, nxt = path[(i - 1) % n], path[(i + 1) % n]
        else:
            prev, nxt = path[max(i - 1, 0)], path[min(i + 1, n - 1)]
        tangent = nxt - prev
        norm = np.linalg.norm(tangent)
        tangents.append(tangent / norm if norm > 0 else np.array([0.0, 0.0, 1.0]))
    bm = bmesh.new()
    rings = []
    for center, tangent in zip(path, tangents):
        ref = np.array([0.0, 0.0, 1.0])
        if abs(float(np.dot(tangent, ref))) > 0.9:
            ref = np.array([1.0, 0.0, 0.0])
        normal = np.cross(tangent, ref)
        normal /= np.linalg.norm(normal)
        binormal = np.cross(tangent, normal)
        ring = []
        for k in range(segments):
            theta = 2 * math.pi * k / segments
            point = center + radius * (math.cos(theta) * normal + math.sin(theta) * binormal)
            ring.append(bm.verts.new(tuple(point)))
        rings.append(ring)
    pairs = list(zip(rings, rings[1:]))
    if closed:
        pairs.append((rings[-1], rings[0]))
    for a_ring, b_ring in pairs:
        for i in range(segments):
            j = (i + 1) % segments
            try:
                bm.faces.new((a_ring[i], a_ring[j], b_ring[j], b_ring[i]))
            except ValueError:
                pass
    if not closed:
        _cap_fill(bm, rings[0])
        _cap_fill(bm, rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return _new_bmesh_object("tube", bm)


def _import_mesh_file(path: Path, name: str) -> bpy.types.Object:
    suffix = path.suffix.lower()
    if suffix == ".glb" or suffix == ".gltf":
        bpy.ops.import_scene.gltf(filepath=str(path))
    else:
        try:
            bpy.ops.wm.obj_import(filepath=str(path), forward_axis="Y", up_axis="Z")
        except AttributeError:  # older Blender
            bpy.ops.import_scene.obj(filepath=str(path), axis_forward="Y", axis_up="Z")
    imported = [o for o in bpy.context.selected_objects if o.type == "MESH"]
    if not imported:
        raise ValueError(f"mesh_file {path}: no mesh imported")
    _select_only(imported[0])
    for obj in imported[1:]:
        obj.select_set(True)
    if len(imported) > 1:
        bpy.ops.object.join()
    obj = bpy.context.object
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    obj.name = name
    return obj


PRIMITIVE_BUILDERS = {
    "box": _primitive_box,
    "rounded_box": _primitive_rounded_box,
    "cylinder": _primitive_cylinder,
    "sphere": _primitive_sphere,
    "extrude": _primitive_extrude,
    "revolve": _primitive_revolve,
    "loft": _primitive_loft,
    "tube": _primitive_tube,
}


def build_solid(solid: Solid, base_dir: Path) -> bpy.types.Object:
    if solid.primitive == "mesh_file":
        path = Path(solid.params["path"])
        if not path.is_absolute():
            path = base_dir / path
        if not path.exists():
            raise FileNotFoundError(f"mesh_file not found: {path}")
        return _import_mesh_file(path, "mesh_file")
    builder = PRIMITIVE_BUILDERS.get(solid.primitive)
    if builder is None:
        raise ValueError(f"unknown primitive {solid.primitive!r}")
    return builder(solid.params)


# --------------------------------------------------------------------------
# link assembly + export
# --------------------------------------------------------------------------

def build_link(link, base_dir: Path) -> bpy.types.Object:
    parts = []
    for solid in link.solids:
        print(f"[blender]   solid {solid.primitive}", flush=True)
        obj = build_solid(solid, base_dir)
        _apply_pose(obj, solid.pose)
        parts.append(obj)
    if not parts:
        raise ValueError(f"link {link.name!r} has no solids")
    _select_only(parts[0])
    for obj in parts[1:]:
        obj.select_set(True)
    if len(parts) > 1:
        bpy.ops.object.join()
    obj = bpy.context.object
    obj.name = link.name
    _finalize_mesh(obj)
    return obj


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
    kwargs = dict(
        filepath=str(out_path),
        export_selected_objects=True,
        apply_modifiers=True,
        export_materials=False,
        forward_axis="Y",
        up_axis="Z",
    )
    try:
        bpy.ops.wm.obj_export(export_triangulated_mesh=True, **kwargs)
    except TypeError:  # parameter name differs across Blender versions
        bpy.ops.wm.obj_export(**kwargs)
    return _obj_stats(obj)


def build_asset(spec: AssetSpec, out_dir: str | Path, base_dir: str | Path,
                render_views: bool = False) -> dict[str, Any]:
    out_dir = Path(out_dir)
    base_dir = Path(base_dir)
    reset_scene()
    results: dict[str, Any] = {}
    for link in spec.links:
        print(f"[blender] building link {link.name}", flush=True)
        obj = build_link(link, base_dir)
        print(f"[blender] exporting link {link.name}", flush=True)
        results[link.name] = export_link(obj, out_dir / "meshes" / "visual" /
                                         f"{link.name}.obj")
    if render_views:
        results["_render_views"] = render_views_fn(spec, out_dir)
    return results


def render_views_fn(spec: AssetSpec, out_dir: Path) -> list[str]:
    """Optional Cycles CPU preview (4 standard views)."""
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.render.resolution_x = 512
    scene.render.resolution_y = 512
    views = {"front": (0, -1, 0.0), "back": (0, 1, 0.0),
             "left": (-1, 0, 0.0), "right": (1, 0, 0.0)}
    out_paths = []
    center = Vector((0, 0, 0))
    for name, direction in views.items():
        camera = bpy.data.cameras.new(f"cam_{name}")
        obj = bpy.data.objects.new(f"cam_{name}", camera)
        bpy.context.collection.objects.link(obj)
        obj.location = Vector(direction) * 3.0 + Vector((0, 0, 0.5))
        obj.rotation_mode = "QUATERNION"
        obj.rotation_quaternion = (Vector((0, 0, 0.5)) - obj.location).to_track_quat(
            "-Z", "Y")
        scene.camera = obj
        path = out_dir / "renders" / f"{name}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        out_paths.append(str(path))
    return out_paths
