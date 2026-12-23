#!/usr/bin/env python3
"""Phase 8 P6: deterministic visual backdrop from predicted depth + RGB.

Program-structure upgrade option (i) — deterministic post-processing on top of
the Agent artifacts (zero model calls; F4 "model spent once" preserved).  No
ground truth is read: the backdrop is built only from the run's **estimated**
cameras and the **predicted** MoGe depth of the RGB-only package plus the
observed RGB images.

For every fixed view a regular image-grid mesh is back-projected from the
predicted depth (depth-discontinuity quads are dropped), textured with the
observed RGB (brightness-gained to match the MuJoCo lighting), and attached
to ``scene.xml`` as a visual-only body ``p8_backdrop__body`` with
``contype=0/conaffinity=0`` (no collision, no articulation).  The backdrop is
excluded from the paper penetration / object metrics (it is not a reconstructed
link solid); the F6 guard re-runs the manifold3d scan and records equality.

    tools/run.sh python tools/phase8/add_visual_backdrop.py \
        --run-dir <P5/full run> --out-dir <P6 run> --scene-id <scene> \
        --cameras <runtime_input/cameras.json> --depth-dir <runtime_input/depth> \
        --rgb-dir <scenes_p8/<scene>/rgb>
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import numpy as np

os.environ.setdefault("MUJOCO_GL", "egl")

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

STRIDE = 6
BRIGHTNESS_GAIN = 1.0
BACKDROP_DEPTH_SCALE = 0.05
DEPTH_JUMP_ABS = 0.12
DEPTH_JUMP_REL = 0.08


def _view_intrinsics(view: dict[str, Any]) -> tuple[np.ndarray, np.ndarray, int, int]:
    K = np.asarray(view["K"], dtype=float)
    T = np.asarray(view["T_world_to_cam"], dtype=float)
    image_size = view.get("image_size") or [int(K[0, 2] * 2), int(K[1, 2] * 2)]
    return K, T, int(image_size[0]), int(image_size[1])


def _backdrop_view(name: str, cameras: dict[str, Any], depth: np.ndarray,
                   rgb: np.ndarray, out_dir: Path) -> dict[str, Any] | None:
    view = next((v for v in cameras.get("views") or [] if str(v["name"]) == name),
                None)
    if view is None:
        return None
    K, T, width, height = _view_intrinsics(view)
    if depth.shape != (height, width):
        return None
    fx, fy, cx, cy = K[0, 0], K[1, 1], K[0, 2], K[1, 2]
    R, t = T[:3, :3], T[:3, 3]
    # Grid sample coordinates (top-left origin).
    us = np.arange(0, width, STRIDE)
    vs = np.arange(0, height, STRIDE)
    uu, vv = np.meshgrid(us, vs)
    z = depth[vv, uu].astype(np.float64)
    valid = np.isfinite(z) & (z > 0.05) & (z < 20.0)
    # Pull each view patch toward its own camera (same projection, smaller z)
    # so the view's own patch is the nearest surface when rendered from that
    # camera, instead of being occluded by other views' slightly inconsistent
    # predicted-depth patches.
    z_depth = z * BACKDROP_DEPTH_SCALE
    cam = np.stack([(uu - cx) * z_depth / fx, (vv - cy) * z_depth / fy,
                    z_depth], axis=-1)
    world = (cam.reshape(-1, 3) - t) @ R  # R^T (cam - t)
    rows, cols = z.shape
    # Build compact vertex list for valid grid points.
    index = np.full((rows, cols), -1, dtype=np.int64)
    count = 0
    vertices = []
    uvs = []
    for r in range(rows):
        for c in range(cols):
            if not valid[r, c]:
                continue
            index[r, c] = count
            count += 1
            vertices.append(world[r * cols + c])
            uvs.append([(uu[r, c] + 0.5) / width, 1.0 - (vv[r, c] + 0.5) / height])
    if count == 0:
        return None
    faces = []
    for r in range(rows - 1):
        for c in range(cols - 1):
            a, b, cc, d = index[r, c], index[r, c + 1], index[r + 1, c + 1], index[r + 1, c]
            if min(a, b, cc, d) < 0:
                continue
            zs = z[r:r + 2, c:c + 2]
            mean = float(zs.mean())
            if float(zs.max() - zs.min()) > DEPTH_JUMP_ABS + DEPTH_JUMP_REL * mean:
                continue
            # Front faces must point toward the camera (reverse winding).
            faces.append((a, cc, b))
            faces.append((a, d, cc))
    if not faces:
        return None
    obj_path = out_dir / "objects" / "_backdrop" / f"{name}.obj"
    png_path = obj_path.with_suffix(".png")
    obj_path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for vertex in vertices:
        lines.append("v " + " ".join(f"{value:.7g}" for value in vertex))
    for uv in uvs:
        lines.append(f"vt {uv[0]:.7g} {uv[1]:.7g}")
    for a, b, cc in faces:
        a1, b1, c1 = a + 1, b + 1, cc + 1
        lines.append(f"f {a1}/{a1} {b1}/{b1} {c1}/{c1}")
    obj_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    from PIL import Image

    gained = np.clip(rgb.astype(np.float64) * BRIGHTNESS_GAIN, 0, 255).astype(np.uint8)
    Image.fromarray(gained).save(png_path)
    return {"view": name, "file": f"_backdrop/{name}.obj",
            "texture": f"_backdrop/{name}.png",
            "vertices": int(count), "faces": int(len(faces))}


def add_backdrop(run_dir: str | Path, out_dir: str | Path, *,
                 cameras_path: str | Path, depth_dir: str | Path,
                 rgb_dir: str | Path, gain: float | None = None) -> dict[str, Any]:
    global BRIGHTNESS_GAIN
    if gain is not None:
        BRIGHTNESS_GAIN = float(gain)
    run_dir = Path(run_dir)
    out_dir = Path(out_dir)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    shutil.copytree(run_dir, out_dir,
                    ignore=shutil.ignore_patterns("evaluation", "derived"))
    cameras = json.loads(Path(cameras_path).read_text(encoding="utf-8"))
    depth_dir = Path(depth_dir)
    rgb_dir = Path(rgb_dir)
    from PIL import Image

    entries = []
    for view in cameras.get("views") or []:
        name = str(view["name"])
        depth_path = depth_dir / f"{name}.npy"
        rgb_path = rgb_dir / f"{name}.png"
        if not depth_path.exists() or not rgb_path.exists():
            continue
        depth = np.load(depth_path).astype(np.float64)
        rgb = np.asarray(Image.open(rgb_path).convert("RGB"))
        entry = _backdrop_view(name, cameras, depth, rgb, out_dir)
        if entry is not None:
            entries.append(entry)
    scene_xml = out_dir / "scene" / "scene.xml"
    tree = ET.parse(scene_xml)
    root = tree.getroot()
    compiler = root.find("compiler")
    if compiler is not None:
        compiler.set("texturedir", "../objects")
    asset = root.find("asset")
    if asset is None:
        asset = ET.SubElement(root, "asset")
    worldbody = root.find("worldbody")
    body = None
    if worldbody is not None:
        body = ET.SubElement(worldbody, "body",
                             {"name": "p8_backdrop__body", "pos": "0 0 0"})
    for entry in entries:
        view = entry["view"]
        mesh_name = f"p8backdrop_{view}"
        tex_name = f"p8btex_{view}"
        mat_name = f"p8bmat_{view}"
        ET.SubElement(asset, "mesh", {"name": mesh_name, "file": entry["file"]})
        ET.SubElement(asset, "texture", {
            "name": tex_name, "type": "2d", "file": entry["texture"]})
        ET.SubElement(asset, "material", {
            "name": mat_name, "texture": tex_name,
            "specular": "0", "shininess": "0", "reflectance": "0"})
        if body is not None:
            ET.SubElement(body, "geom", {
                "name": f"p8bdgeom_{view}", "type": "mesh", "mesh": mesh_name,
                "material": mat_name, "contype": "0", "conaffinity": "0",
                "group": "2", "mass": "0"})
    # Lighting parameters if the appearance export has not already set them.
    visual = root.find("visual")
    if visual is None:
        visual = ET.SubElement(root, "visual")
    headlight = visual.find("headlight")
    if headlight is None:
        headlight = ET.SubElement(visual, "headlight")
    headlight.set("ambient", "0.70 0.70 0.70")
    headlight.set("diffuse", "0.90 0.90 0.90")
    headlight.set("specular", "0.05 0.05 0.05")
    tree.write(scene_xml, encoding="utf-8", xml_declaration=False)
    manifest = {
        "tool": "tools/phase8/add_visual_backdrop.py",
        "source_run": str(run_dir),
        "out_dir": str(out_dir),
        "cameras": str(cameras_path),
        "depth_source": "predicted MoGe-3 depth (RGB-only chain; no GT)",
        "rgb_source": str(rgb_dir),
        "stride_px": STRIDE,
        "brightness_gain": BRIGHTNESS_GAIN,
        "depth_jump_abs_m": DEPTH_JUMP_ABS,
        "depth_jump_rel": DEPTH_JUMP_REL,
        "depth_scale_toward_camera": BACKDROP_DEPTH_SCALE,
        "views": entries,
        "n_views": len(entries),
        "geometry_kind": "visual_only_noncolliding_backdrop",
        "model_calls": 0,
        "ground_truth_read": False,
    }
    eval_dir = out_dir / "evaluation"
    eval_dir.mkdir(parents=True, exist_ok=True)
    (eval_dir / "visual_backdrop.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8")
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--cameras", required=True)
    parser.add_argument("--depth-dir", required=True)
    parser.add_argument("--rgb-dir", required=True)
    parser.add_argument("--gain", type=float, default=None)
    args = parser.parse_args(argv)
    manifest = add_backdrop(
        args.run_dir, args.out_dir, cameras_path=args.cameras,
        depth_dir=args.depth_dir, rgb_dir=args.rgb_dir, gain=args.gain)
    print(json.dumps({
        "out_dir": manifest["out_dir"],
        "n_views": manifest["n_views"],
        "faces": sum(v["faces"] for v in manifest["views"]),
        "vertices": sum(v["vertices"] for v in manifest["views"]),
        "model_calls": manifest["model_calls"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
