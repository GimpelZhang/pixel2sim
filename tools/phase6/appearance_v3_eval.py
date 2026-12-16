#!/usr/bin/env python3
"""Phase 6 P4: appearance fitting with observed-pixel <-> geom alignment.

For each of the five delivered scenes:
  1. render the delivered scene, fit the global light intensity (Phase 4);
  2. align observed RGB pixels to rendered geoms in 3D (calibrated observed
     depth back-projection + visibility projection + depth consistency), so
     pixels are not sampled under the misaligned rendered masks;
  3. segment the aligned observed pixels into CIELAB regions and assign each
     rendered geom to a region using its aligned samples;
  4. fit per-geom base-colour scales under the consistency gate (>=3 views,
     log-brightness spread <=0.35, 0.2-5x) using aligned samples, create one
     material per accepted geom, refit the light;
  5. report brightness/colour error and DINOv3 similarity before/after.

    tools/run.sh python tools/phase6/appearance_v3_eval.py \
        --out /mnt/E/pixel2sim/runs_p6/p4/appearance \
        --doc docs/phase6/appearance_v3.md
"""

from __future__ import annotations

import os as _os
_os.environ.setdefault("MUJOCO_GL", "egl")

import argparse
import json
import os
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
SCENE_ROOT = DATA_ROOT / "scenes_p3"
SCENES = [
    ("robocasa_layout02_style01", DATA_ROOT / "runs_p3" / "p8_scene_relax" / "robocasa_layout02_style01"),
    ("robocasa_layout04_style03", DATA_ROOT / "runs_p3" / "p8_scenes_relax4" / "robocasa_layout04_style03"),
    ("robocasa_layout05_style05", DATA_ROOT / "runs_p3" / "p8_scenes_relax4" / "robocasa_layout05_style05"),
    ("robocasa_layout07_style07", DATA_ROOT / "runs_p3" / "p8_scenes_relax79" / "robocasa_layout07_style07"),
    ("robocasa_layout09_style09", DATA_ROOT / "runs_p3" / "p8_scenes_relax79" / "robocasa_layout09_style09"),
]
VIEWS = ["orbit00", "orbit02", "orbit04", "orbit06", "orbit08", "orbit10", "top00", "top02"]


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def _scratch(run_dir: Path, out_root: Path) -> Path:
    scratch = out_root / "scratch" / run_dir.name
    if scratch.exists():
        shutil.rmtree(scratch)
    (scratch / "objects").mkdir(parents=True)
    for object_dir in (run_dir / "objects").iterdir():
        if object_dir.is_dir():
            os.symlink(object_dir.resolve(), scratch / "objects" / object_dir.name,
                       target_is_directory=True)
    scene_dir = scratch / "scene"
    scene_dir.mkdir()
    for name in ("scene.xml", "plan.json", "free_objects.json"):
        source = run_dir / "scene" / name
        if source.exists():
            shutil.copy2(source, scene_dir / name)
    return scratch


def _observed(scene: str) -> dict[str, Any]:
    import numpy as np
    from PIL import Image

    images = {}
    for view in VIEWS:
        path = SCENE_ROOT / scene / "rgb" / f"{view}.png"
        if path.exists():
            images[view] = np.asarray(Image.open(path).convert("RGB"))
    return images


def _object_masks(render: dict[str, Any], model: Any) -> dict[str, Any]:
    import numpy as np

    from p2s.scene_loop.render import object_pixel_maps

    out = {}
    for view, segmentation in (render.get("segmentation") or {}).items():
        objects = object_pixel_maps(model, segmentation)["objects"]
        mask = np.zeros(segmentation.shape[:2], dtype=bool)
        for value in objects.values():
            mask |= value
        out[view] = mask
    return out


def _object_geom_ids(model: Any) -> list[int]:
    import mujoco

    ids = []
    for geom_id in range(model.ngeom):
        if int(model.geom_contype[geom_id]) != 0 or int(model.geom_conaffinity[geom_id]) != 0:
            continue
        body_id = int(model.geom_bodyid[geom_id])
        body_name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, body_id) or ""
        if "__" in body_name:
            ids.append(geom_id)
    return ids


def _disable_headlight(xml_path: Path) -> None:
    tree = ET.parse(xml_path)
    root = tree.getroot()
    visual = root.find("visual")
    if visual is None:
        visual = ET.SubElement(root, "visual")
    headlight = visual.find("headlight")
    if headlight is None:
        headlight = ET.SubElement(visual, "headlight")
    headlight.set("ambient", "0 0 0")
    headlight.set("diffuse", "0 0 0")
    headlight.set("specular", "0 0 0")
    tree.write(xml_path, encoding="utf-8", xml_declaration=False)


def _geom_material_colors(xml_path: Path) -> dict[int, list[float]]:
    tree = ET.parse(xml_path)
    root = tree.getroot()
    materials = {m.get("name"): m.get("rgba") or "0.5 0.5 0.5 1"
                 for m in root.iter("material")}
    colors: dict[int, list[float]] = {}
    for geom_id, geom in enumerate(root.iter("geom")):
        material = materials.get(geom.get("material") or "")
        if material is None:
            geom_rgba = geom.get("rgba")
            material = geom_rgba or "0.5 0.5 0.5 1"
        values = [float(v) for v in material.split()[:4]]
        colors[geom_id] = values[:3]
    return colors


def _write_geom_materials(xml_path: Path, geom_ids: list[int],
                          base_colors: dict[int, list[float]],
                          scales: dict[int, list[float]] | None = None
                          ) -> dict[int, str]:
    tree = ET.parse(xml_path)
    root = tree.getroot()
    asset = root.find("asset")
    if asset is None:
        asset = ET.SubElement(root, "asset")
    geoms = list(root.iter("geom"))
    names: dict[int, str] = {}
    scales = scales or {}
    for geom_id in geom_ids:
        if not (0 <= geom_id < len(geoms)):
            continue
        name = f"p6_geom_{geom_id}"
        base = base_colors.get(geom_id) or [0.5, 0.5, 0.5]
        scale = scales.get(geom_id) or [1.0, 1.0, 1.0]
        rgba = [float(max(0.0, min(1.0, base[i] * scale[i]))) for i in range(3)]
        material = None
        for existing in asset.iter("material"):
            if existing.get("name") == name:
                material = existing
                break
        if material is None:
            material = ET.SubElement(asset, "material", {"name": name})
        material.set("rgba", f"{rgba[0]:.6g} {rgba[1]:.6g} {rgba[2]:.6g} 1")
        geoms[geom_id].set("material", name)
        names[geom_id] = name
    tree.write(xml_path, encoding="utf-8", xml_declaration=False)
    return names


def _rendered_median_by_geom(render: dict[str, Any], geom_ids: list[int],
                             views: list[str]) -> dict[str, dict[str, list[float]]]:
    import numpy as np

    out: dict[str, dict[str, list[float]]] = {}
    rendered_rgb = render.get("rgb") or {}
    for view in views:
        segmentation = (render.get("segmentation") or {}).get(view)
        rgb = rendered_rgb.get(view)
        if segmentation is None or rgb is None:
            continue
        geom_map = segmentation[..., 0] if segmentation.ndim == 3 else segmentation
        rgb_arr = np.asarray(rgb, dtype=float)
        for geom_id in geom_ids:
            mask = geom_map == geom_id
            if int(mask.sum()) < 20:
                continue
            out.setdefault(view, {})[str(geom_id)] = [
                float(v) for v in np.median(rgb_arr[mask], axis=0)]
    return out


def _save_rgb(images: dict[str, Any], out_dir: Path) -> list[str]:
    from PIL import Image

    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for view in VIEWS:
        if view not in images:
            continue
        path = out_dir / f"{view}.png"
        Image.fromarray(images[view].astype("uint8")).save(path)
        paths.append(str(path))
    return paths


def evaluate_scene(scene: str, run_dir: Path, out_root: Path, *,
                   k_regions: int = 6) -> dict[str, Any]:
    import mujoco
    import numpy as np

    from p2s.appearance.fit import (add_area_lights, brightness_error,
                                    color_error, fit_light_intensity,
                                    material_scales, scale_light_intensity)
    from p2s.appearance.pixel_alignment import (
        align_observed_pixels_to_geoms, geom_region_assignments,
        observed_medians_by_geom_view, segment_aligned_pixels)
    from p2s.metrics.similarity import (encode_images, encoder_notes,
                                        mean_matched_similarity)
    from p2s.scene_loop.render import render_scene

    cameras = SCENE_ROOT / scene / "cameras.json"
    scratch = _scratch(run_dir, out_root)
    scene_xml = scratch / "scene" / "scene.xml"
    observed = _observed(scene)
    result: dict[str, Any] = {"scene_id": scene, "run_dir": str(run_dir),
                              "scratch": str(scratch), "error": None,
                              "views": VIEWS}
    try:
        baseline = render_scene(scratch, cameras, views=VIEWS,
                                modes=("rgb", "segmentation"))
        model = mujoco.MjModel.from_xml_path(str(scene_xml))
        masks = _object_masks(baseline, model)
        result["brightness_before"] = brightness_error(
            observed, baseline.get("rgb") or {}, masks)
        result["color_before"] = color_error(observed, baseline.get("rgb") or {},
                                             masks)
        camera_data = json.loads(cameras.read_text(encoding="utf-8"))
        eyes = []
        for view in camera_data.get("views") or []:
            t = np.asarray(view["T_world_to_cam"], dtype=float)
            eyes.append(-t[:3, :3].T @ t[:3, 3])
        eyes = np.asarray(eyes)
        footprint = [float(eyes[:, 0].min() - 0.5),
                     float(eyes[:, 1].min() - 0.5),
                     float(eyes[:, 0].max() + 0.5),
                     float(eyes[:, 1].max() + 0.5)]
        _disable_headlight(scene_xml)
        add_area_lights(scene_xml, footprint, height_m=2.6, columns=3, rows=2)

        def render_with(intensity: float) -> dict[str, Any]:
            scale_light_intensity(scene_xml, intensity)
            rendered = render_scene(scratch, cameras, views=VIEWS,
                                    modes=("rgb",))
            return rendered.get("rgb") or {}

        light_fit = fit_light_intensity(render_with, observed, masks, iterations=7)
        result["light"] = {"intensity": light_fit["intensity"],
                           "error": light_fit["error"]}
        scale_light_intensity(scene_xml, light_fit["intensity"])

        geometry_render = render_scene(
            scratch, cameras, views=VIEWS,
            modes=("rgb", "depth", "segmentation"))
        model = mujoco.MjModel.from_xml_path(str(scene_xml))
        object_geoms = _object_geom_ids(model)
        alignment = align_observed_pixels_to_geoms(
            observed, SCENE_ROOT / scene, cameras, geometry_render,
            geom_ids_allowed=object_geoms, stride=3,
            depth_tolerance_m=0.08)
        observed_pixels = alignment["observed_pixels"]
        aligned_total = sum(int(np.asarray(p).sum() // 3)
                            for per_view in observed_pixels.values()
                            for p in per_view.values())
        result["alignment"] = {
            "geoms_with_samples": len(observed_pixels),
            "aligned_pixels": aligned_total,
            "views": alignment["diagnostics"].get("views"),
        }
        segmentation_payload: dict[str, Any] = {
            "k": int(k_regions), "error": None}
        result["materials"] = {"accepted": {}, "rejected": {}}
        if observed_pixels:
            try:
                segmented = segment_aligned_pixels(observed_pixels,
                                                   k=k_regions, seed=0)
                centers = segmented["centers"]
                assigned = geom_region_assignments(observed_pixels, centers)
                segmentation_payload.update({
                    "centers_lab": [[float(v) for v in row] for row in centers],
                    "counts": segmented["counts"],
                    "geoms_assigned": len(assigned["assignments"]),
                    "regions_present": assigned["regions"],
                })
            except Exception as exc:
                segmentation_payload["error"] = f"{type(exc).__name__}: {exc}"
                assigned = {"assignments": {}}
            geom_ids = sorted(int(g) for g in assigned["assignments"])
            if geom_ids:
                base_colors = _geom_material_colors(scene_xml)
                _write_geom_materials(scene_xml, geom_ids, base_colors)
                material_render = render_scene(
                    scratch, cameras, views=VIEWS,
                    modes=("rgb", "segmentation"))
                observed_medians = observed_medians_by_geom_view(
                    observed_pixels)
                rendered_medians = _rendered_median_by_geom(
                    material_render, geom_ids, VIEWS)
                ratios: dict[str, dict[str, list[float]]] = {}
                for view, per_geom in observed_medians.items():
                    for geom_key, obs in per_geom.items():
                        ren = (rendered_medians.get(view) or {}).get(geom_key)
                        if ren is None:
                            continue
                        ratios.setdefault(view, {})[geom_key] = [
                            float(max(obs[i], 1.0) / max(ren[i], 1.0))
                            for i in range(3)]
                scales = material_scales(ratios)
                result["materials"] = scales
                segmentation_payload["ratios"] = {
                    "views_with_ratio": sorted(set(ratios)),
                    "geoms_with_ratio": sorted({geom for per in ratios.values()
                                                for geom in per}),
                }
                accepted_scales: dict[int, list[float]] = {}
                for key, value in (scales.get("accepted") or {}).items():
                    accepted_scales[int(str(key).lstrip("g"))] = value["scale"]
                if accepted_scales:
                    _write_geom_materials(scene_xml, list(accepted_scales),
                                          base_colors, accepted_scales)
                    refit = fit_light_intensity(
                        render_with, observed, masks, iterations=5,
                        initial=light_fit["intensity"])
                    result["light_refit"] = {"intensity": refit["intensity"],
                                             "error": refit["error"]}
                    scale_light_intensity(scene_xml, refit["intensity"])
                result["materials_applied"] = sorted(accepted_scales)
        result["segmentation"] = segmentation_payload

        final = render_scene(scratch, cameras, views=VIEWS,
                             modes=("rgb", "segmentation"))
        model = mujoco.MjModel.from_xml_path(str(scene_xml))
        final_masks = _object_masks(final, model)
        result["brightness_after"] = brightness_error(
            observed, final.get("rgb") or {}, final_masks)
        result["color_after"] = color_error(observed, final.get("rgb") or {},
                                            final_masks)
        try:
            reference_paths = [str(SCENE_ROOT / scene / "rgb" / f"{view}.png")
                               for view in VIEWS
                               if (SCENE_ROOT / scene / "rgb" / f"{view}.png").exists()]
            before_paths = _save_rgb(
                baseline.get("rgb") or {},
                out_root / "renders" / scene / "before")
            after_paths = _save_rgb(
                final.get("rgb") or {},
                out_root / "renders" / scene / "after")
            if reference_paths and len(reference_paths) == len(before_paths):
                ref = encode_images(reference_paths, encoder="dinov3")
                before = encode_images(before_paths, encoder="dinov3")
                after = encode_images(after_paths, encoder="dinov3")
                result["dino_before"] = mean_matched_similarity(before, ref)["mean"]
                result["dino_after"] = mean_matched_similarity(after, ref)["mean"]
        except Exception as exc:
            result["similarity_note"] = f"{type(exc).__name__}: {exc}"
        result["encoder_notes"] = encoder_notes("dinov3")
        shutil.copy2(scene_xml, out_root / "scenes" / scene / "appearance_v3.xml") \
            if (out_root / "scenes" / scene).mkdir(parents=True, exist_ok=True) is None else None
    except Exception as exc:
        import traceback

        traceback.print_exc()
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result


def _fmt(value: Any, digits: int = 4) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def _write_doc(path: Path, results: list[dict[str, Any]]) -> None:
    lines = ["# Phase 6 P4 · 外观像素对应与材质采纳（F4）", "",
             "流程：掩码-geom 3D 对齐（观测深度反投影 + 多视角投影 + 深度一致性投票）→",
             "对齐样本 CIELAB 分割 → 逐 geom 基色缩放门控（≥3 视角、对数亮度散布 ≤0.35、0.2–5×）",
             "→ 采纳材质写入并重拟合灯光。", "",
             "| scene | 亮度误差 前 | 后 | 降幅 | 色差 前 | 后 | DINOv3 前 | 后 | 对齐样本 geom 数 | 采纳材质 | 区域数 |",
             "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for result in results:
        before = result.get("brightness_before")
        after = result.get("brightness_after")
        reduction = (None if before in (None, 0) or after is None
                     else 1.0 - float(after) / float(before))
        accepted = len(((result.get("materials") or {}).get("accepted") or {}))
        segmentation = result.get("segmentation") or {}
        lines.append(
            f"| {result['scene_id']} | {_fmt(before)} | {_fmt(after)} | "
            f"{_fmt(reduction)} | {_fmt(result.get('color_before'))} | "
            f"{_fmt(result.get('color_after'))} | {_fmt(result.get('dino_before'))} | "
            f"{_fmt(result.get('dino_after'))} | "
            f"{(result.get('alignment') or {}).get('geoms_with_samples', 0)} | "
            f"{accepted} | {segmentation.get('geoms_assigned', 0)} |")
    lines += ["", "F4 判据：材质候选在 ≥3 个场景被采纳（硬）；亮度误差 ≥50% 降幅 ≥4/5（软；",
              "Phase 5 基线 3/5）；色差 5/5 维持；DINOv3 不降。未达如实记录，不改门槛。"]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(DATA_ROOT / "runs_p6" / "p4" / "appearance"))
    parser.add_argument("--doc", default=str(ROOT / "docs" / "phase6" / "appearance_v3.md"))
    parser.add_argument("--only", default=None)
    parser.add_argument("--k", type=int, default=6)
    args = parser.parse_args(argv)
    out_root = Path(args.out)
    results = []
    for scene, run_dir in SCENES:
        if args.only and args.only not in scene:
            continue
        if not (run_dir / "scene" / "scene.xml").exists():
            print(f"[appearance_v3] skip {scene}: missing run", flush=True)
            continue
        print(f"[appearance_v3] {scene}: fitting", flush=True)
        result = evaluate_scene(scene, run_dir, out_root, k_regions=args.k)
        results.append(result)
        accepted = len(((result.get("materials") or {}).get("accepted") or {}))
        print(f"[appearance_v3] {scene}: before={result.get('brightness_before')} "
              f"after={result.get('brightness_after')} accepted={accepted} "
              f"geoms={(result.get('alignment') or {}).get('geoms_with_samples')} "
              f"err={result.get('error')}", flush=True)
    payload = {"schema_version": 3, "scenes": results}
    _write_json(out_root / "appearance_v3.json", payload)
    _write_doc(Path(args.doc), results)
    return 0


if __name__ == "__main__":
    sys.exit(main())
