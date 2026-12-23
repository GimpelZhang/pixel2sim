#!/usr/bin/env python3
"""Phase 8 P1/F4/F5: run the E.3.3 MLLM judge (gpt-6-luna) on evaluated runs.

Uses the already-rendered ``evaluation/rgb16`` predictions (fixed 16 view
IDs) and the RGB-only reference package.

    tools/run.sh python tools/phase8/run_mllm_all.py \
        --kind p3 --scenes robocasa_layout02_style01 --arms full
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.phase8.paper_compare import SCENES  # noqa: E402


def _run_dirs(kind: str, root: Path, scene: str, arm: str) -> Path | None:
    if kind == "final":
        return root / scene
    if arm == "full":
        return root / scene
    return root / scene / "derived" / arm


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kind", default="p3", choices=["p3", "final"])
    parser.add_argument("--root", default=None)
    parser.add_argument("--scenes", default=None)
    parser.add_argument("--arms", default="full")
    parser.add_argument("--scene-root", default="/mnt/E/pixel2sim/scenes_p8")
    parser.add_argument("--out", default=None)
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--max-tokens", type=int, default=2000)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args(argv)
    from p2s.metrics.mllm_score import judge_scene

    if args.root is None:
        args.root = ("/mnt/E/pixel2sim/runs_p8/p3" if args.kind == "p3"
                     else "/mnt/E/pixel2sim/runs_p8/p7/final")
    root = Path(args.root)
    scenes = args.scenes.split(",") if args.scenes else list(SCENES)
    arms = [a.strip() for a in args.arms.split(",") if a.strip()]
    jobs = []
    for scene in scenes:
        for arm in arms:
            run_dir = _run_dirs(args.kind, root, scene, arm)
            pred = run_dir / "evaluation" / "rgb16" if run_dir else None
            if pred is None or not pred.is_dir():
                print(f"[mllm] skip {scene}/{arm}: no rgb16 at {pred}", flush=True)
                continue
            jobs.append((scene, arm, run_dir, pred))
    results: dict[str, dict] = {}

    def run_one(job):
        scene, arm, run_dir, pred = job
        started = time.monotonic()
        res = judge_scene(Path(args.scene_root) / scene, pred,
                          repeats=int(args.repeats),
                          max_tokens=int(args.max_tokens),
                          out_dir=run_dir / "evaluation" / "mllm")
        elapsed = round(time.monotonic() - started, 2)
        return scene, arm, res, elapsed

    if int(args.workers) <= 1:
        for job in jobs:
            scene, arm, res, elapsed = run_one(job)
            results.setdefault(scene, {})[arm] = res
            print(f"[mllm] {scene}/{arm}: C={res.get('complete')} "
                  f"L={res.get('layout')} F={res.get('function')} "
                  f"err={res.get('errors')[:1]} ({elapsed}s)", flush=True)
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
            for scene, arm, res, elapsed in pool.map(run_one, jobs):
                results.setdefault(scene, {})[arm] = res
                print(f"[mllm] {scene}/{arm}: C={res.get('complete')} "
                      f"L={res.get('layout')} F={res.get('function')} "
                      f"err={res.get('errors')[:1]} ({elapsed}s)", flush=True)
    summary = {"kind": args.kind, "root": str(root), "scenes": results,
               "arms": arms}
    out = Path(args.out) if args.out else (
        root / f"mllm_summary_{args.kind}.json")
    out.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(f"[mllm] wrote {out}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
