#!/usr/bin/env python3
"""Phase 4 P6/D7: appearance fitting on the five scenes (paper A.2.4 simplified).

For each scene: render the delivered reconstruction, fit lights above the
observed floor footprint so the median luminance matches the photographs, then
scale material base colours when at least three views agree (log-brightness
spread <= 0.35, scale clamped to 0.2-5x), and refit the lights.  Reports
brightness/colour error and DINOv3 similarity before/after.

    tools/run.sh python tools/phase4/appearance_eval.py \
        --out /mnt/E/pixel2sim/runs_p4/appearance \
        --doc docs/phase4/appearance.md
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
VIEWS = ["orbit00", "orbit04", "orbit08", "orbit12"]


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def _scratch(run_dir: Path, out_root: Path) -> Path:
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


def _object_mask(render: dict[str, Any], view: str) -> Any:
    import mujoco
    import numpy as np

    from p2s.scene_loop.render import object_pixel_maps

    segmentation = (render.get("segmentation") or {}).get(view)
    if segmentation is None:
        return None
    # The model is rebuilt from the scratch XML; geom ids are stable enough
    # for a pixel-union mask.
    maps = render.get("_masks") or {}
    if view in maps:
        mask = np.zeros(segmentation.shape[:2], dtype=bool)
        for value in maps[view].values():
            mask |= value
        return mask
    return None


def _masks_from_model(scratch: Path, render: dict[str, Any]) -> dict[str, Any]:
    import mujoco
    import numpy as np

    from p2s.scene_loop.render import object_pixel_maps

    model = mujoco.MjModel.from_xml_path(str(scratch / "scene" / "scene.xml"))
    out = {}
    for view, segmentation in (render.get("segmentation") or {}).items():
        objects = object_pixel_maps(model, segmentation)["objects"]
        mask = np.zeros(segmentation.shape[:2], dtype=bool)
        for value in objects.values():
            mask |= value
        out[view] = mask
    return out


def _geom_materials(scratch: Path) -> dict[int, str]:
    import mujoco

    model = mujoco.MjModel.from_xml_path(str(scratch / "scene" / "scene.xml"))
    out = {}
    for geom_id in range(model.ngeom):
        if int(model.geom_contype[geom_id]) != 0 or int(model.geom_conaffinity[geom_id]) != 0:
            continue
        matid = int(model.geom_matid[geom_id])
        if matid < 0:
            out[geom_id] = "__default__"
        else:
            out[geom_id] = mujoco.mj_id2name(
                model, mujoco.mjtObj.mjOBJ_MATERIAL, matid) or f"mat{matid}"
    return out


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


def _material_ratio_views(scratch: Path, render: dict[str, Any],
                          observed: dict[str, Any]) -> dict[str, Any]:
    import numpy as np

    from p2s.appearance.fit import median_color

    segmentation = render.get("segmentation") or {}
    rgb = render.get("rgb") or {}
    materials = _geom_materials(scratch)
    per_view: dict[str, dict[str, list[float]]] = {}
    for view, seg in segmentation.items():
        if view not in rgb or view not in observed:
            continue
        geom_ids = seg[..., 0] if seg.ndim == 3 else seg
        for geom_id, material in materials.items():
            mask = geom_ids == geom_id
            if int(mask.sum()) < 50:
                continue
            rendered_color = np.asarray(median_color(rgb[view], mask))
            observed_color = np.asarray(median_color(observed[view], mask))
            ratio = observed_color / np.clip(rendered_color, 1.0, None)
            per_view.setdefault(view, {})[material] = [
                float(v) for v in ratio]
    return per_view


def evaluate_scene(scene: str, run_dir: Path, out_root: Path) -> dict[str, Any]:
    import numpy as np

    from p2s.appearance.fit import (add_area_lights, apply_material_scales,
                                    brightness_error, color_error,
                                    fit_light_intensity, material_scales,
                                    scale_light_intensity)
    from p2s.metrics.similarity import (encode_images, encoder_notes,
                                        mean_matched_similarity)
    from p2s.scene_loop.render import render_scene

    cameras = SCENE_ROOT / scene / "cameras.json"
    scratch = _scratch(run_dir, out_root)
    scene_xml = scratch / "scene" / "scene.xml"
    observed = _observed(scene)
    result: dict[str, Any] = {"scene_id": scene, "scratch": str(scratch),
                              "error": None, "views": VIEWS}
    try:
        baseline = render_scene(scratch, cameras, views=VIEWS,
                                modes=("rgb", "segmentation"))
        masks = _masks_from_model(scratch, baseline)
        result["brightness_before"] = brightness_error(
            observed, baseline.get("rgb") or {}, masks)
        result["color_before"] = color_error(observed, baseline.get("rgb") or {},
                                             masks)
        # Floor footprint: the room area spanned by the observation cameras.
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
        _disable_headlight(scene_xml)
        add_area_lights(scene_xml, footprint, height_m=2.6, columns=3, rows=2)

        def render_with(intensity: float) -> dict[str, Any]:
            scale_light_intensity(scene_xml, intensity)
            rendered = render_scene(scratch, cameras, views=VIEWS,
                                    modes=("rgb", "segmentation"),)
            return rendered.get("rgb") or {}

        light_fit = fit_light_intensity(render_with, observed, masks,
                                        iterations=7)
        result["light"] = {"intensity": light_fit["intensity"],
                           "error": light_fit["error"],
                           "history": light_fit["history"]}
        scale_light_intensity(scene_xml, light_fit["intensity"])
        material_render = render_scene(scratch, cameras, views=VIEWS,
                                       modes=("rgb", "segmentation"))
        ratios = _material_ratio_views(scratch, material_render, observed)
        scales = material_scales(ratios)
        result["materials"] = scales
        if scales["accepted"]:
            apply_material_scales(scene_xml, scales["accepted"])
            refit = fit_light_intensity(render_with, observed, masks,
                                        iterations=5,
                                        initial=light_fit["intensity"])
            result["light_refit"] = {"intensity": refit["intensity"],
                                     "error": refit["error"]}
            scale_light_intensity(scene_xml, refit["intensity"])
        final = render_scene(scratch, cameras, views=VIEWS,
                             modes=("rgb", "segmentation"))
        final_masks = _masks_from_model(scratch, final)
        result["brightness_after"] = brightness_error(
            observed, final.get("rgb") or {}, final_masks)
        result["color_after"] = color_error(observed, final.get("rgb") or {},
                                            final_masks)
        try:
            reference_paths = [str(SCENE_ROOT / scene / "rgb" / f"{view}.png")
                               for view in VIEWS
                               if (SCENE_ROOT / scene / "rgb" / f"{view}.png").exists()]
            before_paths = _save_rgb(baseline.get("rgb") or {}, out_root / "renders" / scene / "before")
            after_paths = _save_rgb(final.get("rgb") or {}, out_root / "renders" / scene / "after")
            if reference_paths and len(reference_paths) == len(before_paths):
                ref = encode_images(reference_paths, encoder="dinov3")
                before = encode_images(before_paths, encoder="dinov3")
                after = encode_images(after_paths, encoder="dinov3")
                result["dino_before"] = mean_matched_similarity(before, ref)["mean"]
                result["dino_after"] = mean_matched_similarity(after, ref)["mean"]
        except Exception as exc:
            result["similarity_note"] = f"{type(exc).__name__}: {exc}"
        result["encoder_notes"] = encoder_notes("dinov3")
        shutil.copy2(scene_xml, out_root / scene / "appearance.xml")
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result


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
    parser.add_argument("--out", default=str(DATA_ROOT / "runs_p4" / "appearance"))
    parser.add_argument("--doc", default=str(ROOT / "docs" / "phase4" / "appearance.md"))
    parser.add_argument("--only", default=None)
    args = parser.parse_args(argv)
    out_root = Path(args.out)
    results = []
    for scene, run_dir in SCENES:
        if args.only and args.only not in scene:
            continue
        print(f"[appearance] {scene}: fitting", flush=True)
        result = evaluate_scene(scene, run_dir, out_root)
        results.append(result)
        print(f"[appearance] {scene}: before={result.get('brightness_before')} "
              f"after={result.get('brightness_after')} err={result.get('error')}",
              flush=True)
    payload = {"schema_version": 1, "scenes": results}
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
    lines = ["# Phase 4 P6 · 外观拟合（D7）", "",
             "口径：灯光为观测地面足迹上方的点光近似（论文 A.2.4 简化版）；",
             "材质基色按「照片中位色 / 渲染中位色」缩放，仅多视角一致（≥3 视角、",
             "对数亮度散布 ≤0.35）时生效，幅度限 0.2–5 倍；随后重拟合灯光。",
             "亮度/色差为物体像素上的中位误差；DINOv3 为 4 视角匈牙利匹配余弦均值。",
             "",
             "| scene | 亮度误差 前 | 后 | 降幅 | 色差 前 | 后 | DINOv3 前 | 后 | 采纳材质 |",
             "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for result in results:
        before = result.get("brightness_before")
        after = result.get("brightness_after")
        reduction = (None if before in (None, 0) or after is None
                     else 1.0 - float(after) / float(before))
        accepted = len((result.get("materials") or {}).get("accepted") or {})
        lines.append(
            f"| {result['scene_id']} | {_fmt(before)} | {_fmt(after)} | "
            f"{_fmt(reduction)} | {_fmt(result.get('color_before'))} | "
            f"{_fmt(result.get('color_after'))} | "
            f"{_fmt(result.get('dino_before'))} | {_fmt(result.get('dino_after'))} | "
            f"{accepted} |")
    lines += ["", "D7 的「亮度/色差下降 ≥50%」是软目标，未达时如实记录，不改门槛。",
              "SigLIP-2/Uni3D 不可用，DINOv3 为必做指标；替代口径与 D6 表一致。"]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
