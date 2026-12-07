"""Blender-side multi-view renderer (P3).

Runs only inside Blender:

    blender --background --python render_entry.py -- --request request.json

Request::

    {"mode": "render",
     "out": "/job_out",
     "cameras": "/job_out/cameras.json",
     "links": [{"name": "body",
                "meshes": ["/data/.../parts/body.glb"],   # benchmark
                "obj": "/job_out/meshes/visual/body.obj", # dev
                "matrix": [[...4x4...]]}],
     "render_rgb": true,
     "samples": 32}

Outputs, per camera view:

    rgb/<view>.png
    gt/mask/<view>.png
    gt/mask_parts/<link>/<view>.png
    gt/depth/<view>.npy          (metres, float32, row 0 = top)

One Cycles render produces the beauty image plus the Object Index and Depth
passes; masks are derived from the index pass, so they align pixel-for-pixel
with the beauty image.
"""

from __future__ import annotations

import glob
import json
import math
import sys
import traceback
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix


def _reset() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _join(objects, name: str):
    meshes = [o for o in objects if o.type == "MESH"]
    if not meshes:
        raise ValueError(f"no mesh objects imported for {name}")
    bpy.ops.object.select_all(action="DESELECT")
    for obj in meshes:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    # Keep the glTF importer's Y-up -> Z-up conversion and any node transform,
    # then bake them into the vertices so the link matrix is the only transform.
    if any(o.parent is not None for o in meshes):
        bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
    if len(meshes) > 1:
        bpy.ops.object.join()
    obj = bpy.context.object
    obj.name = name
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    return obj


def _import_glb(path: Path, name: str):
    bpy.ops.import_scene.gltf(filepath=str(path))
    return _join(list(bpy.context.selected_objects), name)


def _import_obj(path: Path, name: str):
    bpy.ops.wm.obj_import(filepath=str(path), forward_axis="Y", up_axis="Z")
    return _join(list(bpy.context.selected_objects), name)


def _arrays_object(name: str, verts, faces):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([tuple(map(float, v)) for v in verts], [],
                     [tuple(map(int, f)) for f in faces])
    mesh.validate(verbose=False)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    return obj


def _apply_matrix(obj, matrix) -> None:
    m = Matrix([[float(v) for v in row] for row in matrix])
    obj.matrix_world = m


def _camera_for_view(view: dict, width: int, height: int):
    k = np.asarray(view["K"], dtype=float)
    t = np.asarray(view["T_world_to_cam"], dtype=float)
    rot = t[:3, :3]
    trans = t[:3, 3]
    position = -rot.T @ trans
    right, down, forward = rot[0], rot[1], rot[2]
    columns = np.stack([right, -down, -forward], axis=1)
    rows = [[columns[0, 0], columns[0, 1], columns[0, 2], position[0]],
            [columns[1, 0], columns[1, 1], columns[1, 2], position[1]],
            [columns[2, 0], columns[2, 1], columns[2, 2], position[2]],
            [0.0, 0.0, 0.0, 1.0]]
    data = bpy.data.cameras.new(str(view.get("name", "cam")))
    data.type = "PERSP"
    data.sensor_fit = "HORIZONTAL"
    data.sensor_width = 36.0
    data.lens = float(k[0, 0]) * 36.0 / float(width)
    data.clip_start = 0.001
    data.clip_end = 1000.0
    obj = bpy.data.objects.new(str(view.get("name", "cam")), data)
    bpy.context.collection.objects.link(obj)
    obj.matrix_world = Matrix(rows)
    return obj


def _load_exr(path: Path, width: int, height: int) -> np.ndarray:
    image = bpy.data.images.load(str(path), check_existing=False)
    image.colorspace_settings.name = "Non-Color"
    pixels = np.array(image.pixels[:], dtype=np.float32).reshape(height, width, 4)
    bpy.data.images.remove(image)
    return pixels


def _save_mask(mask: np.ndarray, path: Path) -> None:
    h, w = mask.shape
    rgba = np.zeros((h, w, 4), dtype=np.float32)
    # Blender image pixels are bottom-up; the EXR-loaded masks are bottom-up
    # too, but the saved PNG must be top-down like the RGB render.
    rgba[..., 0:3] = mask[::-1, :, None].astype(np.float32)
    rgba[..., 3] = 1.0
    image = bpy.data.images.new(path.stem, width=w, height=h, alpha=False)
    image.pixels = rgba.ravel().tolist()
    image.file_format = "PNG"
    path.parent.mkdir(parents=True, exist_ok=True)
    image.filepath_raw = str(path)
    image.save()
    bpy.data.images.remove(image)


def _setup_compositor(scene, index_dir: Path, depth_dir: Path) -> None:
    scene.use_nodes = True
    tree = scene.node_tree
    tree.nodes.clear()
    layers = tree.nodes.new("CompositorNodeRLayers")
    composite = tree.nodes.new("CompositorNodeComposite")
    tree.links.new(layers.outputs["Image"], composite.inputs["Image"])
    for socket, base in (("IndexOB", index_dir), ("Depth", depth_dir)):
        node = tree.nodes.new("CompositorNodeOutputFile")
        node.base_path = str(base) + "/"
        node.format.file_format = "OPEN_EXR"
        node.format.color_depth = "32"
        node.file_slots[0].path = "pass"
        tree.links.new(layers.outputs[socket], node.inputs[0])


def _single_exr(directory: Path) -> Path:
    matches = sorted(glob.glob(str(directory / "*.exr")))
    if not matches:
        raise FileNotFoundError(f"no EXR written in {directory}")
    return Path(matches[-1])


def render(request: dict) -> dict:
    out = Path(request["out"])
    cameras = json.loads(Path(request["cameras"]).read_text(encoding="utf-8"))
    width, height = int(cameras["resolution"][0]), int(cameras["resolution"][1])
    render_rgb = bool(request.get("render_rgb", True))
    samples = int(request.get("samples", 32))

    _reset()
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = samples > 1
    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.view_settings.view_transform = "Standard"
    scene.render.film_transparent = False
    scene.view_layers[0].use_pass_object_index = True
    scene.view_layers[0].use_pass_z = True

    world = bpy.data.worlds.new("world")
    world.use_nodes = True
    background = world.node_tree.nodes.get("Background")
    if background is not None:
        background.inputs[0].default_value = (0.5, 0.5, 0.5, 1.0)
        background.inputs[1].default_value = 0.6
    scene.world = world

    key = bpy.data.lights.new("key", "SUN")
    key.energy = 3.0
    key_obj = bpy.data.objects.new("key", key)
    key_obj.rotation_euler = (math.radians(50), 0.0, math.radians(30))
    bpy.context.collection.objects.link(key_obj)
    fill = bpy.data.lights.new("fill", "SUN")
    fill.energy = 1.2
    fill_obj = bpy.data.objects.new("fill", fill)
    fill_obj.rotation_euler = (math.radians(60), 0.0, math.radians(-120))
    bpy.context.collection.objects.link(fill_obj)

    links = []
    for index, link in enumerate(request["links"]):
        if link.get("npz"):
            data = np.load(link["npz"])
            objects = [_arrays_object(link["name"], data["verts"], data["faces"])]
        elif link.get("obj"):
            objects = [_import_obj(Path(link["obj"]), link["name"])]
        else:
            objects = [_import_glb(Path(path), link["name"])
                       for path in link.get("meshes", [])]
        obj = objects[0] if len(objects) == 1 else _join(objects, link["name"])
        if link.get("matrix") is not None:
            _apply_matrix(obj, link["matrix"])
        obj.pass_index = index + 1
        links.append((link["name"], obj))

    stats = {"links": {name: len(obj.data.polygons) for name, obj in links},
             "views": {}}

    tmp = out / ".render_tmp"
    for view in cameras["views"]:
        name = str(view.get("name", "view"))
        index_dir = tmp / f"{name}_index"
        depth_dir = tmp / f"{name}_depth"
        index_dir.mkdir(parents=True, exist_ok=True)
        depth_dir.mkdir(parents=True, exist_ok=True)
        _setup_compositor(scene, index_dir, depth_dir)
        cam = _camera_for_view(view, width, height)
        scene.camera = cam
        if render_rgb:
            rgb_path = out / "rgb" / f"{name}.png"
            rgb_path.parent.mkdir(parents=True, exist_ok=True)
        else:
            rgb_path = tmp / f"{name}_beauty.png"
        scene.render.filepath = str(rgb_path)
        bpy.ops.render.render(write_still=True)

        index_pixels = _load_exr(_single_exr(index_dir), width, height)
        depth_pixels = _load_exr(_single_exr(depth_dir), width, height)
        index = np.rint(index_pixels[..., 0]).astype(np.int32)
        depth = depth_pixels[..., 0].astype(np.float32)
        depth = np.where(index > 0, depth, np.inf).astype(np.float32)

        _save_mask(index > 0, out / "gt" / "mask" / f"{name}.png")
        for link_index, (link_name, _obj) in enumerate(links):
            _save_mask(index == link_index + 1,
                       out / "gt" / "mask_parts" / link_name / f"{name}.png")
        depth_path = out / "gt" / "depth" / f"{name}.npy"
        depth_path.parent.mkdir(parents=True, exist_ok=True)
        np.save(depth_path, depth[::-1])
        stats["views"][name] = {"depth_path": str(depth_path),
                                "background_pixels": int((index == 0).sum())}
        bpy.data.objects.remove(cam, do_unlink=True)
    return stats


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    if "--" in argv:
        argv = argv[argv.index("--") + 1:]
    request_path = None
    for i, arg in enumerate(argv):
        if arg == "--request" and i + 1 < len(argv):
            request_path = Path(argv[i + 1])
    if request_path is None:
        print("render_entry.py: missing --request PATH", file=sys.stderr)
        return 2
    request = json.loads(request_path.read_text(encoding="utf-8"))
    out = Path(request["out"])
    out.mkdir(parents=True, exist_ok=True)
    try:
        stats = render(request)
        (out / "result.json").write_text(
            json.dumps({"ok": True, "render": stats}, indent=2) + "\n",
            encoding="utf-8")
        return 0
    except Exception as exc:  # noqa: BLE001
        tb = traceback.format_exc()
        (out / "result.json").write_text(
            json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}",
                        "traceback": tb}, indent=2) + "\n", encoding="utf-8")
        print(tb, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
