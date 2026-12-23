#!/usr/bin/env python3
"""Phase 8 P6: deterministic appearance export (MTL/UV/textures + lights).

Post-processes a completed run directory into a new one with observation-baked
appearance (CP0 protocol unchanged; no model calls; deterministic):

* for every delivered visual OBJ mesh, project mesh vertices into the 16
  estimated runtime cameras, sample the observed RGB where the vertex is
  visible (rendered segmentation == its own visual geom), and bake a per-mesh
  texture atlas + MTL (``map_Kd``);
* write explicit light elements / headlight parameters into the copied
  ``scene.xml``;
* record a manifest with per-mesh visibility statistics.

Geometry (vertices/faces) is unchanged, so mesh closure (F7 Closed) and the
F6 penetration guard are unaffected; a guard rerun is still recorded.

    tools/run.sh python tools/phase8/export_appearance.py \
        --run-dir <source run> --cameras <runtime_input/cameras.json> \
        --scene-dir <scenes_p8/<scene>> --out-dir <new run dir>
"""

from __future__ import annotations

import os
os.environ.setdefault("MUJOCO_GL", "egl")

import argparse
import json
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

ATLAS_PX = 1024


def _quat_to_rot(quat: np.ndarray) -> np.ndarray:
    from scipy.spatial.transform import Rotation

    w, x, y, z = [float(v) for v in quat]
    return Rotation.from_quat([x, y, z, w]).as_matrix()


def _mesh_geom_map(scene_xml: Path) -> dict[str, dict[str, Any]]:
    """Map resolved OBJ file path -> visual geom + body rest transform."""
    import mujoco

    model = mujoco.MjModel.from_xml_path(str(scene_xml))
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    # Parse asset mesh file entries.
    tree = ET.parse(scene_xml)
    root = tree.getroot()
    asset_dir = scene_xml.parent
    files: dict[str, str] = {}
    for node in root.findall("./asset/mesh"):
        name = node.get("name")
        file = node.get("file")
        if name and file:
            files[name] = file
    out: dict[str, dict[str, Any]] = {}
    for geom_id in range(int(model.ngeom)):
        if int(model.geom_type[geom_id]) != int(mujoco.mjtGeom.mjGEOM_MESH):
            continue
        if int(model.geom_group[geom_id]) != 2 and not (
                int(model.geom_contype[geom_id]) == 0
                and int(model.geom_conaffinity[geom_id]) == 0):
            continue
        mesh_id = int(model.geom_dataid[geom_id])
        if mesh_id < 0:
            continue
        mesh_name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_MESH, mesh_id)
        file = files.get(mesh_name)
        if not file:
            continue
        # Resolve relative to the scene.xml's meshdir.
        compiler = root.find("compiler")
        meshdir = compiler.get("meshdir", ".") if compiler is not None else "."
        candidate = (asset_dir / meshdir / file).resolve()
        body_id = int(model.geom_bodyid[geom_id])
        body_rot = _quat_to_rot(data.xquat[body_id])
        body_pos = np.asarray(data.xpos[body_id], dtype=float)
        geom_rot = _quat_to_rot(model.geom_quat[geom_id])
        geom_pos = np.asarray(model.geom_pos[geom_id], dtype=float)
        out[str(candidate)] = {
            "geom_id": geom_id,
            "mesh_name": mesh_name,
            "body_id": body_id,
            "body_rot": body_rot, "body_pos": body_pos,
            "geom_rot": geom_rot, "geom_pos": geom_pos,
        }
    return out


def _project(vertices: np.ndarray, view: dict[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    K = np.asarray(view["K"], dtype=float)
    T = np.asarray(view["T_world_to_cam"], dtype=float)
    cam = vertices @ T[:3, :3].T + T[:3, 3]
    z = cam[:, 2]
    safe = np.where(np.abs(z) > 1e-6, z, 1e-6)
    u = (cam[:, 0] * K[0, 0] + cam[:, 2] * K[0, 2]) / safe
    v = (cam[:, 1] * K[1, 1] + cam[:, 2] * K[1, 2]) / safe
    return np.stack([u, v, z], axis=1), cam


def _load_obj(path: Path) -> tuple[np.ndarray, np.ndarray]:
    vertices = []
    faces = []
    for line in path.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if not parts:
            continue
        if parts[0] == "v":
            vertices.append([float(x) for x in parts[1:4]])
        elif parts[0] == "f":
            indices = [int(token.split("/")[0]) - 1 for token in parts[1:]]
            if len(indices) >= 3:
                for i in range(1, len(indices) - 1):
                    faces.append([indices[0], indices[i], indices[i + 1]])
    return np.asarray(vertices, dtype=np.float64), np.asarray(faces, dtype=np.int64)


def _write_textured_obj(path: Path, vertices: np.ndarray, faces: np.ndarray,
                        vertex_uvs: np.ndarray, mtl_name: str) -> None:
    """Write an OBJ with one shared ``vt`` per vertex (topology preserved).

    Per-face UVs would split vertices in trimesh's OBJ loader and break mesh
    closure; a per-vertex palette texture keeps exactly one (v, vt) per vertex.
    """
    lines = [f"mtllib {mtl_name}", f"usemtl mat_{path.stem}"]
    for vertex in vertices:
        lines.append("v " + " ".join(f"{v:.9g}" for v in vertex))
    for uv in vertex_uvs:
        lines.append(f"vt {uv[0]:.9g} {uv[1]:.9g}")
    for a, b, c in faces + 1:
        lines.append(f"f {a}/{a} {b}/{b} {c}/{c}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def bake_run(run_dir: Path, cameras_path: Path, scene_dir: Path,
             out_dir: Path, *, atlas_px: int = ATLAS_PX) -> dict[str, Any]:
    from PIL import Image
    from p2s.scene_loop.render import render_scene

    run_dir = Path(run_dir)
    out_dir = Path(out_dir)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    shutil.copytree(run_dir, out_dir,
                    ignore=shutil.ignore_patterns("evaluation"))
    cameras = json.loads(Path(cameras_path).read_text(encoding="utf-8"))
    views = {str(v["name"]): v for v in cameras.get("views") or []}
    view_names = list(views)
    observed = {}
    for name in view_names:
        image = Image.open(Path(scene_dir) / "rgb" / f"{name}.png").convert("RGB")
        observed[name] = np.asarray(image, dtype=np.uint8)
    rendered = render_scene(out_dir, cameras_path, views=view_names,
                            modes=("depth", "segmentation"))
    depth = rendered["depth"]
    seg = rendered["segmentation"]
    mesh_map = _mesh_geom_map(out_dir / "scene" / "scene.xml")
    manifest: list[dict[str, Any]] = []
    texture_materials: dict[str, str] = {}
    visual_root = out_dir / "objects"
    for mesh_path in sorted(visual_root.glob("*/meshes/visual/*.obj")):
        resolved = str(mesh_path.resolve())
        info = mesh_map.get(resolved)
        vertices, faces = _load_obj(mesh_path)
        if info is None or len(vertices) == 0 or len(faces) == 0:
            manifest.append({"mesh": str(mesh_path), "status": "unmapped"})
            continue
        # Local -> world (raw OBJ vertices -> geom local -> body world).
        local = vertices @ info["geom_rot"].T + info["geom_pos"]
        world = local @ info["body_rot"].T + info["body_pos"]
        colors = np.zeros((len(vertices), 3), dtype=np.float64)
        weights = np.zeros(len(vertices), dtype=np.float64)
        geom_id = int(info["geom_id"])
        for name in view_names:
            uvz, _ = _project(world, views[name])
            image = observed[name]
            h, w = image.shape[:2]
            seg_img = seg[name]
            if seg_img.ndim == 3:
                seg_img = seg_img[..., 0]
            depth_img = depth[name]
            u = np.round(uvz[:, 0]).astype(int)
            v = np.round(uvz[:, 1]).astype(int)
            inside = (uvz[:, 2] > 0.05) & (u >= 0) & (u < w) & (v >= 0) & (v < h)
            if not np.any(inside):
                continue
            idx = np.where(inside)[0]
            own = seg_img[v[idx], u[idx]] == geom_id
            # Visibility check against rendered depth of this mesh.
            depth_ok = np.abs(depth_img[v[idx], u[idx]] - uvz[idx, 2]) < 0.15
            keep = idx[own & depth_ok]
            if keep.size == 0:
                continue
            colors[keep] += image[v[keep], u[keep]].astype(np.float64) / 255.0
            weights[keep] += 1.0
        visible = weights > 0
        if np.any(visible):
            colors[visible] /= weights[visible, None]
        fallback = colors[visible].mean(axis=0) if np.any(visible) else np.array([0.55, 0.55, 0.55])
        colors[~visible] = fallback
        # Per-vertex palette texture (shared vt per vertex -> closure intact).
        n_faces = len(faces)
        n_vertices = len(vertices)
        side = 1
        while side * side < n_vertices:
            side *= 2
        side = max(16, min(side, atlas_px))
        palette = np.zeros((side, side, 3), dtype=np.uint8)
        vertex_uvs = np.zeros((n_vertices, 2), dtype=np.float64)
        for index in range(n_vertices):
            row, col = divmod(index, side)
            if row >= side:
                break
            palette[row, col] = np.clip(colors[index] * 255.0, 0, 255).astype(np.uint8)
            vertex_uvs[index] = [(col + 0.5) / side, 1.0 - (row + 0.5) / side]
        # MuJoCo renders OBJ MTL textures dark without explicit material
        # assets; the palette is pre-gained (1.8x) to match observed levels.
        gain = float(getattr(bake_run, "_brightness_gain", 1.8))
        gained = np.clip(palette.astype(np.float64) * gain, 0, 255).astype(np.uint8)
        texture_path = mesh_path.with_suffix(".png")
        Image.fromarray(gained).save(texture_path)
        texture_materials[str(info.get("mesh_name"))] = (mesh_path.stem, texture_path.name)
        mtl_name = mesh_path.with_suffix(".mtl").name
        (mesh_path.parent / mtl_name).write_text(
            f"newmtl mat_{mesh_path.stem}\n"
            "Ka 0.2 0.2 0.2\nKd 1 1 1\nKs 0 0 0\nNs 1\nd 1\nillum 1\n"
            f"map_Kd {texture_path.name}\n", encoding="utf-8")
        _write_textured_obj(mesh_path, vertices, faces, vertex_uvs, mtl_name)
        manifest.append({
            "mesh": str(mesh_path.relative_to(out_dir)),
            "status": "textured",
            "vertices": int(len(vertices)),
            "faces": int(n_faces),
            "visible_vertices": int(visible.sum()),
            "visible_fraction": float(visible.mean()),
            "geometry_changed": False,
        })
    # Explicit lights + headlight tuning in scene.xml.
    scene_xml = out_dir / "scene" / "scene.xml"
    tree = ET.parse(scene_xml)
    root = tree.getroot()
    # MuJoCo material/texture assets assigned to the visual geoms.
    compiler = root.find("compiler")
    if compiler is not None:
        compiler.set("texturedir", "../objects")
    asset = root.find("asset")
    if asset is None:
        asset = ET.SubElement(root, "asset")
    mesh_file_to_name = {}
    for node in asset.findall("mesh"):
        if node.get("name") and node.get("file"):
            mesh_file_to_name[node.get("file")] = node.get("name")
    built_mat: dict[str, str] = {}
    for mesh_name, (stem, png_name) in texture_materials.items():
        if not mesh_name:
            continue
        tex_name = f"p8tex_{mesh_name}"
        mat_name = f"p8mat_{mesh_name}"
        # texture file path relative to texturedir (run_dir/objects)
        rel_png = None
        for node in asset.findall("mesh"):
            if node.get("name") == mesh_name and node.get("file"):
                rel_png = node.get("file").rsplit(".", 1)[0] + ".png"
                break
        if rel_png is None:
            continue
        ET.SubElement(asset, "texture", {
            "name": tex_name, "type": "2d", "file": rel_png})
        ET.SubElement(asset, "material", {
            "name": mat_name, "texture": tex_name,
            "specular": "0.1", "shininess": "0.1", "reflectance": "0"})
        built_mat[mesh_name] = mat_name
    wb_nodes = root.find("worldbody")
    if wb_nodes is not None:
        for geom in wb_nodes.iter("geom"):
            mesh_name = geom.get("mesh")
            if mesh_name in built_mat and geom.get("group") == "2":
                geom.set("material", built_mat[mesh_name])
    visual = root.find("visual")
    if visual is None:
        visual = ET.SubElement(root, "visual")
    headlight = visual.find("headlight")
    if headlight is None:
        headlight = ET.SubElement(visual, "headlight")
    headlight.set("ambient", "0.70 0.70 0.70")
    headlight.set("diffuse", "0.90 0.90 0.90")
    headlight.set("specular", "0.05 0.05 0.05")
    worldbody = root.find("worldbody")
    if worldbody is not None:
        existing = {node.get("name") for node in worldbody.findall("light")}
        for name, direction, diffuse in (
                ("p8_key_light", "0.35 0.45 -1", "0.60 0.60 0.60"),
                ("p8_fill_light", "-0.45 -0.25 -1", "0.30 0.30 0.30")):
            if name in existing:
                continue
            ET.SubElement(worldbody, "light", {
                "name": name, "directional": "true", "dir": direction,
                "diffuse": diffuse, "specular": "0.1 0.1 0.1",
                "castshadow": "false"})
    tree.write(scene_xml, encoding="utf-8", xml_declaration=False)
    manifest_payload = {
        "source_run": str(run_dir),
        "out_dir": str(out_dir),
        "cameras": str(cameras_path),
        "meshes": manifest,
        "n_textured": sum(1 for m in manifest if m.get("status") == "textured"),
        "geometry_changed": False,
        "materials": built_mat,
        "texture_brightness_gain": 1.8,
        "model_calls": 0,
    }
    (out_dir / "evaluation").mkdir(parents=True, exist_ok=True)
    (out_dir / "evaluation" / "appearance_export.json").write_text(
        json.dumps(manifest_payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8")
    return manifest_payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--cameras", required=True)
    parser.add_argument("--scene-dir", required=True)
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args(argv)
    result = bake_run(Path(args.run_dir), Path(args.cameras),
                      Path(args.scene_dir), Path(args.out_dir))
    print(json.dumps({
        "out_dir": result["out_dir"],
        "n_textured": result["n_textured"],
        "n_meshes": len(result["meshes"]),
        "geometry_changed": result["geometry_changed"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
