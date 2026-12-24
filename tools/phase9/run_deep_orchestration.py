#!/usr/bin/env python3
"""Phase 9 P3: deep orchestration arm runner (F2).

Runs the Scene Coordinator + Object Author pipeline in deep mode (multi-round:
decompose -> build/repair -> integrate -> frame check -> issues to inbox ->
critic-guided repair rounds, with the P1 measurement recheck embedded) on the
9 held-out scenes (or 1 scene for CP2 calibration).

Per-scene call counts come from ``traces/tool_receipts.jsonl`` (+ plan call) and
are checked against the 500 calls/scene hard cap; any breaker action is recorded
honestly.

    python3 tools/watchdog/watchdog.py run --name p9-p3-calib \
        --timeout 10800 --stall-timeout 900 -- \
        python3 tools/phase9/run_deep_orchestration.py \
        --scenes robocasa_layout02_style01 --run-root /mnt/E/pixel2sim/runs_p9/p3_calib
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

import yaml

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


def _receipts_count(run_dir: Path) -> dict[str, Any]:
    path = run_dir / "traces" / "tool_receipts.jsonl"
    by_role: dict[str, int] = {}
    total = 0
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except ValueError:
                continue
            total += 1
            role = str(record.get("role"))
            by_role[role] = by_role.get(role, 0) + 1
    plan_calls = 0
    meta_path = run_dir / "paper_benchmark.json"
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8")) or {}
            plan_calls = int((meta.get("calls") or {}).get("plan_call") or 0)
        except ValueError:
            plan_calls = 0
    return {"receipts": total, "plan_calls": plan_calls,
            "total_with_plan": total + plan_calls, "by_role": by_role}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(ROOT / "configs" / "deep_orchestration.yaml"))
    parser.add_argument("--scenes", default=",".join(SCENES))
    parser.add_argument("--run-root", default="/mnt/E/pixel2sim/runs_p9/p3")
    parser.add_argument("--log-root", default=None)
    parser.add_argument("--scene-root", default="/mnt/E/pixel2sim/scenes_p8")
    parser.add_argument("--p2-root", default="/mnt/E/pixel2sim/runs_p8/p2")
    parser.add_argument("--concurrency", type=int, default=3)
    parser.add_argument("--calibration", action="store_true",
                        help="use the calibration max rounds from the config")
    parser.add_argument("--max-rounds", type=int, default=None)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--heartbeat-s", type=float, default=30.0)
    args = parser.parse_args(argv)

    cfg = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    rounds = cfg.get("rounds") or {}
    budgets = cfg.get("budgets") or {}
    critic = cfg.get("critic") or {}
    max_rounds = int(args.max_rounds if args.max_rounds is not None else (
        rounds.get("calibration_max", 3) if args.calibration
        else rounds.get("max", 4)))
    min_rounds = int(rounds.get("min", 3))
    if args.calibration:
        min_rounds = min(min_rounds, max_rounds)
    scenes = [s.strip() for s in args.scenes.split(",") if s.strip()]
    run_root = Path(args.run_root)
    log_root = Path(args.log_root) if args.log_root else Path(str(run_root) + "_logs")
    run_root.mkdir(parents=True, exist_ok=True)
    log_root.mkdir(parents=True, exist_ok=True)
    pending: list[tuple[str, bool, int]] = [(s, bool(args.resume), 0) for s in scenes]
    running: dict[str, tuple[subprocess.Popen, Any, float, str]] = {}
    results: dict[str, Any] = {}
    started = time.monotonic()
    last_beat = 0.0
    CRASH_CODES = (134, 139, -6, -11)

    def start(scene: str, resume: bool = False) -> None:
        log_path = log_root / f"{scene}.log"
        log = open(log_path, "w", encoding="utf-8")
        cmd = [
            str(ROOT / "tools" / "run.sh"), "python",
            "tools/phase8/run_paper_benchmark.py", "full",
            "--scene-id", scene,
            "--scene-dir", str(Path(args.scene_root) / scene),
            "--p2-dir", str(Path(args.p2_root) / scene),
            "--run-root", str(run_root),
            "--max-rounds", str(max_rounds),
            "--min-rounds", str(min_rounds),
            "--deep-mode",
            "--critic-max-objects", str(critic.get("max_objects", 3)),
            "--coordinator-max-calls", str(budgets.get("coordinator_max_calls", 120)),
            "--coordinator-finish-reserve", str(budgets.get("coordinator_finish_reserve", 12)),
            "--coordinator-wall-s", str(budgets.get("coordinator_wall_s", 7200)),
            "--object-max-calls", str(budgets.get("object_max_calls", 20)),
            "--object-finish-reserve", str(budgets.get("object_finish_reserve", 4)),
            "--object-wall-s", str(budgets.get("object_wall_s", 900)),
        ]
        if resume:
            cmd.append("--resume")
        elif args.force:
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
        print(f"[p3-deep] START {scene} pid={proc.pid} log={log_path}", flush=True)

    attempts: dict[str, int] = {}
    while pending or running:
        while pending and len(running) < max(1, int(args.concurrency)):
            scene_name, resume_flag, attempt = pending.pop(0)
            attempts[scene_name] = attempt
            start(scene_name, resume=resume_flag)
        for scene in list(running):
            proc, log, t0, log_path = running[scene]
            code = proc.poll()
            if code is None:
                continue
            log.close()
            elapsed = round(time.monotonic() - t0, 2)
            counts = _receipts_count(run_root / scene)
            result = {"returncode": int(code), "wall_s": elapsed,
                      "log": log_path, "calls": counts,
                      "attempt": attempts.get(scene, 0),
                      "over_cap": counts["total_with_plan"] > int(
                          budgets.get("per_scene_call_cap", 500))}
            results[scene] = result
            print(f"[p3-deep] DONE {scene} rc={code} wall={elapsed:.1f}s "
                  f"calls={counts['total_with_plan']}", flush=True)
            del running[scene]
            if code in CRASH_CODES and attempts.get(scene, 0) < 2:
                print(f"[p3-deep] native crash rc={code} for {scene}; "
                      f"retrying with --resume (attempt "
                      f"{attempts.get(scene, 0) + 1})", flush=True)
                pending.append((scene, True, attempts.get(scene, 0) + 1))
        now = time.monotonic()
        if now - last_beat >= float(args.heartbeat_s):
            last_beat = now
            parts = [f"{s}:{round(now - t[2])}s" for s, t in sorted(running.items())]
            print(f"[p3-deep] beat {round(now - started)}s running="
                  f"{','.join(parts) or 'none'} pending={len(pending)}", flush=True)
        if running:
            time.sleep(2.0)

    max_calls = max((r["calls"]["total_with_plan"] for r in results.values()), default=0)
    summary = {
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "stage": "phase9_p3_deep_orchestration",
        "calibration": bool(args.calibration),
        "run_root": str(run_root),
        "scenes": scenes,
        "parameters": {
            "max_rounds": max_rounds, "min_rounds": min_rounds,
            "coordinator_max_calls": budgets.get("coordinator_max_calls", 120),
            "object_max_calls": budgets.get("object_max_calls", 20),
            "critic": critic,
            "per_scene_call_cap": budgets.get("per_scene_call_cap", 500),
            "concurrency": args.concurrency,
        },
        "total_wall_s": round(time.monotonic() - started, 2),
        "results": results,
        "max_calls_per_scene": max_calls,
        "over_call_cap": any(r.get("over_cap") for r in results.values()),
    }
    out = run_root / ("p3_calibration_summary.json" if args.calibration
                      else "p3_runs_summary.json")
    out.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(f"[p3-deep] WROTE {out} max_calls={max_calls}", flush=True)
    return 1 if any(r.get("returncode") != 0 for r in results.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
