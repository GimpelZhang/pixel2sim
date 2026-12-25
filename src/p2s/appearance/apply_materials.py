"""Phase 11 P2: structure + object-part parametric materialisation.

Reuses the Phase 9/10 clean parameterised appearance pipeline
(``fit_materials_v2``): one base colour per visual geom + low-dimensional
lighting parameters.  Observation pixels enter fitted scalars only — no
observation-baked textures, no backdrop geometry, geometry untouched.

Extensions over ``fit_materials_v2``:

* structure bodies injected by Phase 10 P2 (geoms named ``room__*``) are
  first-class material targets: floor / walls / counters get fitted base
  colours from the observed views (per-geom segmentation + RGB/Lab median
  update), alongside object part geoms (one material per visual geom —
  doors / panels / edges / bodies differ per geom);
* lighting calibration: a scalar lighting gain per scene is fitted against
  the observed median luminance on the rendered union mask, scaling the
  headlight and key/fill directional lights (low-dimensional, clean);
* subset switches for the F2 three-factor attribution:
  ``fit_structure`` / ``fit_objects`` / ``fit_lighting`` can be turned on/off
  independently; non-fitted geoms keep their incoming baseline base colours.
"""

from __future__ import annotations

import json
import math
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Mapping

import numpy as np

from p2s.appearance.fit_materials import (
    DEFAULT_FALLBACK_COLOR, _apply_materials_and_lights, _write_json)
from p2s.appearance.fit_materials_v2 import lab_to_rgb, to_lab

DEFAULT_LIGHTING = {
    "headlight": {"ambient": [0.35, 0.35, 0.35],
                  "diffuse": [0.55, 0.55, 0.55],
                  "specular": [0.05, 0.05, 0.05]},
    "lights": [
        {"name": "p11_key_light", "directional": "true",
         "dir": [0.35, 0.45, -1.0], "diffuse": [0.55, 0.55, 0.55],
         "specular": [0.1, 0.1, 0.1], "castshadow": "false"},
        {"name": "p11_fill_light", "directional": "true",
         "dir": [-0.45, -0.25, -1.0], "diffuse": [0.30, 0.30, 0.30],
         "specular": [0.05, 0.05, 0.05], "castshadow": "false"},
    ],
    "specular": 0.1, "shininess": 0.1,
}


def _copy_run(src: Path, dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns(
        "evaluation", "derived", "_boundary_eval_renders",
        "placement_refine_report.json"))


def _geom_colors_from_xml(scene_xml: Path) -> tuple[dict[str, list[float]],
                                                    dict[str, str]]:
    """Initial per-geom colours + geom kind (structure/object) from XML."""
    colors: dict[str, list[float]] = {}
    kinds: dict[str, str] = {}
    root = ET.parse(scene_xml).getroot()
    for geom in root.iter("geom"):
        if geom.get("group") != "2":
            continue
        name = geom.get("name")
        if not name:
            continue
        rgba = geom.get("rgba")
        if rgba:
            try:
                vals = [float(v) for v in rgba.split()[:3]]
                colors[name] = vals
            except ValueError:
                pass
        kinds[name] = "structure" if name.startswith("room__") else "object"
    return colors, kinds


def _load_existing_params(run_dir: Path) -> dict[str, Any]:
    path = run_dir / "appearance_params.json"
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _apply_json_params(xml_path: Path, colors: dict[str, list[float]],
                       lighting: dict[str, Any]) -> None:
    _apply_materials_and_lights(xml_path, colors, lighting)


def _luminance(rgb: np.ndarray) -> np.ndarray:
    return 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]


def _scale_lighting(lighting: Mapping[str, Any], gain: float) -> dict[str, Any]:
    out = json.loads(json.dumps(lighting))
    hl = out.setdefault("headlight", {})
    for key in ("ambient", "diffuse", "specular"):
        if key in hl:
            hl[key] = [float(np.clip(v * gain, 0.0, 1.5)) for v in hl[key]]
    for light in out.get("lights") or []:
        for key in ("diffuse", "specular"):
            if key in light:
                light[key] = [float(np.clip(v * gain, 0.0, 1.5))
                              for v in light[key]]
    return out


def fit_scene(run_dir: str | Path, cameras_path: str | Path,
              scene_dir: str | Path, out_dir: str | Path, *,
              fit_structure: bool = True, fit_objects: bool = True,
              fit_lighting: bool = True, fit_iterations: int = 6,
              lab_iterations: int = 2, lighting_iterations: int = 3,
              min_pixels_per_view: int = 40,
              lighting_gain_mode: str = "median_ratio") -> dict[str, Any]:
    from PIL import Image

    from p2s.scene_loop.render import render_scene

    run_dir, cameras_path, scene_dir, out_dir = (
        Path(run_dir), Path(cameras_path), Path(scene_dir), Path(out_dir))
    _copy_run(run_dir, out_dir)
    cameras = json.loads(cameras_path.read_text(encoding="utf-8"))
    view_names = [str(v["name"]) for v in cameras.get("views") or []]
    observed = {name: np.asarray(Image.open(scene_dir / "rgb" / f"{name}.png")
                                 .convert("RGB"), dtype=np.float64)
                for name in view_names}
    xml_path = out_dir / "scene" / "scene.xml"
    colors, kinds = _geom_colors_from_xml(xml_path)
    existing = _load_existing_params(run_dir)
    for name, entry in (existing.get("materials") or {}).items():
        rgba = entry.get("rgba") if isinstance(entry, dict) else None
        if rgba and len(rgba) >= 3:
            colors[name] = [float(v) for v in rgba[:3]]
    for name in kinds:
        colors.setdefault(name, list(DEFAULT_FALLBACK_COLOR))
    lighting = json.loads(json.dumps(
        existing.get("lighting") or DEFAULT_LIGHTING))
    # make sure our default light names exist (if existing used p9 names keep)
    if not lighting.get("lights"):
        lighting = json.loads(json.dumps(DEFAULT_LIGHTING))
    selected = {name for name, kind in kinds.items()
                if (kind == "structure" and fit_structure)
                or (kind == "object" and fit_objects)}
    _apply_json_params(xml_path, colors, lighting)
    history: list[dict[str, Any]] = []

    def seg_geom_names(rendered: dict[str, Any]) -> dict[int, str]:
        import mujoco

        model = mujoco.MjModel.from_xml_path(str(xml_path))
        out: dict[int, str] = {}
        for gid in range(int(model.ngeom)):
            if int(model.geom_group[gid]) != 2:
                continue
            nm = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_GEOM, gid)
            if nm:
                out[gid] = str(nm)
        return out

    id_to_name = seg_geom_names({})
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
                if not gname or gname not in selected:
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
        _apply_json_params(xml_path, colors, lighting)
        max_dev = max(float(np.max(np.abs(np.asarray(g) - 1.0)))
                      for g in gains.values())
        history.append({"iteration": iteration, "phase": "rgb_median",
                        "n_geoms_updated": len(gains),
                        "n_structure": sum(1 for g in gains if kinds.get(g) == "structure"),
                        "n_object": sum(1 for g in gains if kinds.get(g) == "object"),
                        "max_gain_deviation": max_dev})
        if max_dev < 0.03:
            break
    for lab_iter in range(int(lab_iterations)):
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
                if not gname or gname not in selected:
                    continue
                mask = seg_img == gid
                if int(mask.sum()) < int(min_pixels_per_view):
                    continue
                med_lab = np.median(to_lab(observed[name][mask]), axis=0)
                target = lab_to_rgb(med_lab)
                rmed = np.median(rgb[name][mask], axis=0)
                ratios.setdefault(gname, []).append((target + 5.0) / (rmed + 5.0))
        gains = {}
        for gname, items in ratios.items():
            gain = np.clip(np.median(np.asarray(items), axis=0), 0.5, 2.0)
            gains[gname] = gain.tolist()
            colors[gname] = [float(np.clip(c * g, 0.0, 1.0))
                             for c, g in zip(colors[gname], gain)]
        if not gains:
            history.append({"iteration": 100 + lab_iter, "phase": "lab_median",
                            "skipped": "no geom pixels"})
            break
        _apply_json_params(xml_path, colors, lighting)
        history.append({"iteration": 100 + lab_iter, "phase": "lab_median",
                        "n_geoms_updated": len(gains),
                        "n_structure": sum(1 for g in gains if kinds.get(g) == "structure"),
                        "n_object": sum(1 for g in gains if kinds.get(g) == "object")})
    if fit_lighting:
        for it in range(int(lighting_iterations)):
            rendered = render_scene(out_dir, cameras_path, views=view_names,
                                    modes=("rgb", "segmentation"))
            rgb = {name: np.asarray(img, dtype=np.float64)
                   for name, img in (rendered.get("rgb") or {}).items()}
            seg = {name: np.asarray(s[..., 0] if np.ndim(s) == 3 else s)
                   for name, s in (rendered.get("segmentation") or {}).items()}
            ratios = []
            obs_ls: list[float] = []
            ren_ls: list[float] = []
            for name in view_names:
                if name not in rgb or name not in seg or name not in observed:
                    continue
                mask = seg[name] > 0
                if int(mask.sum()) < int(min_pixels_per_view):
                    continue
                obs_l = float(np.median(_luminance(observed[name][mask])))
                ren_l = float(np.median(_luminance(rgb[name][mask])))
                if ren_l > 1e-6:
                    ratios.append(obs_l / ren_l)
                    obs_ls.append(obs_l)
                    ren_ls.append(ren_l)
            if not ratios:
                history.append({"iteration": 200 + it, "phase": "lighting",
                                "skipped": "no mask pixels"})
                break
            if lighting_gain_mode == "balanced":
                # Phase 12 P5 exposure-aware calibration: choose the scalar
                # gain that minimises the median per-view relative luminance
                # error (the boundary-eval lighting objective), not the median
                # obs/ren ratio (which ignores asymmetric relative weights).
                obs_arr = np.asarray(obs_ls, dtype=float)
                ren_arr = np.asarray(ren_ls, dtype=float)
                grid = np.geomspace(0.10, 5.0, 500)
                rel = np.abs(grid[:, None] * ren_arr[None, :]
                             - obs_arr[None, :]) / np.maximum(obs_arr[None, :], 1e-6)
                obj = np.median(rel, axis=1) + 1e-6 * np.mean(rel, axis=1)
                gain = float(np.clip(grid[int(np.argmin(obj))], 0.10, 5.0))
            else:
                gain = float(np.clip(np.median(ratios), 0.4, 2.0))
            lighting = _scale_lighting(lighting, gain)
            _apply_json_params(xml_path, colors, lighting)
            history.append({"iteration": 200 + it, "phase": "lighting",
                            "gain": gain, "mode": lighting_gain_mode})
            if abs(gain - 1.0) < 0.03:
                break
    params = {
        "version": "p11_appearance_params_v1",
        "provenance": "param_fitted_from_observations",
        "source_run": str(run_dir),
        "geometry_changed": False,
        "parameter_kind": "per_geom_base_color_plus_calibrated_lighting_structure_object",
        "flags": {"fit_structure": bool(fit_structure),
                  "fit_objects": bool(fit_objects),
                  "fit_lighting": bool(fit_lighting)},
        "materials": {
            geom_name: {
                "rgba": colors[geom_name] + [1.0],
                "kind": kinds.get(geom_name, "object"),
                "fitted": geom_name in selected,
            } for geom_name in sorted(colors)},
        "lighting": lighting,
        "fitting_history": history,
        "procedural_textures": [],
        "observation_pixels_baked": False,
    }
    _write_json(out_dir / "appearance_params.json", params)
    return params
