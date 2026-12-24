"""Phase 9 P4: parametric material + lighting fitting (clean appearance).

Clean discipline (protocol v3): hard-gate renders must not contain observation
feedback.  This module fits **low-dimensional parameters only**:

  * one base colour per visual geom (3 floats: RGB), estimated from observed
    RGB samples aligned to the rendered geometry (pixel_alignment / render
    segmentation + depth visibility) -- observations enter only as fitted
    scalars;
  * lighting parameters (headlight ambient/diffuse + key/fill directional
    lights) and per-channel shading gain calibrated against the observed
    median colour on the rendered object mask.

No observation-baked UV textures or backdrop geometry are produced: the output
scene.xml carries procedural ``<material>`` assets only and ``appearance_params
.json`` declares ``procedural_textures: []``.  Geometry is never modified.
"""

from __future__ import annotations

import json
import math
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import numpy as np

DEFAULT_FALLBACK_COLOR = (0.55, 0.55, 0.55)
MAX_SAMPLES_PER_GEOM = 4000


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                               default=float) + "\n", encoding="utf-8")


def _quat_to_rot(quat: np.ndarray) -> np.ndarray:
    from scipy.spatial.transform import Rotation

    w, x, y, z = [float(v) for v in quat]
    return Rotation.from_quat([x, y, z, w]).as_matrix()


def _load_obj_vertices(path: Path) -> np.ndarray:
    vertices = []
    for line in path.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if parts and parts[0] == "v" and len(parts) >= 4:
            vertices.append([float(v) for v in parts[1:4]])
    return np.asarray(vertices, dtype=np.float64) if vertices else np.zeros((0, 3))


def _mesh_geom_map(scene_xml: Path) -> dict[str, dict[str, Any]]:
    import mujoco

    model = mujoco.MjModel.from_xml_path(str(scene_xml))
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    root = ET.parse(scene_xml).getroot()
    asset_dir = scene_xml.parent
    compiler = root.find("compiler")
    meshdir = compiler.get("meshdir", ".") if compiler is not None else "."
    files: dict[str, str] = {}
    for node in root.findall("./asset/mesh"):
        if node.get("name") and node.get("file"):
            files[node.get("name")] = node.get("file")
    out: dict[str, dict[str, Any]] = {}
    for geom_id in range(int(model.ngeom)):
        if int(model.geom_type[geom_id]) != int(mujoco.mjtGeom.mjGEOM_MESH):
            continue
        if int(model.geom_group[geom_id]) != 2:
            continue
        mesh_id = int(model.geom_dataid[geom_id])
        if mesh_id < 0:
            continue
        mesh_name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_MESH, mesh_id)
        file = files.get(mesh_name)
        if not file:
            continue
        candidate = (asset_dir / meshdir / file).resolve()
        body_id = int(model.geom_bodyid[geom_id])
        geom_name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_GEOM, geom_id)
        out[str(candidate)] = {
            "geom_id": geom_id,
            "geom_name": str(geom_name),
            "mesh_name": str(mesh_name),
            "body_rot": _quat_to_rot(np.asarray(data.xquat[body_id])),
            "body_pos": np.asarray(data.xpos[body_id], dtype=float),
            "geom_rot": _quat_to_rot(np.asarray(model.geom_quat[geom_id])),
            "geom_pos": np.asarray(model.geom_pos[geom_id], dtype=float),
        }
    return out


def _project(vertices: np.ndarray, view: dict[str, Any]
             ) -> tuple[np.ndarray, np.ndarray]:
    k = np.asarray(view["K"], dtype=float)
    t = np.asarray(view["T_world_to_cam"], dtype=float)
    cam = vertices @ t[:3, :3].T + t[:3, 3]
    z = np.where(np.abs(cam[:, 2]) > 1e-6, cam[:, 2], 1e-6)
    u = (cam[:, 0] * k[0, 0] + cam[:, 2] * k[0, 2]) / z
    v = (cam[:, 1] * k[1, 1] + cam[:, 2] * k[1, 2]) / z
    return np.stack([u, v, cam[:, 2]], axis=1), cam


def sample_visible_colors(run_dir: Path, cameras_path: Path,
                          observed: dict[str, np.ndarray],
                          rendered: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Collect observed RGB samples aligned to each visual geom's vertices."""
    geom_map = _mesh_geom_map(run_dir / "scene" / "scene.xml")
    cameras = json.loads(cameras_path.read_text(encoding="utf-8"))
    views = {str(v["name"]): v for v in cameras.get("views") or []}
    depth_imgs = rendered.get("depth") or {}
    seg_imgs = rendered.get("segmentation") or {}
    samples: dict[str, np.ndarray] = {}
    view_hits: dict[str, set[str]] = {}
    for mesh_path in sorted((run_dir / "objects").glob("*/meshes/visual/*.obj")):
        info = geom_map.get(str(mesh_path.resolve()))
        if info is None:
            continue
        vertices = _load_obj_vertices(mesh_path)
        if len(vertices) == 0:
            continue
        local = vertices @ info["geom_rot"].T + info["geom_pos"]
        world = local @ info["body_rot"].T + info["body_pos"]
        geom_id = int(info["geom_id"])
        geom_name = info["geom_name"]
        collected = []
        for name, view in views.items():
            image = observed.get(name)
            seg = seg_imgs.get(name)
            depth_img = depth_imgs.get(name)
            if image is None or seg is None or depth_img is None:
                continue
            uvz, _ = _project(world, view)
            h, w = image.shape[:2]
            seg_img = seg[..., 0] if np.ndim(seg) == 3 else seg
            u = np.rint(uvz[:, 0]).astype(int)
            v = np.rint(uvz[:, 1]).astype(int)
            inside = (uvz[:, 2] > 0.05) & (u >= 0) & (u < w) & (v >= 0) & (v < h)
            idx = np.where(inside)[0]
            if idx.size == 0:
                continue
            own = seg_img[v[idx], u[idx]] == geom_id
            depth_ok = np.abs(np.asarray(depth_img)[v[idx], u[idx]] - uvz[idx, 2]) < 0.15
            keep = idx[own & depth_ok]
            if keep.size == 0:
                continue
            collected.append(np.asarray(image)[v[keep], u[keep], :3].astype(float) / 255.0)
            view_hits.setdefault(geom_name, set()).add(name)
        if collected:
            arr = np.concatenate(collected, axis=0)
            if len(arr) > MAX_SAMPLES_PER_GEOM:
                step = max(1, len(arr) // MAX_SAMPLES_PER_GEOM)
                arr = arr[::step][:MAX_SAMPLES_PER_GEOM]
            samples[geom_name] = arr
    out: dict[str, dict[str, Any]] = {}
    for geom_name, arr in samples.items():
        out[geom_name] = {
            "rgb": np.median(arr, axis=0).tolist(),
            "n_samples": int(len(arr)),
            "views": sorted(view_hits.get(geom_name, set())),
        }
    # Pixel-mask fallback for geoms with no aligned vertex samples (visible
    # geometry whose vertex projection missed the depth tolerance): use the
    # rendered segmentation mask pixels in each view.  Still a single robust
    # base colour per geom (low-dimensional parameter), never a texture.
    if seg_imgs:
        geom_ids = {int(info["geom_id"]): name
                    for name, info in ((v.get("geom_name"), v)
                                       for v in geom_map.values())}
        for geom_id, geom_name in geom_ids.items():
            if out.get(geom_name, {}).get("n_samples", 0) >= 10:
                continue
            pixel_cols = []
            hit_views = set()
            for name, image in observed.items():
                seg = seg_imgs.get(name)
                if seg is None or image is None:
                    continue
                seg_img = seg[..., 0] if np.ndim(seg) == 3 else seg
                mask = seg_img == geom_id
                if int(mask.sum()) < 10:
                    continue
                pix = image[mask][:, :3].astype(float) / 255.0
                if len(pix) > 1500:
                    pix = pix[::max(1, len(pix) // 1500)][:1500]
                pixel_cols.append(pix)
                hit_views.add(name)
            if pixel_cols:
                arr = np.concatenate(pixel_cols, axis=0)
                out[geom_name] = {
                    "rgb": np.median(arr, axis=0).tolist(),
                    "n_samples": int(len(arr)),
                    "views": sorted(hit_views),
                    "source": "segmentation_mask_pixels",
                }
    return out


def _apply_materials_and_lights(xml_path: Path, colors: dict[str, list[float]],
                                lighting: dict[str, Any]) -> None:
    tree = ET.parse(xml_path)
    root = tree.getroot()
    for tag in ("width", "height"):
        pass
    asset = root.find("asset")
    if asset is None:
        asset = ET.SubElement(root, "asset")
    # Clean appearance: remove any texture/material assets (no file textures).
    for node in list(asset.findall("texture")):
        asset.remove(node)
    for node in list(asset.findall("material")):
        asset.remove(node)
    built: dict[str, str] = {}
    for geom_name, rgb in colors.items():
        mat_name = f"p9mat_{geom_name}"
        r, g, b = [float(np.clip(v, 0.0, 1.0)) for v in rgb[:3]]
        ET.SubElement(asset, "material", {
            "name": mat_name, "rgba": f"{r:.6f} {g:.6f} {b:.6f} 1",
            "specular": str(lighting.get("specular", 0.1)),
            "shininess": str(lighting.get("shininess", 0.1)),
            "reflectance": "0"})
        built[geom_name] = mat_name
    worldbody = root.find("worldbody")
    if worldbody is not None:
        for geom in worldbody.iter("geom"):
            if geom.get("group") != "2":
                continue
            name = geom.get("name")
            if name in built:
                geom.set("material", built[name])
            elif "material" in geom.attrib:
                del geom.attrib["material"]
    visual = root.find("visual")
    if visual is None:
        visual = ET.SubElement(root, "visual")
    headlight = visual.find("headlight")
    if headlight is None:
        headlight = ET.SubElement(visual, "headlight")
    hl = lighting.get("headlight") or {}
    for key in ("ambient", "diffuse", "specular"):
        if key in hl:
            headlight.set(key, " ".join(f"{float(v):.6f}" for v in hl[key]))
    if worldbody is not None:
        existing = {node.get("name"): node for node in worldbody.findall("light")}
        for light in lighting.get("lights") or []:
            name = str(light["name"])
            node = existing.get(name)
            if node is None:
                node = ET.SubElement(worldbody, "light", {"name": name})
            for key in ("directional", "dir", "diffuse", "specular", "castshadow"):
                if key in light:
                    value = light[key]
                    node.set(key, " ".join(f"{float(v):.4f}" for v in value)
                             if isinstance(value, (list, tuple)) else str(value))
    tree.write(xml_path, encoding="utf-8", xml_declaration=False)


def _render_rgb_mask(run_dir: Path, cameras_path: Path,
                     view_names: list[str]) -> tuple[dict[str, np.ndarray],
                                                     dict[str, np.ndarray]]:
    from p2s.scene_loop.render import render_scene

    rendered = render_scene(run_dir, cameras_path, views=view_names,
                            modes=("rgb", "segmentation"))
    rgb = {name: np.asarray(img, dtype=np.float64)
           for name, img in (rendered.get("rgb") or {}).items()}
    masks = {}
    for name, seg in (rendered.get("segmentation") or {}).items():
        seg_img = seg[..., 0] if np.ndim(seg) == 3 else seg
        masks[name] = np.asarray(seg_img) > 0
    return rgb, masks


def fit_run(run_dir: str | Path, cameras_path: str | Path, scene_dir: str | Path,
            out_dir: str | Path, *, fit_iterations: int = 3) -> dict[str, Any]:
    """Fit parametric materials + lights and write a clean-appearance run."""
    from PIL import Image

    from p2s.scene_loop.render import render_scene

    run_dir = Path(run_dir)
    cameras_path = Path(cameras_path)
    scene_dir = Path(scene_dir)
    out_dir = Path(out_dir)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    shutil.copytree(run_dir, out_dir,
                    ignore=shutil.ignore_patterns("evaluation", "derived",
                                                  "_boundary_eval_renders"))
    cameras = json.loads(cameras_path.read_text(encoding="utf-8"))
    view_names = [str(v["name"]) for v in cameras.get("views") or []]
    observed = {name: np.asarray(Image.open(scene_dir / "rgb" / f"{name}.png")
                                 .convert("RGB"), dtype=np.float64)
                for name in view_names}
    # Visibility + observed samples use the geometry-only render.
    base_render = render_scene(out_dir, cameras_path, views=view_names,
                               modes=("depth", "segmentation"))
    samples = sample_visible_colors(out_dir, cameras_path, observed, base_render)
    xml_path = out_dir / "scene" / "scene.xml"
    # Collect all visual geoms (fallback colour when no observed sample).
    geom_names = sorted({geom.get("name") for geom in
                         ET.parse(xml_path).getroot().iter("geom")
                         if geom.get("group") == "2" and geom.get("name")})
    colors: dict[str, list[float]] = {}
    for geom_name in geom_names:
        rec = samples.get(geom_name)
        colors[geom_name] = (list(rec["rgb"]) if rec else list(DEFAULT_FALLBACK_COLOR))
    lighting = {
        "headlight": {"ambient": [0.35, 0.35, 0.35],
                      "diffuse": [0.55, 0.55, 0.55],
                      "specular": [0.05, 0.05, 0.05]},
        "lights": [
            {"name": "p9_key_light", "directional": "true",
             "dir": [0.35, 0.45, -1.0], "diffuse": [0.55, 0.55, 0.55],
             "specular": [0.1, 0.1, 0.1], "castshadow": "false"},
            {"name": "p9_fill_light", "directional": "true",
             "dir": [-0.45, -0.25, -1.0], "diffuse": [0.30, 0.30, 0.30],
             "specular": [0.05, 0.05, 0.05], "castshadow": "false"},
        ],
        "specular": 0.1, "shininess": 0.1,
    }
    history = []
    _apply_materials_and_lights(xml_path, colors, lighting)
    for iteration in range(int(fit_iterations)):
        rgb, masks = _render_rgb_mask(out_dir, cameras_path, view_names)
        per_channel_ratios = []
        for name in view_names:
            mask = masks.get(name)
            if mask is None or int(mask.sum()) < 100 or name not in rgb:
                continue
            obs_med = np.median(observed[name][mask], axis=0)
            ren_med = np.median(rgb[name][mask], axis=0)
            ratio = (obs_med + 1.0) / (ren_med + 1.0)
            per_channel_ratios.append(ratio)
        if not per_channel_ratios:
            history.append({"iteration": iteration, "skipped": "no object mask"})
            break
        gain = np.clip(np.median(np.asarray(per_channel_ratios), axis=0), 0.4, 2.5)
        mean_gain = float(np.mean(gain))
        history.append({"iteration": iteration,
                        "per_channel_gain": gain.tolist(),
                        "mean_gain": mean_gain})
        # Per-channel gain is applied to the fitted material colours only
        # (lighting stays fixed): applying the scalar gain to both colours and
        # lights double-counts brightness and broke the lighting boundary.
        for geom_name in colors:
            colors[geom_name] = [
                float(np.clip(c * g, 0.0, 1.0))
                for c, g in zip(colors[geom_name], gain)]
        _apply_materials_and_lights(xml_path, colors, lighting)
        if float(np.max(np.abs(gain - 1.0))) < 0.03:
            break
    params = {
        "version": "p9_appearance_params_v1",
        "provenance": "param_fitted_from_observations",
        "source_run": str(run_dir),
        "geometry_changed": False,
        "parameter_kind": "per_geom_base_color_plus_lighting",
        "materials": {
            geom_name: {
                "rgba": colors[geom_name] + [1.0],
                "observed_samples": int((samples.get(geom_name) or {}).get("n_samples") or 0),
                "observed_views": (samples.get(geom_name) or {}).get("views") or [],
            } for geom_name in geom_names
        },
        "lighting": lighting,
        "fitting_history": history,
        "procedural_textures": [],
        "observation_pixels_baked": False,
    }
    _write_json(out_dir / "appearance_params.json", params)
    return params


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--cameras", required=True)
    parser.add_argument("--scene-dir", required=True)
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args(argv)
    params = fit_run(args.run_dir, args.cameras, args.scene_dir, args.out_dir)
    print(json.dumps({"out_dir": args.out_dir,
                      "n_materials": len(params["materials"]),
                      "iterations": len(params["fitting_history"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
