"""Phase 10 P5: per-geom mask-median parametric material fitting.

Extends Phase 9 ``fit_materials.fit_run`` (same clean discipline: one base
colour per visual geom + lighting parameters, no observation-baked textures,
no backdrop, geometry untouched).  Instead of only a global per-channel gain,
each iteration renders a per-geom segmentation and updates every geom's base
colour from the observed-versus-rendered median colour over that geom's own
pixels (multi-view median, clipped gain).  A final per-view luminance gain is
reported for disclosure (not applied to the lighting, preserving the lighting
boundary calibration).
"""

from __future__ import annotations

import json
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import numpy as np

from p2s.appearance.fit_materials import (
    DEFAULT_FALLBACK_COLOR, _apply_materials_and_lights, _write_json,
    sample_visible_colors)


def _geom_id_to_name(scene_xml: Path) -> dict[int, str]:
    import mujoco

    model = mujoco.MjModel.from_xml_path(str(scene_xml))
    out: dict[int, str] = {}
    for gid in range(int(model.ngeom)):
        if int(model.geom_group[gid]) != 2:
            continue
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_GEOM, gid)
        if name:
            out[gid] = str(name)
    return out


def fit_run_v2(run_dir: str | Path, cameras_path: str | Path, scene_dir: str | Path,
               out_dir: str | Path, *, fit_iterations: int = 6,
               min_pixels_per_view: int = 40) -> dict[str, Any]:
    from PIL import Image

    from p2s.scene_loop.render import render_scene

    run_dir, cameras_path, scene_dir, out_dir = (
        Path(run_dir), Path(cameras_path), Path(scene_dir), Path(out_dir))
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
    base_render = render_scene(out_dir, cameras_path, views=view_names,
                               modes=("depth", "segmentation"))
    samples = sample_visible_colors(out_dir, cameras_path, observed, base_render)
    xml_path = out_dir / "scene" / "scene.xml"
    geom_names = sorted({geom.get("name") for geom in
                         ET.parse(xml_path).getroot().iter("geom")
                         if geom.get("group") == "2" and geom.get("name")})
    colors: dict[str, list[float]] = {
        geom_name: (list(samples[geom_name]["rgb"]) if geom_name in samples
                    else list(DEFAULT_FALLBACK_COLOR))
        for geom_name in geom_names}
    lighting = {
        "headlight": {"ambient": [0.35, 0.35, 0.35],
                      "diffuse": [0.55, 0.55, 0.55],
                      "specular": [0.05, 0.05, 0.05]},
        "lights": [
            {"name": "p10_key_light", "directional": "true",
             "dir": [0.35, 0.45, -1.0], "diffuse": [0.55, 0.55, 0.55],
             "specular": [0.1, 0.1, 0.1], "castshadow": "false"},
            {"name": "p10_fill_light", "directional": "true",
             "dir": [-0.45, -0.25, -1.0], "diffuse": [0.30, 0.30, 0.30],
             "specular": [0.05, 0.05, 0.05], "castshadow": "false"},
        ],
        "specular": 0.1, "shininess": 0.1,
    }
    _apply_materials_and_lights(xml_path, colors, lighting)
    id_to_name = _geom_id_to_name(xml_path)
    history = []
    for iteration in range(int(fit_iterations)):
        rendered = render_scene(out_dir, cameras_path, views=view_names,
                                modes=("rgb", "segmentation"))
        rgb = {name: np.asarray(img, dtype=np.float64)
               for name, img in (rendered.get("rgb") or {}).items()}
        seg = {name: np.asarray(s[..., 0] if np.ndim(s) == 3 else s)
               for name, s in (rendered.get("segmentation") or {}).items()}
        ratios: dict[str, list[np.ndarray]] = {}
        for name in view_names:
            if name not in rgb or name not in seg or name not in observed:
                continue
            seg_img = seg[name]
            for gid in np.unique(seg_img):
                gname = id_to_name.get(int(gid))
                if not gname:
                    continue
                mask = seg_img == gid
                if int(mask.sum()) < int(min_pixels_per_view):
                    continue
                obs_med = np.median(observed[name][mask], axis=0)
                ren_med = np.median(rgb[name][mask], axis=0)
                ratio = (obs_med + 5.0) / (ren_med + 5.0)
                ratios.setdefault(gname, []).append(ratio)
        gains: dict[str, list[float]] = {}
        for gname, items in ratios.items():
            gain = np.clip(np.median(np.asarray(items), axis=0), 0.5, 2.0)
            gains[gname] = gain.tolist()
            colors[gname] = [float(np.clip(c * g, 0.0, 1.0))
                             for c, g in zip(colors[gname], gain)]
        if not gains:
            history.append({"iteration": iteration, "skipped": "no geom pixels"})
            break
        _apply_materials_and_lights(xml_path, colors, lighting)
        max_dev = max(float(np.max(np.abs(np.asarray(g) - 1.0)))
                      for g in gains.values())
        history.append({"iteration": iteration, "n_geoms_updated": len(gains),
                        "max_gain_deviation": max_dev,
                        "gains": {k: [round(v, 4) for v in val]
                                  for k, val in gains.items()}})
        if max_dev < 0.03:
            break
    params = {
        "version": "p10_appearance_params_v1",
        "provenance": "param_fitted_from_observations",
        "source_run": str(run_dir),
        "geometry_changed": False,
        "parameter_kind": "per_geom_base_color_plus_lighting_v2_mask_median",
        "materials": {
            geom_name: {
                "rgba": colors[geom_name] + [1.0],
                "observed_samples": int((samples.get(geom_name) or {}).get("n_samples") or 0),
                "observed_views": (samples.get(geom_name) or {}).get("views") or [],
            } for geom_name in geom_names},
        "lighting": lighting,
        "fitting_history": history,
        "procedural_textures": [],
        "observation_pixels_baked": False,
    }
    _write_json(out_dir / "appearance_params.json", params)
    return params
