#!/usr/bin/env python3
"""Phase 8 F7 rework: evaluate appearance-only (materials + lights, NO backdrop).

The P6 deterministic post-processing has two parts:
  1. appearance export (per-vertex palette textures / MTL / MuJoCo
     <texture>/<material> assets + explicit lights), and
  2. the visual backdrop layer built by reprojecting per-view observed RGB
     through predicted depth and pulling it toward each view's camera.

The backdrop layer makes the rendered prediction contain the reference views
themselves (near-circular DINOv3/MLLM comparison), so it is NOT a valid F7
hard-gate basis.  The P6 stage directories
(``runs_p8/p6_stage/final/<scene>``) hold the appearance-only state (guard
before backdrop).  This tool copies them to a clean, stable evidence root and
evaluates them with the paper metric stack (16 fixed-pair Scene DINOv3, Closed,
placement/P-Pen unchanged geometry for completeness).

    tools/run.sh python tools/phase8/eval_appearance_only.py
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path

os.environ.setdefault("MUJOCO_GL", "egl")
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.phase8.gap_closure_eval import evaluate_run  # noqa: E402
from tools.phase8.paper_compare import SCENES  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage-root", default="/mnt/E/pixel2sim/runs_p8/p6_stage/final")
    parser.add_argument("--out-root",
                        default="/mnt/E/pixel2sim/runs_p8/p7/final_appearance_only")
    parser.add_argument("--scene-root", default="/mnt/E/pixel2sim/scenes_p8")
    parser.add_argument("--p2-root", default="/mnt/E/pixel2sim/runs_p8/p2")
    parser.add_argument("--scenes", default=None)
    parser.add_argument("--summary",
                        default="/mnt/E/pixel2sim/runs_p8/p6/appearance_only_summary.json")
    args = parser.parse_args(argv)
    scenes = args.scenes.split(",") if args.scenes else SCENES
    stage_root = Path(args.stage_root)
    out_root = Path(args.out_root)
    scene_root = Path(args.scene_root)
    p2_root = Path(args.p2_root)
    rows: list[dict] = []
    rc = 0
    for scene in scenes:
        src = stage_root / scene
        out_run = out_root / scene
        if not (src / "scene" / "scene.xml").exists():
            print(f"[appearance-only] {scene}: missing stage {src}", flush=True)
            rc = 1
            continue
        xml = (src / "scene" / "scene.xml").read_text(encoding="utf-8", errors="ignore")
        if "p8_backdrop" in xml:
            print(f"[appearance-only] {scene}: stage contains backdrop; refusing",
                  flush=True)
            rc = 1
            continue
        started = time.monotonic()
        if out_run.exists():
            shutil.rmtree(out_run)
        out_root.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src, out_run,
                        ignore=shutil.ignore_patterns("_boundary_eval_renders",
                                                      "derived", "rgb16"))
        result = evaluate_run(
            out_run, scene_id=scene, scene_dir=scene_root / scene,
            p2_dir=p2_root / scene, gt_dir=scene_root / "_gt" / scene,
            arm="appearance_only", state_mode="rest",
            out=out_run / "evaluation" / "metrics_appearance_only.json")
        dino = (result.get("scene_dinov3") or {}).get("value")
        closed = (result.get("closed") or {}).get("primary_percent")
        cov = ((result.get("closed") or {}).get("coverage_penalty") or {}).get(
            "closed_percent")
        row = {"scene_id": scene, "scene_dinov3": dino,
               "closed_primary": closed, "closed_coverage": cov,
               "errors": result.get("errors"),
               "metrics_path": result.get("metrics_path"),
               "wall_seconds": round(time.monotonic() - started, 2)}
        rows.append(row)
        print(f"[appearance-only] {scene}: dino={dino} closed={closed} "
              f"cov={cov} errors={result.get('errors')}", flush=True)
    valid = [r for r in rows if r.get("scene_dinov3") is not None]
    summary = {
        "tool": "tools/phase8/eval_appearance_only.py",
        "stage_root": str(stage_root),
        "out_root": str(out_root),
        "note": ("appearance export only (palette textures/materials/lights), NO "
                 "visual backdrop layer; no model calls; clean F7 hard-gate basis"),
        "scenes": rows,
        "scene_dinov3_mean": (sum(r["scene_dinov3"] for r in valid) / len(valid)
                              if valid else None),
        "n_valid": len(valid),
    }
    out_summary = Path(args.summary)
    out_summary.parent.mkdir(parents=True, exist_ok=True)
    out_summary.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
                           encoding="utf-8")
    print(f"[appearance-only] mean dino={summary['scene_dinov3_mean']} "
          f"n={summary['n_valid']} wrote {out_summary}", flush=True)
    return rc


if __name__ == "__main__":
    sys.exit(main())
