#!/usr/bin/env python3
"""Phase 5 P6/E6: appearance fitting with material segmentation.

For each of the five scenes:
  1. render the delivered reconstruction and fit the global light intensity
     above the observed floor footprint (Phase 4 procedure);
  2. segment the observed object pixels into colour/material regions
     (deterministic CIELAB k-means), classify each rendered geom by its
     observed median colour, create one MuJoCo material per region;
  3. fit an independent base-colour scale per region under the Phase 4
     consistency gate (>=3 views, log-brightness spread <= 0.35, 0.2-5x)
     and refit the lights;
  4. report brightness/colour error and DINOv3 similarity before/after.

    tools/run.sh python tools/phase5/appearance_v2_eval.py \
        --out /mnt/E/pixel2sim/runs_p5/appearance \
        --doc docs/phase5/appearance_v2.md
"""

from __future__ import annotations

import os as _os
_os.environ.setdefault("MUJOCO_GL", "egl")

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
SCENE_ROOT = DATA_ROOT / "scenes_p3"
SCENES = [
    ("robocasa_layout02_style01", DATA_ROOT / "runs_p3" / "p8_scene_relax"
     / "robocasa_layout02_style01"),
    ("robocasa_layout04_style03", DATA_ROOT / "runs_p3" / "p8_scenes_relax4"
     / "robocasa_layout04_style03"),
    ("robocasa_layout05_style05", DATA_ROOT / "runs_p3" / "p8_scenes_relax4"
     / "robocasa_layout05_style05"),
    ("robocasa_layout07_style07", DATA_ROOT / "runs_p3" / "p8_scenes_relax79"
     / "robocasa_layout07_style07"),
    ("robocasa_layout09_style09", DATA_ROOT / "runs_p3" / "p8_scenes_relax79"
     / "robocasa_layout09_style09"),
]
DEFAULT_RUN_ROOT = DATA_ROOT / "runs_p4" / "hybrid" / "hybrid_final"
DELIVERED_SCENES = {
    "robocasa_layout02_style01": DATA_ROOT / "runs_p3" / "p8_scene_relax" / "robocasa_layout02_style01",
    "robocasa_layout04_style03": DATA_ROOT / "runs_p3" / "p8_scenes_relax4" / "robocasa_layout04_style03",
    "robocasa_layout05_style05": DATA_ROOT / "runs_p3" / "p8_scenes_relax4" / "robocasa_layout05_style05",
    "robocasa_layout07_style07": DATA_ROOT / "runs_p3" / "p8_scenes_relax79" / "robocasa_layout07_style07",
    "robocasa_layout09_style09": DATA_ROOT / "runs_p3" / "p8_scenes_relax79" / "robocasa_layout09_style09",
}
VIEWS = ["orbit00", "orbit04", "orbit08", "top00"]


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def _scratch(run_dir: Path, out_root: Path) -> Path:
    import shutil

    scratch = out_root / run_dir.name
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


def _observed_pixels_by_geom(render: dict[str, Any], observed: dict[str, Any],
                             model: Any, views: list[str]
                             ) -> dict[int, dict[str, Any]]:
    """geom id -> view -> observed RGB pixels under that geom's rendered mask."""
    import numpy as np

    object_geoms = set(_object_geom_ids(model))
    result: dict[int, dict[str, Any]] = {}
    for view in views:
        segmentation = (render.get("segmentation") or {}).get(view)
        if segmentation is None or view not in observed:
            continue
        geom_ids = segmentation[..., 0] if segmentation.ndim == 3 else segmentation
        rgb = np.asarray(observed[view], dtype=np.float32)
        for geom_id in np.unique(geom_ids):
            geom_id = int(geom_id)
            if geom_id not in object_geoms:
                continue
            mask = geom_ids == geom_id
            pixels = rgb[mask]
            if len(pixels) == 0:
                continue
            result.setdefault(geom_id, {})[view] = pixels
    return result


def _render_median_by_region(render: dict[str, Any], geom_regions: dict[str, int],
                             views: list[str]) -> dict[str, dict[str, list[float]]]:
    import numpy as np

    per_view: dict[str, dict[str, list[float]]] = {}
    rgb_views = render.get("rgb") or {}
    for view in views:
        segmentation = (render.get("segmentation") or {}).get(view)
        rgb = rgb_views.get(view)
        if segmentation is None or rgb is None:
            continue
        geom_ids = segmentation[..., 0] if segmentation.ndim == 3 else segmentation
        rgb_arr = np.asarray(rgb, dtype=np.float64)
        for geom_text, region in geom_regions.items():
            geom_id = int(geom_text)
            mask = geom_ids == geom_id
            if int(mask.sum()) < 20:
                continue
            median = np.median(rgb_arr[mask], axis=0)
            per_view.setdefault(view, {})[str(region)] = [
                float(v) for v in median]
    return per_view


def _observed_median_by_geom_view(observed_pixels: dict[int, dict[str, Any]],
                                  geom_regions: dict[str, int],
                                  views: list[str]
                                  ) -> dict[str, dict[str, list[float]]]:
    import numpy as np

    aggregator: dict[tuple[str, str], list[Any]] = {}
    for geom_text, region in geom_regions.items():
        geom_id = int(geom_text)
        for view, pixels in (observed_pixels.get(geom_id) or {}).items():
            aggregator.setdefault((view, str(region)), []).append(
                np.asarray(pixels, dtype=np.float64))
    out: dict[str, dict[str, list[float]]] = {}
    for (view, region), chunks in aggregator.items():
        pixels = np.concatenate(chunks, axis=0)
        if len(pixels) == 0:
            continue
        median = np.median(pixels, axis=0)
        out.setdefault(view, {})[region] = [float(v) for v in median]
    return out


def _rendered_median_by_region(render: dict[str, Any],
                               geom_regions: dict[str, int],
                               views: list[str]
                               ) -> dict[str, dict[str, list[float]]]:
    import numpy as np

    render_rgb = render.get("rgb") or {}
    geom_ids_by_region: dict[str, list[int]] = {}
    for geom_text, region in geom_regions.items():
        geom_ids_by_region.setdefault(str(region), []).append(int(geom_text))
    out: dict[str, dict[str, list[float]]] = {}
    for view in views:
        segmentation = (render.get("segmentation") or {}).get(view)
        if segmentation is None or view not in render_rgb:
            continue
        geom_ids_img = (segmentation[..., 0]
                        if segmentation.ndim == 3 else segmentation)
        rgb_arr = np.asarray(render_rgb[view], dtype=np.float64)
        for region, geom_ids in geom_ids_by_region.items():
            mask = np.isin(geom_ids_img, geom_ids)
            if int(mask.sum()) < 20:
                continue
            median = np.median(rgb_arr[mask], axis=0)
            out.setdefault(view, {})[region] = [float(v) for v in median]
    return out


def _ratio_views(observed_medians: dict[str, dict[str, list[float]]],
                 rendered_medians: dict[str, dict[str, list[float]]]
                 ) -> dict[str, dict[str, list[float]]]:
    ratios: dict[str, dict[str, list[float]]] = {}
    for view, regions in observed_medians.items():
        for region, obs in regions.items():
            ren = (rendered_medians.get(view) or {}).get(region)
            if ren is None:
                continue
            ratios.setdefault(view, {})[region] = [
                float(max(obs[i], 1.0) / max(ren[i], 1.0)) for i in range(3)]
    return ratios


def evaluate_scene(scene: str, run_dir: Path, out_root: Path,
                   *, k_regions: int = 6) -> dict[str, Any]:
    import mujoco
    import numpy as np

    from p2s.appearance.fit import (add_area_lights, brightness_error,
                                    color_error, fit_light_intensity,
                                    material_scales, scale_light_intensity)
    from p2s.appearance.segmentation import (apply_material_table,
                                             assign_geoms_to_regions,
                                             segment_pixels)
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
        result["footprint"] = footprint
        disable_headlight(scene_xml)
        add_area_lights(scene_xml, footprint, height_m=2.6, columns=3, rows=2)

        def render_with(intensity: float) -> dict[str, Any]:
            scale_light_intensity(scene_xml, intensity)
            rendered = render_scene(scratch, cameras, views=VIEWS,
                                    modes=("rgb", "segmentation"))
            return rendered.get("rgb") or {}

        light_fit = fit_light_intensity(render_with, observed, masks,
                                        iterations=7)
        result["light"] = {"intensity": light_fit["intensity"],
                           "error": light_fit["error"],
                           "history": light_fit["history"]}
        scale_light_intensity(scene_xml, light_fit["intensity"])

        # --- P6 material segmentation -------------------------------------
        light_render = render_scene(scratch, cameras, views=VIEWS,
                                    modes=("rgb", "segmentation"))
        model = mujoco.MjModel.from_xml_path(str(scene_xml))
        observed_pixels = _observed_pixels_by_geom(light_render, observed,
                                                   model, VIEWS)
        all_pixels = [pixels.reshape(-1, 3)
                      for per_view in observed_pixels.values()
                      for pixels in per_view.values()]
        segment: dict[str, Any] = {"k": int(k_regions), "error": None}
        if all_pixels:
            pooled = np.concatenate(all_pixels, axis=0)
            if len(pooled) > 60000:
                step = max(1, len(pooled) // 60000)
                pooled = pooled[::step]
            segmentation = segment_pixels(pooled, k=k_regions, seed=0,
                                          max_samples=60000)
            centers = segmentation["centers"]
            assigned = assign_geoms_to_regions(observed_pixels, centers)
            geom_regions = {str(geom_id): item["region"]
                            for geom_id, item in assigned["assignments"].items()}
            segment.update({
                "centers_lab": [[float(v) for v in row] for row in centers],
                "counts": segmentation["counts"],
                "geoms_assigned": len(geom_regions),
                "regions_present": assigned["regions"],
            })
            # Write base materials and re-render to measure per-region ratios.
            apply_material_table(scene_xml, geom_regions)
            material_render = render_scene(scratch, cameras, views=VIEWS,
                                           modes=("rgb", "segmentation"))
            observed_medians = _observed_median_by_geom_view(
                observed_pixels, geom_regions, VIEWS)
            rendered_medians = _rendered_median_by_region(
                material_render, geom_regions, VIEWS)
            ratios = _ratio_views(observed_medians, rendered_medians)
            scales = material_scales(ratios)
            segment["ratios"] = ratios
            segment["materials"] = scales
            result["materials"] = scales
            if not scales["accepted"]:
                # Finer material segmentation fallback (Phase 5 P6): fit an
                # independent base-colour scale per rendered geom under the
                # same consistency gate.  A geom region combines several
                # heterogeneous geoms whose rendered masks misalign with the
                # observation; per-geom regions use only that geom's pixels.
                view_geoms: dict[str, dict[str, list[float]]] = {}
                light_rgb = light_render.get("rgb") or {}
                for view in VIEWS:
                    segmentation_view = (light_render.get("segmentation") or {}).get(view)
                    if segmentation_view is None or view not in light_rgb:
                        continue
                    geom_ids_img = (segmentation_view[..., 0]
                                    if segmentation_view.ndim == 3
                                    else segmentation_view)
                    rgb_arr = np.asarray(light_rgb[view], dtype=np.float64)
                    for geom_text in geom_regions:
                        geom_id = int(geom_text)
                        obs_pixels = (observed_pixels.get(geom_id) or {}).get(view)
                        if obs_pixels is None or len(obs_pixels) < 20:
                            continue
                        mask_geom = geom_ids_img == geom_id
                        if int(mask_geom.sum()) < 20:
                            continue
                        ren_median = np.median(rgb_arr[mask_geom], axis=0)
                        obs_median = np.median(obs_pixels, axis=0)
                        ratio = [float(max(obs_median[i], 1.0) /
                                       max(ren_median[i], 1.0))
                                 for i in range(3)]
                        view_geoms.setdefault(view, {})[f"g{geom_id}"] = ratio
                geom_scales = material_scales(view_geoms)
                segment["geom_materials"] = geom_scales
                if geom_scales["accepted"]:
                    geom_regions_map = {}
                    region_scales = {}
                    for key, value in geom_scales["accepted"].items():
                        geom_id = int(str(key).lstrip("g"))
                        geom_regions_map[str(geom_id)] = geom_id
                        region_scales[str(geom_id)] = value["scale"]
                    apply_material_table(scene_xml, geom_regions_map,
                                         region_scales=region_scales)
                    refit = fit_light_intensity(render_with, observed, masks,
                                                iterations=5,
                                                initial=light_fit["intensity"])
                    result["light_refit"] = {"intensity": refit["intensity"],
                                             "error": refit["error"]}
                    scale_light_intensity(scene_xml, refit["intensity"])
                    result["materials"] = {"accepted": geom_scales["accepted"],
                                           "rejected": geom_scales["rejected"],
                                           "granularity": "geom"}
            elif scales["accepted"]:
                region_scales = {key: value["scale"]
                                 for key, value in scales["accepted"].items()}
                apply_material_table(scene_xml, geom_regions,
                                     region_scales=region_scales)
                refit = fit_light_intensity(render_with, observed, masks,
                                            iterations=5,
                                            initial=light_fit["intensity"])
                result["light_refit"] = {"intensity": refit["intensity"],
                                         "error": refit["error"]}
                scale_light_intensity(scene_xml, refit["intensity"])
        else:
            segment["error"] = "no object pixels visible"
            result["materials"] = {"accepted": {}, "rejected": {}}
        result["segmentation"] = segment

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
            before_paths = _save_rgb(baseline.get("rgb") or {},
                                     out_root / "renders" / scene / "before")
            after_paths = _save_rgb(final.get("rgb") or {},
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
        import shutil

        (out_root / scene).mkdir(parents=True, exist_ok=True)
        shutil.copy2(scene_xml, out_root / scene / "appearance.xml")
    except Exception as exc:
        import traceback

        traceback.print_exc()
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result


def disable_headlight(xml_path: Path) -> None:
    import xml.etree.ElementTree as ET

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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(DATA_ROOT / "runs_p5" / "appearance"))
    parser.add_argument("--doc", default=str(ROOT / "docs" / "phase5"
                                             / "appearance_v2.md"))
    parser.add_argument("--run-root", default=None)
    parser.add_argument("--run-set", default="delivered",
                        choices=["delivered", "hybrid_final"])
    parser.add_argument("--only", default=None)
    parser.add_argument("--k", type=int, default=6)
    args = parser.parse_args(argv)
    out_root = Path(args.out)
    results = []
    for scene, _default in SCENES:
        if args.only and args.only not in scene:
            continue
        if args.run_root is not None and args.run_set == "hybrid_final":
            run_dir = Path(args.run_root) / scene
        elif args.run_set == "hybrid_final":
            run_dir = DEFAULT_RUN_ROOT / scene
        else:
            run_dir = DELIVERED_SCENES.get(scene, DEFAULT_RUN_ROOT / scene)
        if not (run_dir / "scene" / "scene.xml").exists():
            print(f"[appearance] skip {scene}: missing {run_dir}", flush=True)
            continue
        print(f"[appearance] {scene}: fitting", flush=True)
        result = evaluate_scene(scene, run_dir, out_root, k_regions=args.k)
        results.append(result)
        accepted = len(((result.get("materials") or {}).get("accepted") or {}))
        print(f"[appearance] {scene}: before={result.get('brightness_before')} "
              f"after={result.get('brightness_after')} accepted={accepted} "
              f"err={result.get('error')}", flush=True)
    payload = {"schema_version": 2, "scenes": results}
    _write_json(out_root / "appearance.json", payload)
    _write_doc(Path(args.doc), results)
    print(json.dumps({"scenes": len(results),
                      "errors": [r["scene_id"] for r in results if r.get("error")]},
                     indent=2))
    return 0


def _fmt(value: Any, digits: int = 4) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def _write_doc(path: Path, results: list[dict[str, Any]]) -> None:
    lines = ["# Phase 5 P6 · 外观拟合深化（E6）", "",
             "口径：灯光沿用 Phase 4 全局拟合；材质在观测物体像素上按 CIELAB 聚类分割为区域，",
             "每个渲染 geom 按观测中位色归类到一个材质区域，各区域独立拟合基色缩放",
             "（沿用 Phase 4 一致性门控：≥3 视角、对数亮度散布 ≤0.35、0.2–5 倍），随后重拟合灯光。",
             "", "| scene | 亮度误差 前 | 后 | 降幅 | 色差 前 | 后 | DINOv3 前 | 后 | 区域数 | 采纳材质 |",
             "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for result in results:
        before = result.get("brightness_before")
        after = result.get("brightness_after")
        reduction = (None if before in (None, 0) or after is None
                     else 1.0 - float(after) / float(before))
        before_c = result.get("color_before")
        after_c = result.get("color_after")
        reduction_c = (None if before_c in (None, 0) or after_c is None
                       else 1.0 - float(after_c) / float(before_c))
        segmentation = result.get("segmentation") or {}
        accepted = len((result.get("materials") or {}).get("accepted") or {})
        lines.append(
            f"| {result['scene_id']} | {_fmt(before)} | {_fmt(after)} | "
            f"{_fmt(reduction)} | {_fmt(before_c)} | {_fmt(after_c)} | "
            f"{_fmt(result.get('dino_before'))} | {_fmt(result.get('dino_after'))} | "
            f"{segmentation.get('geoms_assigned', 0)} | {accepted} |")
    lines += ["", "E6 软目标：亮度误差 ≥50% 降幅从 3/5 提升到 ≥4/5；色差 5/5 维持；DINOv3 不下降。",
              "未达时如实记录，不改门槛。"]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
