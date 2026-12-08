"""Blender materialization endpoint (Phase 2, P2).

Blender no longer computes geometry.  The host executes the program on the
tensor side (`p2s.dsl.twin`) and writes one ``meshes/twin/<link>.npz`` per
Link; Blender loads those arrays, assigns materials, and exports the OBJ files
the rest of the pipeline reads.

Only ``bpy`` (and numpy, bundled with Blender) is imported here, so this module
is safe to load inside Blender's Python.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import bpy
import numpy as np

from p2s.dsl.spec import AssetSpec


# --------------------------------------------------------------------------
# scene helpers
# --------------------------------------------------------------------------

def reset_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _new_mesh_object(name: str, vertices, faces) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([tuple(map(float, v)) for v in vertices], [],
                     [tuple(map(int, f)) for f in faces])
    # Blender's validate silently drops faces it considers invalid (e.g. at
    # coincident surfaces of overlapping solids), which made the exported
    # visual mesh non-closed and the physics export replace it with a convex
    # hull.  Keep the geometry as-is and surface any mismatch instead.
    if len(mesh.polygons) != len(faces):
        raise RuntimeError(
            f"materialization lost faces for {name!r}: "
            f"{len(mesh.polygons)} of {len(faces)} polygons created")
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    return obj


def _select_only(obj: bpy.types.Object) -> None:
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


# --------------------------------------------------------------------------
# materials
# --------------------------------------------------------------------------

def _material_for(spec: AssetSpec, name: str | None) -> bpy.types.Material:
    key = name or "default"
    existing = bpy.data.materials.get(key)
    if existing is not None:
        return existing
    props: dict[str, Any] = dict((spec.materials or {}).get(key, {}))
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


# --------------------------------------------------------------------------
# export
# --------------------------------------------------------------------------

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
        # Normals split shared vertices in the OBJ, which fractures the
        # topology (the parity then sees an open mesh and the physics export
        # replaces it with a convex hull).  Geometry only: no normals/UVs.
        export_normals=False,
        export_uv=False,
        forward_axis="Y",
        up_axis="Z",
    )
    try:
        bpy.ops.wm.obj_export(export_triangulated_mesh=True, **kwargs)
    except TypeError:  # parameter name differs across Blender versions
        bpy.ops.wm.obj_export(**kwargs)
    return _obj_stats(obj)


# --------------------------------------------------------------------------
# materialization
# --------------------------------------------------------------------------

def materialize_asset(spec: AssetSpec, twin_dir: str | Path,
                      out_dir: str | Path, render_views: bool = False) -> dict[str, Any]:
    twin_dir = Path(twin_dir)
    out_dir = Path(out_dir)
    reset_scene()
    results: dict[str, Any] = {}
    for link in spec.links:
        path = twin_dir / f"{link.name}.npz"
        if not path.exists():
            raise FileNotFoundError(f"tensor-side mesh missing: {path}")
        data = np.load(path)
        obj = _new_mesh_object(link.name, data["verts"], data["faces"])
        obj.data.materials.append(_material_for(spec, link.material))
        results[link.name] = export_link(
            obj, out_dir / "meshes" / "visual" / f"{link.name}.obj")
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
    center = (0.0, 0.0, 0.5)
    for name, direction in views.items():
        camera = bpy.data.cameras.new(f"cam_{name}")
        obj = bpy.data.objects.new(f"cam_{name}", camera)
        bpy.context.collection.objects.link(obj)
        obj.location = (direction[0] * 3.0, direction[1] * 3.0,
                        direction[2] * 3.0 + center[2])
        obj.rotation_mode = "QUATERNION"
        from mathutils import Vector
        obj.rotation_quaternion = (Vector(center) - obj.location).to_track_quat(
            "-Z", "Y")
        scene.camera = obj
        path = out_dir / "renders" / f"{name}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        out_paths.append(str(path))
    return out_paths
