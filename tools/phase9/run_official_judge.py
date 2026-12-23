#!/usr/bin/env python3
"""Phase 9 P7/F7①: official MLLM judge re-evaluation of the 9 clean renders.

Uses ``configs/judge_official.yaml`` (model gpt-6-luna per CP0/Phase 8
decision; E.3.3 prompt; repeats averaged per scene).  Runs the E.3.3 judge on
the clean appearance-only P4 runs (no backdrop, no observation-baked textures)
and writes the dual column (official re-eval vs Phase 8 clean baseline).

    tools/run.sh python tools/phase9/run_official_judge.py --workers 3
"""

from __future__ import annotations

import argparse
import concurrent.futures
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
    parser.add_argument("--config", default=str(ROOT / "configs" / "judge_official.yaml"))
    parser.add_argument("--root", default="/mnt/E/pixel2sim/runs_p9/p4")
    parser.add_argument("--scene-root", default="/mnt/E/pixel2sim/scenes_p8")
    parser.add_argument("--scenes", default=None)
    parser.add_argument("--out", default="/mnt/E/pixel2sim/runs_p9/p7/official_judge_summary.json")
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args(argv)

    from p2s.metrics.mllm_score import judge_scene

    cfg = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    judge_cfg = cfg.get("judge") or {}
    repeats = int(judge_cfg.get("repeats", 1))
    scenes = args.scenes.split(",") if args.scenes else list(SCENES)
    root = Path(args.root)
    scene_root = Path(args.scene_root)
    jobs = []
    for scene in scenes:
        run_dir = root / scene
        pred = run_dir / "evaluation" / "rgb16"
        if not pred.is_dir():
            jobs.append((scene, None, None))
        else:
            jobs.append((scene, run_dir, pred))

    def run_one(job):
        scene, run_dir, pred = job
        if run_dir is None:
            return scene, {"errors": ["missing rgb16 renders"], "complete": None,
                           "layout": None, "function": None}
        started = time.monotonic()
        res = judge_scene(scene_root / scene, pred, repeats=repeats,
                          out_dir=run_dir / "evaluation" / "mllm_official")
        res = dict(res)
        res["wall_seconds"] = round(time.monotonic() - started, 2)
        return scene, res

    per_scene: dict[str, Any] = {}
    if int(args.workers) <= 1:
        for job in jobs:
            scene, res = run_one(job)
            per_scene[scene] = res
            print(f"[official-judge] {scene}: C={res.get('complete')} "
                  f"L={res.get('layout')} F={res.get('function')} "
                  f"err={res.get('errors')[:1] if res.get('errors') else None}", flush=True)
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=int(args.workers)) as pool:
            for scene, res in pool.map(run_one, jobs):
                per_scene[scene] = res
                print(f"[official-judge] {scene}: C={res.get('complete')} "
                      f"L={res.get('layout')} F={res.get('function')} "
                      f"err={res.get('errors')[:1] if res.get('errors') else None}",
                      flush=True)

    def _mean(key):
        vals = [per_scene[s][key] for s in scenes
                if per_scene.get(s) and per_scene[s].get(key) is not None]
        return statistics.mean(vals) if vals else None

    completed = [s for s in scenes if per_scene.get(s)
                 and per_scene[s].get("complete") is not None
                 and per_scene[s].get("layout") is not None
                 and per_scene[s].get("function") is not None]
    summary = {
        "stage": "phase9_p7_official_judge",
        "config_version": cfg.get("version"),
        "judge_model": judge_cfg.get("model"),
        "repeats": repeats,
        "root": str(root),
        "scenes_requested": len(scenes),
        "scenes_completed": len(completed),
        "completed": len(completed) == len(scenes),
        "complete_mean": _mean("complete"),
        "layout_mean": _mean("layout"),
        "function_mean": _mean("function"),
        "phase8_clean_baseline": {"complete": 1.0, "layout": 1.0, "function": 1.0},
        "self_judge_bias_disclosure": judge_cfg.get("self_judge_bias_disclosure"),
        "per_scene": per_scene,
    }
    _write(Path(args.out), summary)
    print(f"[official-judge] completed={len(completed)}/{len(scenes)} "
          f"C={summary['complete_mean']} L={summary['layout_mean']} "
          f"F={summary['function_mean']} -> {args.out}", flush=True)
    return 0 if summary["completed"] else 1


if __name__ == "__main__":
    sys.exit(main())
