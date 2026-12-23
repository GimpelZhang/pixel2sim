#!/usr/bin/env python3
"""Phase 8 P3: orchestrate the 9-scene full-arm runs (CP2 approved params).

CP2 (2026-12-22/23) approved:
  * per scene: coordinator max_calls 64 / wall 3600 s; object_author
    max_calls 12 / wall 600 s; max_rounds 1 (worst 185 calls/scene incl. plan;
    calibration typical 86 calls / 27.3 min);
  * scene processes run concurrently while every GPU operation is serialized
    through the global advisory file lock (``p2s.gpu_lock``); LLM API waits
    overlap.

Writes logs to ``<run_root>/../p3_logs/<scene>.log`` and a run summary
``<run_root>/p3_runs_summary.json``.  Each child runs
``tools/phase8/run_paper_benchmark.py full`` inside the p2s container with
host networking (model API).

    python3 tools/watchdog/watchdog.py run --name p8-p3-full-all \
        --timeout 14400 --stall-timeout 600 -- \
        python3 tools/phase8/run_p3_all.py --concurrency 4
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import subprocess
import sys
import threading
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
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--run-root", default="/mnt/E/pixel2sim/runs_p8/p3")
    parser.add_argument("--log-root", default="/mnt/E/pixel2sim/runs_p8/p3_logs")
    parser.add_argument("--max-rounds", type=int, default=1)
    parser.add_argument("--coordinator-max-calls", type=int, default=64)
    parser.add_argument("--coordinator-wall-s", type=float, default=3600.0)
    parser.add_argument("--object-max-calls", type=int, default=12)
    parser.add_argument("--object-wall-s", type=float, default=600.0)
    parser.add_argument("--heartbeat-s", type=float, default=30.0)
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
    lock = threading.Lock()

    def start(scene: str) -> None:
        log_path = log_root / f"{scene}.log"
        log = open(log_path, "w", encoding="utf-8")
        cmd = [
            str(ROOT / "tools" / "run.sh"), "python",
            "tools/phase8/run_paper_benchmark.py", "full",
            "--scene-id", scene,
            "--run-root", str(run_root),
            "--max-rounds", str(args.max_rounds),
            "--coordinator-max-calls", str(args.coordinator_max_calls),
            "--coordinator-wall-s", str(args.coordinator_wall_s),
            "--object-max-calls", str(args.object_max_calls),
            "--object-wall-s", str(args.object_wall_s),
        ]
        env = dict(os.environ)
        env["P2S_RUN_NETWORK"] = "host"
        env["P2S_GPU_SERIAL"] = "1"
        env["PYTHONUNBUFFERED"] = "1"
        proc = subprocess.Popen(cmd, cwd=str(ROOT), stdout=log,
                                stderr=subprocess.STDOUT, env=env)
        running[scene] = (proc, log, time.monotonic(), str(log_path))
        print(f"[p3-all] START {scene} pid={proc.pid} log={log_path}",
              flush=True)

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
            print(f"[p3-all] DONE {scene} rc={code} wall={elapsed:.1f}s",
                  flush=True)
            del running[scene]
        now = time.monotonic()
        if now - last_beat >= float(args.heartbeat_s):
            last_beat = now
            parts = []
            for scene, (proc, _log, t0, _p) in sorted(running.items()):
                parts.append(f"{scene}:{round(now - t0)}s")
            print(f"[p3-all] beat {round(now - started)}s running="
                  f"{','.join(parts) or 'none'} pending={len(pending)}",
                  flush=True)
        if running:
            time.sleep(2.0)

    summary = {
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "run_root": str(run_root),
        "log_root": str(log_root),
        "scenes": scenes,
        "parameters": {
            "max_rounds": args.max_rounds,
            "coordinator_max_calls": args.coordinator_max_calls,
            "coordinator_wall_s": args.coordinator_wall_s,
            "object_max_calls": args.object_max_calls,
            "object_wall_s": args.object_wall_s,
            "concurrency": args.concurrency,
            "gpu_serialized": True,
        },
        "total_wall_s": round(time.monotonic() - started, 2),
        "results": results,
    }
    out = run_root / "p3_runs_summary.json"
    out.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(f"[p3-all] WROTE {out}", flush=True)
    any_failed = any(item.get("returncode") != 0 for item in results.values())
    return 1 if any_failed else 0


if __name__ == "__main__":
    sys.exit(main())
