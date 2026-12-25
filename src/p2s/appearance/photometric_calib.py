"""Phase 14 P2: per-scene photometric calibration (synthetic domain).

Deterministic, GT-free (reads only the scene's own observed RGB views on the
evaluation/calibration side — observation pixels never enter the renderer; only
low-dimensional scalar lighting gains and fitted procedural texture colour
endpoints are updated), zero model calls.

For one delivered run:
  * renders the scene with the estimated runtime cameras (RGB + geom-id
    segmentation);
  * iterates (``iterations``):
      1. **per-geom colour update** — for every visual geom, the median
         observed-vs-rendered RGB ratio over geom pixels across views scales
         the procedural texture endpoints (``rgb1`` / ``rgb2``) and any plain
         material base colour; ``appearance_params.procedural_textures``
         params, generation input ``fit_params.color_params`` and canonical
         ``param_hash`` are updated in lockstep (texture discipline v2
         preserved: only fitted colour parameters change);
      2. **per-scene exposure / ambient fit** — a single scalar luminance gain
         (median observed/rendered luminance over the rendered union mask,
         clipped) scales the headlight ambient/diffuse/specular and all
         directional lights (balanced exposure / ambient fit);
  * writes the calibrated run in place and logs per-iteration metrics to
    ``<run>/scene/photometric_calib_report.json`` and
    ``appearance_params.json::photometric_calibration``.
"""

from __future__ import annotations

import hashlib
import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

DEFAULT_ITERATIONS = 5
DEFAULT_MIN_PIXELS = 40
DEFAULT_GEOM_GAIN_BOUNDS = (0.35, 2.5)
DEFAULT_LIGHT_GAIN_BOUNDS = (0.5, 3.0)


def _luminance(rgb: np.ndarray) -> np.ndarray:
    return 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]


def _srgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    arr = np.clip(np.asarray(rgb, dtype=np.float64) / 255.0, 0.0, 1.0)
    linear = np.where(arr <= 0.04045, arr / 12.92,
                      ((arr + 0.055) / 1.055) ** 2.4)
    xyz = linear @ np.array([[0.4124564, 0.2126729, 0.0193339],
                             [0.3575761, 0.7151522, 0.1191920],
                             [0.1804375, 0.0721750, 0.9503041]])
    xyz = xyz / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16.0 / 116.0)
    lab = np.empty_like(f)
    lab[..., 0] = 116.0 * f[..., 1] - 16.0
    lab[..., 1] = 500.0 * (f[..., 0] - f[..., 1])
    lab[..., 2] = 200.0 * (f[..., 1] - f[..., 2])
    return lab


def _hist_intersection(a: np.ndarray, b: np.ndarray, bins: int = 32) -> float:
    ha, _ = np.histogram(a, bins=bins, range=(0, 255), density=False)
    hb, _ = np.histogram(b, bins=bins, range=(0, 255), density=False)
    ha = ha.astype(float) / max(ha.sum(), 1)
    hb = hb.astype(float) / max(hb.sum(), 1)
    return float(np.minimum(ha, hb).sum())


def _param_hash(params: Mapping[str, Any]) -> str:
    blob = json.dumps(dict(params), sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def _key_vec(values: Sequence[float], digits: int = 6) -> str:
    return " ".join(f"{float(v):.{digits}f}" for v in values)


def _geom_names(scene_xml: Path) -> dict[int, str]:
    import mujoco

    model = mujoco.MjModel.from_xml_path(str(scene_xml))
    return {gid: (mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_GEOM, gid) or "")
            for gid in range(int(model.ngeom))}


def _load_observed(observed_rgb_dir: Path, views: Sequence[str]
                   ) -> dict[str, np.ndarray]:
    from PIL import Image

    out = {}
    for name in views:
        path = Path(observed_rgb_dir) / f"{name}.png"
        if path.exists():
            out[name] = np.asarray(Image.open(path).convert("RGB"),
                                   dtype=np.float64)
    return out


def evaluate_rendered(observed: Mapping[str, np.ndarray],
                      rendered: Mapping[str, Any],
                      views: Sequence[str]) -> dict[str, float | None]:
    """Lighting + material metrics on a rendered dict (same definition as
    ``tools/phase8/sim2real_boundary_synth.py``)."""
    rels: list[float] = []
    hists: list[float] = []
    des: list[float] = []
    rgb_map = rendered.get("rgb") or {}
    seg_map = rendered.get("segmentation") or {}
    for name in views:
        if name not in rgb_map or name not in observed:
            continue
        pred = np.asarray(rgb_map[name], dtype=np.float64)
        seg = seg_map.get(name)
        if seg is not None:
            seg_ids = seg[..., 0] if np.ndim(seg) == 3 else seg
            mask = np.asarray(seg_ids) > 0
            if mask.sum() < 0.01 * mask.size:
                mask = np.ones(pred.shape[:2], dtype=bool)
        else:
            mask = np.ones(pred.shape[:2], dtype=bool)
        real = observed[name]
        lr = _luminance(real[mask])
        lp = _luminance(pred[mask])
        mr, mp = float(np.median(lr)), float(np.median(lp))
        rels.append(abs(mp - mr) / max(mr, 1e-6))
        hists.append(_hist_intersection(lr, lp))
        des.append(float(np.median(
            np.linalg.norm(_srgb_to_lab(real[mask])
                           - _srgb_to_lab(pred[mask]), axis=-1))))
    return {
        "rel_median_diff": float(np.median(rels)) if rels else None,
        "hist_intersection": float(np.median(hists)) if hists else None,
        "delta_e_median": float(np.median(des)) if des else None,
    }


def _update_geom_colors(run_dir: Path, seg_by_view: Mapping[str, np.ndarray],
                        rgb_by_view: Mapping[str, np.ndarray],
                        observed: Mapping[str, np.ndarray],
                        id_to_name: Mapping[int, str], *, min_pixels: int,
                        gain_bounds: tuple[float, float]) -> dict[str, Any]:
    ratios: dict[str, list[np.ndarray]] = {}
    for name, seg in seg_by_view.items():
        if name not in rgb_by_view or name not in observed:
            continue
        pred = np.asarray(rgb_by_view[name], dtype=np.float64)
        seg_ids = seg[..., 0] if np.ndim(seg) == 3 else seg
        real = observed[name]
        for gid in np.unique(seg_ids):
            gname = id_to_name.get(int(gid), "")
            if not gname:
                continue
            mask = seg_ids == gid
            if int(mask.sum()) < int(min_pixels):
                continue
            omed = np.median(real[mask], axis=0)
            rmed = np.median(pred[mask], axis=0)
            ratios.setdefault(gname, []).append((omed + 5.0) / (rmed + 5.0))
    tree = ET.parse(run_dir / "scene" / "scene.xml")
    root = tree.getroot()
    asset = root.find("asset")
    if asset is None:
        return {"n_geoms": 0, "gains": {}}
    tex_nodes = {t.get("name"): t for t in asset.findall("texture")}
    mat_nodes = {m.get("name"): m for m in asset.findall("material")}
    params_path = run_dir / "appearance_params.json"
    params = json.loads(params_path.read_text(encoding="utf-8")) \
        if params_path.exists() else {}
    records = params.get("procedural_textures") or []
    rec_by_geom = {str(r.get("geom")): r for r in records}
    lo, hi = gain_bounds
    gains: dict[str, list[float]] = {}
    for gname, items in ratios.items():
        gain = np.clip(np.median(np.asarray(items), axis=0), lo, hi)
        gains[gname] = [float(v) for v in gain]
        tex = tex_nodes.get(f"p13tex_{gname}")
        rec = rec_by_geom.get(gname)
        if tex is not None:
            for key in ("rgb1", "rgb2"):
                raw = tex.get(key)
                if not raw:
                    continue
                vals = np.asarray([float(x) for x in raw.split()], dtype=float)
                new = np.clip(vals * gain, 0.0, 1.0)
                tex.set(key, _key_vec(new))
                if rec is not None and isinstance(rec.get("params"), dict):
                    rec["params"][key] = [float(v) for v in new]
            if rec is not None:
                rec["generation_inputs"]["fit_params"]["color_params"] = [
                    float(v) for v in np.asarray(
                        tex.get("rgb1", "0 0 0").split(), dtype=float)]
                rec["param_hash"] = _param_hash(rec["params"])
        mat = mat_nodes.get(f"p9mat_{gname}")
        if mat is not None and "rgba" in mat.attrib:
            vals = np.asarray([float(x) for x in mat.get("rgba").split()[:3]])
            new = np.clip(vals * gain, 0.0, 1.0)
            mat.set("rgba", _key_vec(list(new) + [1.0]))
            entry = (params.get("materials") or {}).get(gname)
            if isinstance(entry, dict) and entry.get("rgba"):
                entry["rgba"] = [float(v) for v in new] + [1.0]
    tree.write(run_dir / "scene" / "scene.xml", encoding="utf-8",
               xml_declaration=False)
    params_path.write_text(json.dumps(params, indent=2, ensure_ascii=False,
                                      default=float) + "\n", encoding="utf-8")
    return {"n_geoms": len(gains), "gains": gains}


def _apply_light_gain(run_dir: Path, gain: float) -> None:
    tree = ET.parse(run_dir / "scene" / "scene.xml")
    root = tree.getroot()
    visual = root.find("visual")
    if visual is None:
        visual = ET.SubElement(root, "visual")
    headlight = visual.find("headlight")
    if headlight is None:
        headlight = ET.SubElement(visual, "headlight")
    for key in ("ambient", "diffuse", "specular"):
        raw = headlight.get(key) or "0 0 0"
        vals = np.asarray([float(x) for x in raw.split()]) * float(gain)
        headlight.set(key, _key_vec(vals))
    worldbody = root.find("worldbody")
    if worldbody is not None:
        for light in worldbody.findall("light"):
            for key in ("diffuse", "specular"):
                raw = light.get(key)
                if raw:
                    vals = np.asarray([float(x) for x in raw.split()]) * float(gain)
                    light.set(key, " ".join(f"{float(v):.4f}" for v in vals))
    tree.write(run_dir / "scene" / "scene.xml", encoding="utf-8",
               xml_declaration=False)
    params_path = run_dir / "appearance_params.json"
    if params_path.exists():
        params = json.loads(params_path.read_text(encoding="utf-8")) or {}
        lighting = params.get("lighting") or {}
        hl = lighting.get("headlight") or {}
        for key in ("ambient", "diffuse", "specular"):
            if key in hl:
                hl[key] = [float(v) * float(gain) for v in hl[key]]
        for light in lighting.get("lights") or []:
            for key in ("diffuse", "specular"):
                if key in light:
                    light[key] = [float(v) * float(gain) for v in light[key]]
        params["lighting"] = lighting
        params_path.write_text(json.dumps(params, indent=2, ensure_ascii=False,
                                          default=float) + "\n",
                               encoding="utf-8")


def calibrate_scene(run_dir: str | Path, cameras_path: str | Path,
                    observed_rgb_dir: str | Path, *,
                    iterations: int = DEFAULT_ITERATIONS,
                    min_pixels: int = DEFAULT_MIN_PIXELS,
                    geom_gain_bounds: tuple[float, float] = DEFAULT_GEOM_GAIN_BOUNDS,
                    light_gain_bounds: tuple[float, float] = DEFAULT_LIGHT_GAIN_BOUNDS,
                    ) -> dict[str, Any]:
    """Per-scene photometric calibration (in place); returns its report."""
    from p2s.scene_loop.render import render_scene

    run_dir = Path(run_dir)
    cameras_path = Path(cameras_path)
    cameras = json.loads(cameras_path.read_text(encoding="utf-8"))
    views = [str(v["name"]) for v in cameras.get("views") or []]
    observed = _load_observed(Path(observed_rgb_dir), views)
    scene_xml = run_dir / "scene" / "scene.xml"
    id_to_name = _geom_names(scene_xml)

    def render() -> dict[str, Any]:
        return render_scene(run_dir, cameras_path, views=views,
                            modes=("rgb", "segmentation"))

    history: list[dict[str, Any]] = []
    rendered = render()
    initial = evaluate_rendered(observed, rendered, views)
    cumulative_light_gain = 1.0
    for it in range(int(iterations)):
        # 1. per-geom colour update against the current render
        rgb_by_view = rendered.get("rgb") or {}
        seg_by_view = rendered.get("segmentation") or {}
        color_report = _update_geom_colors(
            run_dir, seg_by_view, rgb_by_view, observed, id_to_name,
            min_pixels=min_pixels, gain_bounds=geom_gain_bounds)
        rendered = render()
        # 2. exposure/ambient gain measured on the post-colour render
        rgb_by_view = rendered.get("rgb") or {}
        seg_by_view = rendered.get("segmentation") or {}
        ratios = []
        for name in views:
            if name not in rgb_by_view or name not in observed:
                continue
            seg = seg_by_view.get(name)
            if seg is not None:
                seg_ids = seg[..., 0] if np.ndim(seg) == 3 else seg
                mask = np.asarray(seg_ids) > 0
                if mask.sum() < 0.01 * mask.size:
                    mask = np.ones(np.asarray(rgb_by_view[name]).shape[:2],
                                   dtype=bool)
            else:
                mask = np.ones(np.asarray(rgb_by_view[name]).shape[:2],
                               dtype=bool)
            lr = _luminance(observed[name][mask])
            lp = _luminance(np.asarray(rgb_by_view[name], dtype=np.float64)[mask])
            ratios.append(float(np.median(lr)) / max(float(np.median(lp)), 1e-6))
        gain = float(np.clip(np.median(ratios) if ratios else 1.0,
                             light_gain_bounds[0], light_gain_bounds[1]))
        _apply_light_gain(run_dir, gain)
        cumulative_light_gain *= gain
        rendered = render()
        metrics = evaluate_rendered(observed, rendered, views)
        history.append({
            "iteration": it,
            "n_geoms_updated": color_report["n_geoms"],
            "lighting_gain": gain,
            "cumulative_lighting_gain": cumulative_light_gain,
            "metrics": metrics,
        })
    final = evaluate_rendered(observed, rendered, views)
    report = {
        "stage": "phase14_p2_photometric_calib",
        "run_dir": str(run_dir),
        "iterations": int(iterations),
        "initial_metrics": initial,
        "final_metrics": final,
        "cumulative_lighting_gain": cumulative_light_gain,
        "history": history,
        "model_calls": 0,
        "note": ("observation pixels only calibrate low-dimensional scalar light "
                 "gains and fitted procedural texture colour parameters; no "
                 "observation image enters the renderer."),
    }
    params_path = run_dir / "appearance_params.json"
    if params_path.exists():
        params = json.loads(params_path.read_text(encoding="utf-8")) or {}
        params.setdefault("photometric_calibration", {}).update({
            "stage": "phase14_p2_photometric_calib",
            "iterations": int(iterations),
            "cumulative_lighting_gain": cumulative_light_gain,
            "initial_metrics": initial,
            "final_metrics": final,
        })
        params_path.write_text(json.dumps(params, indent=2, ensure_ascii=False,
                                          default=float) + "\n",
                               encoding="utf-8")
    out = run_dir / "scene" / "photometric_calib_report.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False,
                              default=float) + "\n", encoding="utf-8")
    return report
