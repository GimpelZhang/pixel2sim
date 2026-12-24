#!/usr/bin/env python3
"""Phase 9 P1: run the 9-scene single-pass + in-session recheck loop (F1).

Each scene runs the Phase 8 full-arm Agent pipeline (RGB-only + estimated
cameras + MoGe depth + gpt-6-luna plan) with the Phase 9 measurement changes:
  * SAM3 CUDA-OOM fix (gpu_lock releases the PyTorch cache between GPU
    sections) -- the measured root cause of the Phase 8 57-80% depth-region
    fallback;
  * upgraded multi-view association (multi-reference + geometry/feature gates
    + graded single-view degradation);
  * in-session recheck (``p2s.measurement.recheck``) for any low-confidence /
    depth-region fallback facts before finalisation.

Scenes run concurrently (LLM latency overlaps) while GPU sections inside each
process are serialized through the global advisory lock.

    python3 tools/watchdog/watchdog.py run --name p9-p1-loop-all \
        --timeout 14400 --stall-timeout 900 -- \
        python3 tools/phase9/run_measure_loop.py --concurrency 3
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenes", default=",".join(SCENES))
    parser.add_argument("--concurrency", type=int, default=3)
    parser.add_argument("--run-root", default="/mnt/E/pixel2sim/runs_p9/p1")
    parser.add_argument("--log-root", default="/mnt/E/pixel2sim/runs_p9/p1_logs")
    parser.add_argument("--scene-root", default="/mnt/E/pixel2sim/scenes_p8")
    parser.add_argument("--p2-root", default="/mnt/E/pixel2sim/runs_p8/p2")
    parser.add_argument("--max-rounds", type=int, default=1)
    parser.add_argument("--coordinator-max-calls", type=int, default=64)
    parser.add_argument("--coordinator-wall-s", type=float, default=3600.0)
    parser.add_argument("--object-max-calls", type=int, default=12)
    parser.add_argument("--object-wall-s", type=float, default=600.0)
    parser.add_argument("--heartbeat-s", type=float, default=30.0)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)

    scenes = [s.strip() for s in args.scenes.split(",") if s.strip()]
    run_root = Path(args.run_root)
    log_root = Path(args.log_root)
    run_root.mkdir(parents=True, exist_ok=True)
    log_root.mkdir(parents=True, exist_ok=True)
    pending = list(scenes)
    running: dict[str, tuple[subprocess.Popen, Any, float, str]] = {}
    results: dict[str, Any] = {}
    started = time.monotonic()
    last_beat = 0.0

    def start(scene: str) -> None:
        log_path = log_root / f"{scene}.log"
        log = open(log_path, "w", encoding="utf-8")
        run_dir = run_root / scene
        cmd = [
            str(ROOT / "tools" / "run.sh"), "python",
            "tools/phase8/run_paper_benchmark.py", "full",
            "--scene-id", scene,
            "--scene-dir", str(Path(args.scene_root) / scene),
            "--p2-dir", str(Path(args.p2_root) / scene),
            "--run-root", str(run_root),
            "--max-rounds", str(args.max_rounds),
            "--coordinator-max-calls", str(args.coordinator_max_calls),
            "--coordinator-wall-s", str(args.coordinator_wall_s),
            "--object-max-calls", str(args.object_max_calls),
            "--object-wall-s", str(args.object_wall_s),
        ]
        if args.force:
            cmd.append("--force")
        env = dict(os.environ)
        env["P2S_RUN_NETWORK"] = "host"
        env["P2S_GPU_SERIAL"] = "1"
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTORCH_CUDA_ALLOC_CONF"] = "expandable_segments:True"
        env["MUJOCO_GL"] = "egl"
        proc = subprocess.Popen(cmd, cwd=str(ROOT), stdout=log,
                                stderr=subprocess.STDOUT, env=env)
        running[scene] = (proc, log, time.monotonic(), str(log_path))
        print(f"[p1-loop] START {scene} pid={proc.pid} log={log_path}", flush=True)

    while pending or running:
        while pending and len(running) < max(1, int(args.concurrency)):
            start(pending.pop(0))
        for scene in list(running):
            proc, log, t0, log_path = running[scene]
            code = proc.poll()
            if code is None:
                continue
            log.close()
            elapsed = round(time.monotonic() - t0, 2)
            results[scene] = {"returncode": int(code), "wall_s": elapsed,
                              "log": log_path}
            print(f"[p1-loop] DONE {scene} rc={code} wall={elapsed:.1f}s", flush=True)
            del running[scene]
        now = time.monotonic()
        if now - last_beat >= float(args.heartbeat_s):
            last_beat = now
            parts = [f"{s}:{round(now - t[2])}s" for s, t in sorted(running.items())]
            print(f"[p1-loop] beat {round(now - started)}s running="
                  f"{','.join(parts) or 'none'} pending={len(pending)}", flush=True)
        if running:
            time.sleep(2.0)

    summary = {
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "stage": "phase9_p1_measure_loop",
        "run_root": str(run_root),
        "scenes": scenes,
        "parameters": {
            "concurrency": args.concurrency,
            "max_rounds": args.max_rounds,
            "coordinator_max_calls": args.coordinator_max_calls,
            "object_max_calls": args.object_max_calls,
            "gpu_serialized": True,
            "pytorch_cuda_alloc_conf": "expandable_segments:True",
        },
        "total_wall_s": round(time.monotonic() - started, 2),
        "results": results,
    }
    out = run_root / "p1_runs_summary.json"
    out.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(f"[p1-loop] WROTE {out}", flush=True)
    return 1 if any(r.get("returncode") != 0 for r in results.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
