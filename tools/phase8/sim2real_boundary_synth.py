#!/usr/bin/env python3
"""Phase 8 P6: synthetic-domain sim2real boundary dimensions (lighting/material/domain).

Synthetic-domain counterpart of ``tools/phase7/sim2real_boundary_eval.py``:
uses the RGB-only scene package + the run's estimated runtime cameras (no
sensor depth; the scale dimension is skipped and disclosed), renders the run
with the estimated cameras and computes:

* lighting  - per-scene median luminance rel diff (<=0.35) OR histogram
              intersection (>=0.60), identical locked thresholds;
* material  - CIELAB delta-E76 median <=10 and DINOv3 similarity drop <=0.02
              versus the in-domain reference ceiling (default: the full-arm
              render similarity of the baseline run, or self-render=1.0 when
              no baseline is given; disclosed);
* domain    - DINOv3 / SigLIP-2 mean-embedding cosine distance <=0.60.

    tools/run.sh python tools/phase8/sim2real_boundary_synth.py \
        --run-root /mnt/E/pixel2sim/runs_p8/p6_appearance \
        --out /mnt/E/pixel2sim/runs_p8/p6/boundary_synth.json
"""

from __future__ import annotations

import os
os.environ.setdefault("MUJOCO_GL", "egl")

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SCENES = [
    "robocasa_layout02_style01",
    "robocasa_layout03_style01",
    "robocasa_layout04_style03",
    "robocasa_layout05_style05",
    "robocasa_layout06_style01",
    "robocasa_layout07_style07",
    "robocasa_layout08_style01",
    "robocasa_layout09_style09",
    "robocasa_layout10_style01",
]
THRESHOLDS = {
    "lighting": {"rel_median_diff": 0.35, "hist_intersection": 0.60},
    "material": {"delta_e_median": 10.0, "dino_similarity_drop": 0.02},
    "domain": {"dino_cosine_distance": 0.60, "siglip2_cosine_distance": 0.60},
}


def _srgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    arr = np.clip(rgb / 255.0, 0.0, 1.0)
    linear = np.where(arr <= 0.04045, arr / 12.92,
                      ((arr + 0.055) / 1.055) ** 2.4)
    xyz = linear @ np.array([[0.4124564, 0.2126729, 0.0193339],
                             [0.3575761, 0.7151522, 0.1191920],
                             [0.1804375, 0.0721750, 0.9503041]])
    white = np.array([0.95047, 1.0, 1.08883])
    xyz = xyz / white
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16.0 / 116.0)
    lab = np.empty_like(f)
    lab[..., 0] = 116.0 * f[..., 1] - 16.0
    lab[..., 1] = 500.0 * (f[..., 0] - f[..., 1])
    lab[..., 2] = 200.0 * (f[..., 1] - f[..., 2])
    return lab


def _luminance(rgb: np.ndarray) -> np.ndarray:
    return 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]


def _hist_intersection(a: np.ndarray, b: np.ndarray, bins: int = 32) -> float:
    ha, _ = np.histogram(a, bins=bins, range=(0, 255), density=False)
    hb, _ = np.histogram(b, bins=bins, range=(0, 255), density=False)
    ha = ha.astype(float) / max(ha.sum(), 1)
    hb = hb.astype(float) / max(hb.sum(), 1)
    return float(np.minimum(ha, hb).sum())


def evaluate_scene(scene_id: str, run_dir: Path, *, scene_root: Path,
                   p2_root: Path, reference_ceiling: float | None = None
                   ) -> dict[str, Any]:
    from PIL import Image
    from p2s.metrics.similarity import encode_images, mean_matched_similarity
    from p2s.scene_loop.render import render_scene

    scene_dir = scene_root / scene_id
    cameras_path = p2_root / scene_id / "runtime_input" / "cameras.json"
    cameras = json.loads(cameras_path.read_text(encoding="utf-8"))
    view_names = [str(v["name"]) for v in cameras.get("views") or []]
    observed = {name: np.asarray(Image.open(scene_dir / "rgb" / f"{name}.png")
                                 .convert("RGB"), dtype=np.float32)
                for name in view_names}
    rendered = render_scene(run_dir, cameras_path, views=view_names,
                            modes=("rgb", "segmentation"))
    rgb = rendered.get("rgb") or {}
    seg = rendered.get("segmentation") or {}
    out_dir = run_dir / "_boundary_eval_renders"
    out_dir.mkdir(parents=True, exist_ok=True)
    per_view = []
    render_paths, ref_paths = [], []
    for name in view_names:
        if name not in rgb:
            continue
        real = observed[name]
        pred = np.asarray(rgb[name], dtype=np.float32)
        seg_map = seg.get(name)
        if seg_map is not None:
            mask = (seg_map[..., 0] if np.ndim(seg_map) == 3 else seg_map) > 0
            if mask.sum() < 0.01 * mask.size:
                mask = np.ones(real.shape[:2], dtype=bool)
        else:
            mask = np.ones(real.shape[:2], dtype=bool)
        lum_real = _luminance(real[mask])
        lum_pred = _luminance(pred[mask])
        med_real, med_pred = float(np.median(lum_real)), float(np.median(lum_pred))
        rel = abs(med_pred - med_real) / max(med_real, 1e-6)
        hist = _hist_intersection(lum_real, lum_pred)
        lab_real, lab_pred = _srgb_to_lab(real[mask]), _srgb_to_lab(pred[mask])
        delta_e = float(np.median(np.linalg.norm(lab_real - lab_pred, axis=-1)))
        per_view.append({"view": name, "rel_median_diff": rel,
                         "hist_intersection": hist, "delta_e_median": delta_e})
        render_path = out_dir / f"{name}.png"
        Image.fromarray(np.clip(pred, 0, 255).astype(np.uint8)).save(render_path)
        ref_path = out_dir / f"{name}_real.png"
        Image.fromarray(np.clip(real, 0, 255).astype(np.uint8)).save(ref_path)
        render_paths.append(str(render_path))
        ref_paths.append(str(ref_path))
    lighting_rel = float(np.median([row["rel_median_diff"] for row in per_view]))
    lighting_hist = float(np.median([row["hist_intersection"] for row in per_view]))
    delta_e_median = float(np.median([row["delta_e_median"] for row in per_view]))
    dinov3_sim = None
    dino_dist = None
    siglip_dist = None
    try:
        r = encode_images(render_paths, encoder="dinov3")
        o = encode_images(ref_paths, encoder="dinov3")
        dinov3_sim = mean_matched_similarity(r, o).get("mean")
        mr, mo = r.mean(axis=0), o.mean(axis=0)
        dino_dist = float(1.0 - np.dot(mr, mo) / max(
            np.linalg.norm(mr) * np.linalg.norm(mo), 1e-12))
    except Exception as exc:
        per_view.append({"error": f"dinov3: {exc}"})
    try:
        sr = encode_images(render_paths, encoder="siglip2")
        so = encode_images(ref_paths, encoder="siglip2")
        mr, mo = sr.mean(axis=0), so.mean(axis=0)
        siglip_dist = float(1.0 - np.dot(mr, mo) / max(
            np.linalg.norm(mr) * np.linalg.norm(mo), 1e-12))
    except Exception as exc:
        per_view.append({"error": f"siglip2: {exc}"})
    ceiling = 1.0 if reference_ceiling is None else float(reference_ceiling)
    drop = max(0.0, ceiling - float(dinov3_sim)) if dinov3_sim is not None else None
    lighting_pass = bool((lighting_rel <= 0.35) or (lighting_hist >= 0.60))
    material_pass = bool(delta_e_median <= 10.0 and drop is not None and drop <= 0.02)
    domain_pass = bool(dino_dist is not None and siglip_dist is not None
                       and dino_dist <= 0.60 and siglip_dist <= 0.60)
    return {
        "scene_id": scene_id,
        "run_dir": str(run_dir),
        "lighting": {"rel_median_diff": lighting_rel,
                     "hist_intersection": lighting_hist,
                     "passed": lighting_pass, "per_view": per_view},
        "material": {"delta_e_median": delta_e_median,
                     "dinov3_similarity": dinov3_sim,
                     "dinov3_similarity_reference": ceiling,
                     "dinov3_similarity_drop": drop,
                     "passed": material_pass},
        "domain": {"dinov3_cosine_distance": dino_dist,
                   "siglip2_cosine_distance": siglip_dist,
                   "passed": domain_pass},
    }


def aggregate(results: list[dict[str, Any]]) -> dict[str, Any]:
    def med(values):
        vals = [float(v) for v in values if v is not None]
        return float(np.median(vals)) if vals else None

    lighting_ok = all((item["lighting"]["passed"]) for item in results) and results
    material_ok = all((item["material"]["passed"]) for item in results) and results
    domain_ok = all((item["domain"]["passed"]) for item in results) and results
    return {
        "scenes": len(results),
        "lighting": {
            "value": med(item["lighting"]["rel_median_diff"] for item in results),
            "hist_intersection": med(item["lighting"]["hist_intersection"] for item in results),
            "threshold": 0.35, "threshold_hist_intersection": 0.60,
            "passed": bool(lighting_ok), "computable": bool(results),
            "rule": "per-scene rel median luminance diff <= 35% OR histogram intersection >= 0.60",
        },
        "material": {
            "value": med(item["material"]["delta_e_median"] for item in results),
            "dinov3_similarity": med(item["material"]["dinov3_similarity"] for item in results),
            "dinov3_similarity_drop": med(item["material"]["dinov3_similarity_drop"] for item in results),
            "threshold": 10.0, "threshold_dino_drop": 0.02,
            "passed": bool(material_ok), "computable": bool(results),
            "rule": "delta-E76 median <= 10 and DINOv3 similarity drop <= 0.02",
        },
        "domain": {
            "value": med(item["domain"]["dinov3_cosine_distance"] for item in results),
            "siglip2_cosine_distance": med(item["domain"]["siglip2_cosine_distance"] for item in results),
            "threshold": 0.60, "threshold_siglip2": 0.60,
            "passed": bool(domain_ok), "computable": bool(results),
            "rule": "scene-level mean-embedding cosine distance <= threshold (DINOv3 and SigLIP-2)",
        },
        "scale": {"computable": False,
                  "note": "synthetic RGB-only run has no sensor depth; scale dimension skipped and disclosed"},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-root", required=True)
    parser.add_argument("--scene-root", default="/mnt/E/pixel2sim/scenes_p8")
    parser.add_argument("--p2-root", default="/mnt/E/pixel2sim/runs_p8/p2")
    parser.add_argument("--scenes", default=None)
    parser.add_argument("--reference-run-root", default=None,
                        help="optional baseline run root for per-scene DINO ceiling")
    parser.add_argument("--out", default="/mnt/E/pixel2sim/runs_p8/p6/boundary_synth.json")
    args = parser.parse_args(argv)
    scenes = args.scenes.split(",") if args.scenes else SCENES
    results = []
    for scene_id in scenes:
        run_dir = Path(args.run_root) / scene_id
        if not (run_dir / "scene" / "scene.xml").exists():
            results.append({"scene_id": scene_id, "errors": ["missing scene.xml"]})
            continue
        ceiling = None
        if args.reference_run_root:
            ref_run = Path(args.reference_run_root) / scene_id
            if (ref_run / "scene" / "scene.xml").exists():
                ref_eval = evaluate_scene(scene_id, ref_run,
                                          scene_root=Path(args.scene_root),
                                          p2_root=Path(args.p2_root))
                ceiling = ref_eval["material"]["dinov3_similarity"]
        try:
            results.append(evaluate_scene(scene_id, run_dir,
                                          scene_root=Path(args.scene_root),
                                          p2_root=Path(args.p2_root),
                                          reference_ceiling=ceiling))
        except Exception as exc:
            results.append({"scene_id": scene_id,
                            "errors": [f"{type(exc).__name__}: {exc}"]})
        print(f"[boundary-synth] {scene_id} done", flush=True)
    payload = {
        "run_root": args.run_root,
        "thresholds": THRESHOLDS,
        "scenes": results,
        "dimensions": aggregate([r for r in results if "lighting" in r]),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(json.dumps(payload["dimensions"], indent=2, ensure_ascii=False))
    print(f"WROTE {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
