#!/usr/bin/env python3
"""Phase 9 P4: fit parametric appearance + evaluate clean F4 metrics.

For each scene:
  1. ``p2s.appearance.fit_materials.fit_run`` on the source run (default the
     Phase 9 P1 single-pass+recheck runs) -> ``runs_p9/p4/<scene>``
     (per-geom base colours + lighting; no observation-baked textures);
  2. clean paper-metric eval (Scene DINOv3 16 fixed pairs, Closed, ...);
  3. synthetic-domain lighting/material/domain boundary metrics;
  4. MLLM clean score (gpt-6-luna, soft target only);
  5. clean-render audit (geometry + texture double check).

    tools/run.sh python tools/phase9/run_appearance_all.py --workers 1
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any

import yaml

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


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                               default=float) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src-root", default="/mnt/E/pixel2sim/runs_p9/p1")
    parser.add_argument("--out-root", default="/mnt/E/pixel2sim/runs_p9/p4")
    parser.add_argument("--scene-root", default="/mnt/E/pixel2sim/scenes_p8")
    parser.add_argument("--p2-root", default="/mnt/E/pixel2sim/runs_p8/p2")
    parser.add_argument("--scenes", default=None)
    parser.add_argument("--skip-mllm", action="store_true")
    parser.add_argument("--mllm-repeats", type=int, default=1)
    args = parser.parse_args(argv)

    from p2s.appearance.fit_materials import fit_run
    from p2s.metrics.mllm_score import judge_scene
    from tools.phase8.gap_closure_eval import evaluate_run
    from tools.phase8.sim2real_boundary_synth import evaluate_scene as boundary_eval
    from tools.phase9.clean_render_audit import audit_root

    scenes = args.scenes.split(",") if args.scenes else list(SCENES)
    src_root = Path(args.src_root)
    out_root = Path(args.out_root)
    scene_root = Path(args.scene_root)
    p2_root = Path(args.p2_root)
    rows = []
    for scene in scenes:
        src = src_root / scene
        out = out_root / scene
        if not (src / "scene" / "scene.xml").exists():
            rows.append({"scene_id": scene, "errors": ["missing source scene.xml"]})
            print(f"[p4] {scene}: missing source", flush=True)
            continue
        cameras = p2_root / scene / "runtime_input" / "cameras.json"
        started = time.monotonic()
        try:
            params = fit_run(src, cameras, scene_root / scene, out)
            metrics = evaluate_run(
                out, scene_id=scene, scene_dir=scene_root / scene,
                p2_dir=p2_root / scene, gt_dir=scene_root / "_gt" / scene,
                arm="p4_clean", state_mode="rest",
                out=out / "evaluation" / "metrics_p4_clean.json")
            boundary = boundary_eval(scene, out, scene_root=scene_root,
                                     p2_root=p2_root)
            mllm = None
            if not args.skip_mllm:
                mllm = judge_scene(scene_root / scene,
                                   out / "evaluation" / "rgb16",
                                   repeats=int(args.mllm_repeats),
                                   out_dir=out / "evaluation" / "mllm")
            row = {
                "scene_id": scene,
                "fit": {"n_materials": len(params["materials"]),
                        "iterations": len(params["fitting_history"])},
                "scene_dinov3": (metrics.get("scene_dinov3") or {}).get("value"),
                "closed_primary": (metrics.get("closed") or {}).get("primary_percent"),
                "closed_coverage": ((metrics.get("closed") or {}).get(
                    "coverage_penalty") or {}).get("closed_percent"),
                "lighting": boundary.get("lighting"),
                "material": boundary.get("material"),
                "domain": boundary.get("domain"),
                "mllm": ({k: mllm.get(k) for k in ("complete", "layout", "function", "errors")}
                         if mllm else None),
                "errors": metrics.get("errors"),
                "wall_seconds": round(time.monotonic() - started, 2),
            }
        except Exception as exc:
            row = {"scene_id": scene,
                   "errors": [f"{type(exc).__name__}: {exc}"]}
        rows.append(row)
        print(f"[p4] {scene}: dino={row.get('scene_dinov3')} "
              f"lighting={((row.get('lighting') or {}).get('passed'))} "
              f"dE={((row.get('material') or {}).get('delta_e_median'))} "
              f"mllm={row.get('mllm')} err={row.get('errors')}", flush=True)

    audit = audit_root(out_root, scenes)
    _write(out_root / "clean_render_audit.json", audit)
    cfg = yaml.safe_load((ROOT / "configs" / "gate_p9.yaml").read_text(encoding="utf-8"))
    g = cfg["F4"]["gates"]
    dino_vals = [r["scene_dinov3"] for r in rows if r.get("scene_dinov3") is not None]
    dino_mean = statistics.mean(dino_vals) if dino_vals else None
    base_dino = float(g["scene_dinov3"]["baseline"])
    delta_e_vals = [(r.get("material") or {}).get("delta_e_median") for r in rows
                    if (r.get("material") or {}).get("delta_e_median") is not None]
    delta_e_med = statistics.median(delta_e_vals) if delta_e_vals else None
    lighting_passed = bool(rows) and all(
        bool((r.get("lighting") or {}).get("passed")) for r in rows)
    mllm_keys = ("complete", "layout", "function")
    mllm_means = {}
    for key in mllm_keys:
        vals = [r["mllm"][key] for r in rows
                if r.get("mllm") and r["mllm"].get(key) is not None]
        mllm_means[key] = statistics.mean(vals) if vals else None
    f4_hard = bool(
        dino_mean is not None and dino_mean >= g["scene_dinov3"]["hard_min"]
        and (dino_mean - base_dino) >= g["scene_dinov3"]["hard_gain_min"]
        and delta_e_med is not None and delta_e_med <= g["material_delta_e"]["hard_max"]
        and lighting_passed and audit.get("passed") is True)
    summary = {
        "stage": "phase9_p4",
        "src_root": str(src_root),
        "out_root": str(out_root),
        "scenes": rows,
        "scene_dinov3": dino_mean,
        "scene_dinov3_baseline_clean": base_dino,
        "scene_dinov3_gain": (dino_mean - base_dino) if dino_mean is not None else None,
        "material_delta_e_median": delta_e_med,
        "lighting_boundary_passed": lighting_passed,
        "clean_render_asserted": audit.get("passed") is True,
        "mllm_clean_means": mllm_means,
        "F4_hard_pass": f4_hard,
        "F4_gates": g,
    }
    _write(out_root / "appearance_summary.json", summary)
    print(f"[p4] dino={dino_mean} gain={summary['scene_dinov3_gain']} "
          f"dE={delta_e_med} lighting={lighting_passed} "
          f"audit={audit.get('passed')} F4_hard={f4_hard}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
