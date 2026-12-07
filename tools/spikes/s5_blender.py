"""S5: Blender imports an object.glb, renders 768x768 with Cycles CPU.

Run inside Blender:

    blender --background --python tools/spikes/s5_blender.py -- \
        --glb /mnt/E/.../object.glb --bbox MINX MINY MINZ MAXX MAXY MAXZ \
        --out /tmp/s5
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

_HERE = Path(__file__).resolve()
_SRC = _HERE.parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

import bpy  # noqa: E402
import numpy as np  # noqa: E402


def main() -> int:
    argv = list(sys.argv)
    if "--" in argv:
        argv = argv[argv.index("--") + 1:]
    parser = argparse.ArgumentParser()
    parser.add_argument("--glb", required=True)
    parser.add_argument("--bbox", nargs=6, type=float, required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--resolution", type=int, default=768)
    args = parser.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    from p2s.eval_benchmark.p2.cameras import cameras_for_bbox, save_cameras
    from p2s.blender_worker import render_entry

    bpy.ops.wm.read_factory_settings(use_empty=True)
    start = time.monotonic()
    bpy.ops.import_scene.gltf(filepath=args.glb)
    imported = [o for o in bpy.context.selected_objects if o.type == "MESH"]
    if not imported:
        raise RuntimeError("no meshes imported")
    bpy.ops.object.select_all(action="DESELECT")
    for obj in imported:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = imported[0]
    if len(imported) > 1:
        bpy.ops.object.join()
    obj = bpy.context.object
    obj.name = "object"
    import_s = time.monotonic() - start

    bbox = args.bbox
    cameras = cameras_for_bbox(bbox[:3], bbox[3:], resolution=args.resolution)
    save_cameras(cameras, out / "cameras.json")
    request = {"mode": "render", "out": str(out.resolve()),
               "cameras": str((out / "cameras.json").resolve()),
               "links": [{"name": "object", "obj": None,
                          "matrix": [[1, 0, 0, 0], [0, 1, 0, 0],
                                     [0, 0, 1, 0], [0, 0, 0, 1]]}],
               "render_rgb": True, "samples": 16}
    # render_entry imports from an OBJ per link; export the joined object first.
    obj_path = out / "object.obj"
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.wm.obj_export(filepath=str(obj_path), export_selected_objects=True,
                          forward_axis="Y", up_axis="Z")
    request["links"][0]["obj"] = str(obj_path.resolve())
    triangles = len(obj.data.polygons)
    start = time.monotonic()
    stats = render_entry.render(request)
    render_s = time.monotonic() - start
    report = {"ok": True, "import_seconds": round(import_s, 3),
              "render_seconds": round(render_s, 3), "triangles": triangles,
              "views": len(cameras["views"]), "stats": stats}
    (out / "s5_result.json").write_text(json.dumps(report, indent=2) + "\n",
                                       encoding="utf-8")
    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
