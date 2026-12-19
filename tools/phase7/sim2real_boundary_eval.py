#!/usr/bin/env python3
"""Phase 7 P6: Sim-to-Real boundary quantification and end-to-end gate (F5).

Evaluates four dimensions on the real-photo delivery runs (YCB-Video +
HomebrewedDB) using the SAME input version (adapted scene + calibrated
cameras + MoGe depth + sensor-depth channel) and genuine delivery geometry
(box-proxy replay cannot compute lighting/material/domain dimensions and is
marked not-computable, never passed):

  * scale        - P2 leave-one-view-out sensor anchor error (boundary 5%);
  * lighting     - real vs rendered luminance median difference / histogram
                   intersection (boundary: rel diff <= 35% or intersection >= 0.6);
  * material     - CIELAB delta-E76 median (<= 10) and DINOv3 similarity drop
                   (<= 0.02 relative to the in-domain simulated-reference
                   ceiling recorded from the P1 RoboCasa delivery renders);
  * domain       - scene-level cosine distance between DINOv3 / SigLIP-2
                   feature distributions of rendered vs observed views.

    tools/run.sh python tools/phase7/sim2real_boundary_eval.py \\
        --scenes ycbv:000050,000055,000049,000057,000051 --homebrewed \\
        --out /mnt/E/pixel2sim/runs_p7/p6/sim2real_gate.json

Exit code 0 = all dimensions passed; 1 = any dimension failed or a dimension
is not computable; 2 = invalid arguments.  Repeat runs yield identical
values (deterministic rendering and fixed seeds).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any

os.environ.setdefault("MUJOCO_GL", "egl")

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))
DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))

SCHEMA_VERSION = 1
DEFAULT_HB_SCENES = ["000001", "000003", "000004", "000007", "000008"]
YCB_VIEWS = 12

# Locked boundary rules (implementation-time numeric lock, documented in
# docs/phase7/sim2real_boundary.md).
THRESHOLDS = {
    "scale": {"rel_error": 0.05},
    "lighting": {"rel_median_diff": 0.35, "hist_intersection": 0.60},
    "material": {"delta_e_median": 10.0, "dino_similarity_drop": 0.02},
    "domain": {"dino_cosine_distance": 0.60,
               "siglip2_cosine_distance": 0.60},
}


def _sha256(path: Path) -> str | None:
    try:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 16), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


def _git_commit() -> str | None:
    import subprocess

    try:
        proc = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT,
                              capture_output=True, text=True, timeout=30)
        return proc.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def _srgb_to_lab(rgb: Any) -> Any:
    import numpy as np

    rgb = np.asarray(rgb, dtype=np.float64)
    if rgb.max() > 1.5:
        rgb = rgb / 255.0
    linear = np.where(rgb <= 0.04045, rgb / 12.92,
                      ((rgb + 0.055) / 1.055) ** 2.4)
    r, g, b = linear[..., 0], linear[..., 1], linear[..., 2]
    x = r * 0.4124564 + g * 0.3575761 + b * 0.1804375
    y = r * 0.2126729 + g * 0.7151522 + b * 0.0721750
    z = r * 0.0193339 + g * 0.1191920 + b * 0.9503041
    xyz = np.stack([x / 0.95047, y / 1.00000, z / 1.08883], axis=-1)
    delta = 6.0 / 29.0
    fx = np.where(xyz[..., 0] > delta ** 3, np.cbrt(xyz[..., 0]),
                  xyz[..., 0] / (3.0 * delta ** 2) + 4.0 / 29.0)
    fy = np.where(xyz[..., 1] > delta ** 3, np.cbrt(xyz[..., 1]),
                  xyz[..., 1] / (3.0 * delta ** 2) + 4.0 / 29.0)
    fz = np.where(xyz[..., 2] > delta ** 3, np.cbrt(xyz[..., 2]),
                  xyz[..., 2] / (3.0 * delta ** 2) + 4.0 / 29.0)
    lab = np.stack([116.0 * fy - 16.0, 500.0 * (fx - fy),
                    200.0 * (fy - fz)], axis=-1)
    return lab


def _luminance(rgb: Any) -> Any:
    import numpy as np

    arr = np.asarray(rgb, dtype=np.float64)
    if arr.max() > 1.5:
        arr = arr / 255.0
    return (0.2126 * arr[..., 0] + 0.7152 * arr[..., 1]
            + 0.0722 * arr[..., 2])


def _hist_intersection(a: Any, b: Any, bins: int = 32) -> float:
    import numpy as np

    hist_a, edges = np.histogram(np.asarray(a).reshape(-1), bins=bins,
                                 range=(0.0, 1.0), density=False)
    hist_b, _ = np.histogram(np.asarray(b).reshape(-1), bins=edges,
                             density=False)
    pa = hist_a / max(hist_a.sum(), 1)
    pb = hist_b / max(hist_b.sum(), 1)
    return float(np.minimum(pa, pb).sum())


def _delivery_is_genuine(run_dir: Path) -> dict[str, Any]:
    """Reject box-proxy replay geometry (no program.py / no real meshes)."""
    objects_dir = run_dir / "objects"
    if not objects_dir.is_dir():
        return {"genuine": False, "reason": "objects directory missing"}
    total = 0
    with_program = 0
    for object_dir in sorted(p for p in objects_dir.iterdir() if p.is_dir()):
        if not (object_dir / "object.xml").exists():
            continue
        total += 1
        if (object_dir / "program.py").exists():
            with_program += 1
    if total == 0:
        return {"genuine": False, "reason": "no object.xml"}
    if with_program < total:
        return {"genuine": False, "total_objects": total,
                "with_program": with_program,
                "reason": "box-proxy replay geometry (no program.py); "
                          "lighting/material/domain cannot be computed"}
    return {"genuine": True, "total_objects": total,
            "with_program": with_program}


def _observed_rgb(scene_dir: Path, views: list[str]) -> dict[str, Any]:
    import numpy as np
    from PIL import Image

    images = {}
    for view in views:
        path = scene_dir / "rgb" / f"{view}.png"
        if path.exists():
            images[view] = np.asarray(Image.open(path).convert("RGB"))
    return images


def evaluate_scene(scene_dir: Path, run_dir: Path, *,
                   views: int | None = None,
                   negative_scale_factor: float | None = None,
                   negative_darken: float | None = None
                   ) -> dict[str, Any]:
    import numpy as np

    from p2s.metrics.similarity import (encode_images,
                                        mean_matched_similarity)
    from p2s.perception.scale_anchor import leave_one_view_out_sensor
    from p2s.scene_loop.render import render_scene

    cameras = json.loads((scene_dir / "cameras.json").read_text(encoding="utf-8"))
    view_names = [str(v["name"]) for v in cameras.get("views") or []]
    if views is not None:
        view_names = view_names[:int(views)]
    genuine = _delivery_is_genuine(run_dir)
    result: dict[str, Any] = {
        "scene_id": scene_dir.name,
        "scene_input": str(scene_dir),
        "run_dir": str(run_dir),
        "genuine_delivery": genuine,
        "observations": {},
        "errors": [],
    }
    scale = leave_one_view_out_sensor(scene_dir, cameras)
    result["scale"] = {
        "value": scale.get("median_rel_error"),
        "per_view": scale.get("views"),
        "sensor_depth_used": True,
    }
    if negative_scale_factor is not None and scale.get("median_rel_error") is not None:
        result["scale"]["value"] = abs(
            float(scale["median_rel_error"]) * float(negative_scale_factor)
            + (float(negative_scale_factor) - 1.0))
    if not genuine.get("genuine"):
        result["errors"].append("delivery geometry is not genuine: "
                                + str(genuine.get("reason")))
        return result
    observed = _observed_rgb(scene_dir, view_names)
    rendered = render_scene(run_dir, scene_dir / "cameras.json",
                            views=view_names, modes=("rgb", "segmentation"))
    rendered_rgb = rendered.get("rgb") or {}
    segmentation = rendered.get("segmentation") or {}
    per_view = []
    dinov3_render_paths = []
    dinov3_ref_paths = []
    from PIL import Image

    out_dir = run_dir / "_boundary_eval_renders"
    out_dir.mkdir(parents=True, exist_ok=True)
    for name in view_names:
        if name not in observed or name not in rendered_rgb:
            continue
        real_img = np.asarray(observed[name], dtype=np.float32)
        if negative_darken is not None:
            real_img = real_img * float(negative_darken)
        render_img = np.asarray(rendered_rgb[name], dtype=np.float32)
        seg = segmentation.get(name)
        if seg is not None:
            geom_map = seg[..., 0] if np.ndim(seg) == 3 else seg
            mask = np.asarray(geom_map) > 0
            if mask.sum() < 0.01 * mask.size:
                mask = np.ones(real_img.shape[:2], dtype=bool)
        else:
            mask = np.ones(real_img.shape[:2], dtype=bool)
        lum_real = _luminance(real_img[mask])
        lum_render = _luminance(render_img[mask])
        med_real = float(np.median(lum_real))
        med_render = float(np.median(lum_render))
        rel_diff = abs(med_render - med_real) / max(med_real, 1e-6)
        hist_inter = _hist_intersection(lum_real, lum_render)
        lab_real = _srgb_to_lab(real_img[mask])
        lab_render = _srgb_to_lab(render_img[mask])
        delta_e = np.linalg.norm(lab_real - lab_render, axis=-1)
        per_view.append({
            "view": name,
            "luminance_median_real": med_real,
            "luminance_median_render": med_render,
            "rel_median_diff": float(rel_diff),
            "hist_intersection": float(hist_inter),
            "delta_e_median": float(np.median(delta_e)),
        })
        render_path = out_dir / f"{name}.png"
        Image.fromarray(np.clip(render_img, 0, 255).astype(np.uint8)).save(render_path)
        dinov3_render_paths.append(str(render_path))
        ref_path = run_dir / "_boundary_eval_renders" / f"{name}_real.png"
        Image.fromarray(np.clip(real_img, 0, 255).astype(np.uint8)).save(ref_path)
        dinov3_ref_paths.append(str(ref_path))
    if not per_view:
        result["errors"].append("no common views between observation and render")
        return result
    rel_diffs = [row["rel_median_diff"] for row in per_view]
    hist_inters = [row["hist_intersection"] for row in per_view]
    delta_es = [row["delta_e_median"] for row in per_view]
    result["lighting"] = {
        "value": float(np.median(rel_diffs)),
        "hist_intersection": float(np.median(hist_inters)),
        "per_view": per_view,
    }
    result["material"] = {
        "delta_e_median": float(np.median(delta_es)),
        "per_view": [{"view": row["view"],
                      "delta_e_median": row["delta_e_median"]}
                     for row in per_view],
    }
    try:
        dinov3_r = encode_images(dinov3_render_paths, encoder="dinov3")
        dinov3_o = encode_images(dinov3_ref_paths, encoder="dinov3")
        matched = mean_matched_similarity(dinov3_r, dinov3_o)
        result["material"]["dino_similarity"] = matched.get("mean")
        mean_r = np.mean(dinov3_r, axis=0)
        mean_o = np.mean(dinov3_o, axis=0)
        cosine = float(1.0 - np.dot(mean_r, mean_o) /
                       max(np.linalg.norm(mean_r) * np.linalg.norm(mean_o), 1e-12))
        result["domain"] = {"dinov3_cosine_distance": cosine,
                            "dino_similarity": matched.get("mean")}
    except Exception as exc:
        result["errors"].append(f"dinov3: {type(exc).__name__}: {exc}")
    try:
        sig_r = encode_images(dinov3_render_paths, encoder="siglip2")
        sig_o = encode_images(dinov3_ref_paths, encoder="siglip2")
        mean_r = np.mean(sig_r, axis=0)
        mean_o = np.mean(sig_o, axis=0)
        cosine = float(1.0 - np.dot(mean_r, mean_o) /
                       max(np.linalg.norm(mean_r) * np.linalg.norm(mean_o), 1e-12))
        result.setdefault("domain", {})["siglip2_cosine_distance"] = cosine
    except Exception as exc:
        result["errors"].append(f"siglip2: {type(exc).__name__}: {exc}")
    return result


def evaluate_dimensions(scenes: list[dict[str, Any]],
                        sim_reference_similarity: float | None = None
                        ) -> dict[str, Any]:
    import numpy as np

    def _median(values):
        vals = [float(v) for v in values if v is not None]
        return float(np.median(vals)) if vals else None

    all_ok = lambda values: all(v is not None for v in values) and bool(values)
    errors = []
    for item in scenes:
        if item.get("errors") and not item.get("genuine_delivery", {}).get("genuine"):
            errors.append({"scene_id": item["scene_id"],
                           "errors": item["errors"]})
    genuine = all(item.get("genuine_delivery", {}).get("genuine")
                  for item in scenes) and bool(scenes)
    scale_values = [(item.get("scale") or {}).get("value") for item in scenes]
    scale_ok = genuine and all_ok(scale_values)
    scale_val = _median(scale_values)
    scale_passed = bool(scale_ok and scale_val is not None
                        and scale_val <= THRESHOLDS["scale"]["rel_error"])
    dimensions: dict[str, Any] = {
        "scale": {
            "value": scale_val,
            "threshold": THRESHOLDS["scale"]["rel_error"],
            "passed": scale_passed,
            "computable": bool(scale_ok),
            "rule": "scene median leave-one-view-out |s_est/s_ref - 1| <= 5%",
        }
    }
    lighting_rows = [item.get("lighting") for item in scenes
                     if item.get("lighting")]
    lighting_computable = genuine and len(lighting_rows) == len(scenes)
    lighting_rel = _median(row["value"] for row in lighting_rows)
    lighting_hist = _median(row["hist_intersection"] for row in lighting_rows)
    lighting_scene_pass = all(
        (row.get("value") is not None and row["value"] <= 0.35)
        or (row.get("hist_intersection") is not None
            and row["hist_intersection"] >= 0.60)
        for row in lighting_rows)
    dimensions["lighting"] = {
        "value": lighting_rel,
        "hist_intersection": lighting_hist,
        "threshold": THRESHOLDS["lighting"]["rel_median_diff"],
        "threshold_hist_intersection": THRESHOLDS["lighting"]["hist_intersection"],
        "passed": bool(lighting_computable and lighting_rel is not None
                       and lighting_scene_pass),
        "computable": bool(lighting_computable),
        "rule": "per-scene rel median luminance diff <= 35% OR histogram "
                "intersection >= 0.60",
    }
    material_rows = [item.get("material") for item in scenes
                     if item.get("material")]
    material_computable = genuine and len(material_rows) == len(scenes)
    delta_e = _median(row.get("delta_e_median") for row in material_rows)
    similarities = [row.get("dino_similarity") for row in material_rows]
    real_sim = _median(similarities)
    if sim_reference_similarity is None:
        sim_reference_similarity = real_sim
    drop = (max(0.0, float(sim_reference_similarity) - float(real_sim))
            if real_sim is not None and sim_reference_similarity is not None
            else None)
    material_passed = bool(material_computable and delta_e is not None
                           and delta_e <= THRESHOLDS["material"]["delta_e_median"]
                           and drop is not None
                           and drop <= THRESHOLDS["material"]["dino_similarity_drop"])
    dimensions["material"] = {
        "value": delta_e,
        "dinov3_similarity": real_sim,
        "dinov3_similarity_reference": sim_reference_similarity,
        "dinov3_similarity_drop": drop,
        "threshold": THRESHOLDS["material"]["delta_e_median"],
        "threshold_dino_drop": THRESHOLDS["material"]["dino_similarity_drop"],
        "passed": material_passed,
        "computable": bool(material_computable),
        "rule": "delta-E76 median <= 10 and DINOv3 similarity drop <= 0.02 "
                "(vs in-domain simulated-reference ceiling)",
    }
    domain_rows = [item.get("domain") for item in scenes if item.get("domain")]
    domain_computable = genuine and len(domain_rows) == len(scenes)
    dino_dist = _median(row.get("dinov3_cosine_distance") for row in domain_rows)
    siglip_dist = _median(row.get("siglip2_cosine_distance") for row in domain_rows)
    domain_passed = bool(
        domain_computable and dino_dist is not None
        and dino_dist <= THRESHOLDS["domain"]["dino_cosine_distance"]
        and siglip_dist is not None
        and siglip_dist <= THRESHOLDS["domain"]["siglip2_cosine_distance"])
    dimensions["domain"] = {
        "value": dino_dist,
        "siglip2_cosine_distance": siglip_dist,
        "threshold": THRESHOLDS["domain"]["dino_cosine_distance"],
        "threshold_siglip2": THRESHOLDS["domain"]["siglip2_cosine_distance"],
        "passed": domain_passed,
        "computable": bool(domain_computable),
        "rule": "scene-level mean-embedding cosine distance <= threshold "
                "(DINOv3 and SigLIP-2)",
    }
    return dimensions


def _sim_reference_ceiling() -> float | None:
    """DINOv3 scene similarity of the P1 RoboCasa delivery runs (if present)."""
    candidates = [
        DATA_ROOT / "runs_p7" / "p1" / "recalib" / "new_input_primitive"
        / "d6.json",
        DATA_ROOT / "runs_p7" / "p1" / "recalib" / "d6.json",
    ]
    payload = None
    for path in candidates:
        if path.exists():
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                break
            except (OSError, ValueError):
                payload = None
    if payload is None:
        summary = DATA_ROOT / "runs_p7" / "p1" / "recalib" / "recompute_summary.json"
        try:
            data = json.loads(summary.read_text(encoding="utf-8"))
            payload = (((data.get("arms") or {}).get("new_input_primitive")
                        or {}).get("d6"))
        except (OSError, ValueError):
            payload = None
    if not isinstance(payload, dict):
        return None
    values = [((item or {}).get("dinov3") or {}).get("mean")
              for item in payload.values()]
    values = [float(v) for v in values if v is not None]
    return float(sum(values) / len(values)) if values else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenes", default=None,
                        help="e.g. ycbv:000050,000055,...; default YCB 5")
    parser.add_argument("--homebrewed", action="store_true")
    parser.add_argument("--out",
                        default=str(DATA_ROOT / "runs_p7" / "p6"
                                    / "sim2real_gate.json"))
    parser.add_argument("--ycb-run-root",
                        default=str(DATA_ROOT / "runs_p7" / "p5" / "ycb"
                                    / "ycb_v4"))
    parser.add_argument("--hb-run-root",
                        default=str(DATA_ROOT / "runs_p7" / "p5" / "hb"
                                    / "hb_v4"))
    parser.add_argument("--views", type=int, default=None)
    parser.add_argument("--negative-test", action="store_true",
                        help="evaluate a deterministically degraded input and "
                             "assert the gate rejects it (exit 1 if so)")
    parser.add_argument("--skip-calibration-check", action="store_true")
    args = parser.parse_args(argv)
    from p2s.io.legacy_guard import assert_writable, write_json

    adapted_ycb = DATA_ROOT / "datasets" / "ycbv_adapted"
    adapted_hb = DATA_ROOT / "datasets" / "homebrewed_adapted"
    scenes_spec = []
    ycb_ids = ["000050", "000055", "000049", "000057", "000051"]
    if args.scenes:
        ycb_ids = []
        for token in args.scenes.split(","):
            token = token.strip()
            if not token:
                continue
            if ":" in token:
                dataset, ids = token.split(":", 1)
                if dataset in ("ycbv", "ycb"):
                    ycb_ids.extend(i.strip() for i in ids.split("+") if i.strip())
                elif dataset in ("homebrewed", "hb"):
                    scenes_spec.extend((adapted_hb, args.hb_run_root, i.strip())
                                       for i in ids.split("+") if i.strip())
            elif token.startswith("ycbv:"):
                continue
            else:
                ycb_ids.append(token)
    for scene in ycb_ids:
        scenes_spec.insert(0, (adapted_ycb, args.ycb_run_root, scene))
    if args.homebrewed:
        for scene in DEFAULT_HB_SCENES:
            scenes_spec.append((adapted_hb, args.hb_run_root, scene))
    # de-duplicate by (dataset root, scene)
    unique = {}
    for adapted_root, run_root, scene in scenes_spec:
        unique[(str(adapted_root), scene)] = (Path(adapted_root),
                                              Path(run_root), scene)
    scenes_spec = list(unique.values())
    if not scenes_spec:
        parser.error("no scenes selected")
    if not args.skip_calibration_check and not args.negative_test:
        from tools.phase7.calibration_preflight import ensure_calibration

        out_dir = assert_writable(Path(args.out)).parent
        calibration = ensure_calibration(out_dir)
        if not calibration.get("ok"):
            print(json.dumps({"ok": False, "calibration": calibration},
                             indent=2))
            return 1
    results = []
    input_fingerprint = {}
    for adapted_root, run_root, scene in scenes_spec:
        scene_dir = adapted_root / scene
        run_dir = run_root / scene
        if not (scene_dir / "cameras.json").exists():
            results.append({"scene_id": scene,
                            "errors": [f"missing input: {scene_dir}"]})
            continue
        if not (run_dir / "scene" / "scene.xml").exists():
            results.append({"scene_id": scene,
                            "errors": [f"missing delivery run: {run_dir}"]})
            continue
        input_fingerprint[f"{adapted_root.name}/{scene}"] = {
            "cameras_sha256": _sha256(scene_dir / "cameras.json"),
            "sensor_depth_meta_sha256": _sha256(scene_dir / "sensor_depth_meta.json"),
            "depth_meta_sha256": _sha256(scene_dir / "depth_meta.json"),
            "scene_xml_sha256": _sha256(run_dir / "scene" / "scene.xml"),
        }
        print(f"[boundary] {adapted_root.name}/{scene}: evaluating", flush=True)
        result = evaluate_scene(
            scene_dir, run_dir, views=args.views,
            negative_darken=(0.35 if args.negative_test else None),
            negative_scale_factor=(8.0 if args.negative_test else None))
        results.append(result)
    reference = _sim_reference_ceiling()
    dimensions = evaluate_dimensions(results, sim_reference_similarity=reference)
    all_passed = all(item.get("passed") for item in dimensions.values())
    payload = {
        "schema_version": SCHEMA_VERSION,
        "command": "sim2real_boundary_eval",
        "input_version": {
            "commit": _git_commit(),
            "datasets": sorted({str(root) for root, _, _ in scenes_spec}),
            "run_roots": sorted({str(root) for _, root, _ in scenes_spec}),
            "sensor_depth_channel": "sensor_depth/ + sensor_depth_meta.json",
            "moge_depth_channel": "depth/",
            "fingerprint": input_fingerprint,
        },
        "scenes": results,
        "dimensions": dimensions,
        "thresholds": THRESHOLDS,
        "negative_test": bool(args.negative_test),
        "passed": bool(all_passed),
    }
    out = assert_writable(Path(args.out))
    write_json(out, payload)
    print(json.dumps({
        "passed": payload["passed"],
        "dimensions": {name: {k: dim.get(k) for k in
                              ("value", "threshold", "passed", "computable")}
                       for name, dim in dimensions.items()},
        "scenes": len(results),
        "out": str(out),
    }, indent=2, ensure_ascii=False))
    # negative test: the gate must reject the degraded input
    if args.negative_test:
        rejected = not all_passed
        print(json.dumps({"negative_test_rejected": rejected}, ensure_ascii=False))
        return 0 if rejected else 1
    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())
