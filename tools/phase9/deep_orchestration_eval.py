#!/usr/bin/env python3
"""Phase 9 P3: deep-orchestration arm evaluation (F2) + quality-call curve.

Evaluates the 9 deep-arm runs with the paper metric stack (placement Obj@25% /
Pair@10cm / OCD, Closed, P-Pen, Scene DINOv3), aggregates 9-scene equal-weight
with failure rules, reads per-scene call counts and compares against the E.4/E.5
anchors (197 -> 0.583, 1085 -> 0.660) for the quality-call curve.

    tools/run.sh python tools/phase9/deep_orchestration_eval.py \
        --run-root /mnt/E/pixel2sim/runs_p9/p3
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


def _calls(run_dir: Path) -> int:
    total = 0
    path = run_dir / "traces" / "tool_receipts.jsonl"
    if path.exists():
        total += sum(1 for line in path.read_text(encoding="utf-8").splitlines()
                     if line.strip())
    meta = run_dir / "paper_benchmark.json"
    if meta.exists():
        try:
            data = json.loads(meta.read_text(encoding="utf-8")) or {}
            total += int((data.get("calls") or {}).get("plan_call") or 0)
        except ValueError:
            pass
    return total


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-root", default="/mnt/E/pixel2sim/runs_p9/p3")
    parser.add_argument("--scene-root", default="/mnt/E/pixel2sim/scenes_p8")
    parser.add_argument("--p2-root", default="/mnt/E/pixel2sim/runs_p8/p2")
    parser.add_argument("--scenes", default=None)
    parser.add_argument("--skip-eval", action="store_true")
    parser.add_argument("--gate-config", default=str(ROOT / "configs" / "gate_p9.yaml"))
    args = parser.parse_args(argv)

    from tools.phase8.gap_closure_eval import evaluate_run
    from tools.phase8.paper_compare import _gt_scene_diagonal_cm

    scenes = args.scenes.split(",") if args.scenes else list(SCENES)
    root = Path(args.run_root)
    scene_root = Path(args.scene_root)
    p2_root = Path(args.p2_root)
    rows = []
    for scene in scenes:
        run_dir = root / scene
        calls = _calls(run_dir)
        if not (run_dir / "scene" / "scene.xml").exists():
            rows.append({"scene_id": scene, "calls": calls, "error": "missing run"})
            continue
        metrics_path = run_dir / "evaluation" / "metrics_full.json"
        metrics = None
        if not args.skip_eval:
            started = time.monotonic()
            try:
                result = evaluate_run(
                    run_dir, scene_id=scene,
                    scene_dir=scene_root / scene,
                    p2_dir=p2_root / scene,
                    gt_dir=scene_root / "_gt" / scene,
                    arm="full", state_mode="rest",
                    out=metrics_path)
                metrics = {
                    "obj_at_25": (result.get("placement") or {}).get("obj_at_25"),
                    "pair_at_10cm": (result.get("placement") or {}).get("pair_at_10cm"),
                    "ocd_cm": (result.get("placement") or {}).get("ocd_cm"),
                    "closed_primary": (result.get("closed") or {}).get("primary_percent"),
                    "scene_dinov3": (result.get("scene_dinov3") or {}).get("value"),
                    "ppen_paper_percent": (result.get("ppen_paper") or {}).get("ppen_percent"),
                    "errors": result.get("errors"),
                    "wall_seconds": round(time.monotonic() - started, 2),
                }
            except Exception as exc:
                metrics = {"errors": [f"{type(exc).__name__}: {exc}"]}
        elif metrics_path.exists():
            data = json.loads(metrics_path.read_text(encoding="utf-8"))
            metrics = {
                "obj_at_25": (data.get("placement") or {}).get("obj_at_25"),
                "pair_at_10cm": (data.get("placement") or {}).get("pair_at_10cm"),
                "ocd_cm": (data.get("placement") or {}).get("ocd_cm"),
                "closed_primary": (data.get("closed") or {}).get("primary_percent"),
                "scene_dinov3": (data.get("scene_dinov3") or {}).get("value"),
                "ppen_paper_percent": (data.get("ppen_paper") or {}).get("ppen_percent"),
            }
        row = {"scene_id": scene, "calls": calls, "metrics": metrics}
        rows.append(row)
        m = metrics or {}
        print(f"[p3-eval] {scene}: calls={calls} obj={m.get('obj_at_25')} "
              f"pair={m.get('pair_at_10cm')} ocd={m.get('ocd_cm')} "
              f"err={(m.get('errors') or [])[:1]}", flush=True)

    obj_vals, pair_vals, ocd_vals = [], [], []
    complete = True
    for row in rows:
        scene = row["scene_id"]
        diag = _gt_scene_diagonal_cm(scene_root / "_gt" / scene / "gt_objects.json")
        m = row.get("metrics")
        if not m or m.get("obj_at_25") is None:
            complete = False
            obj_vals.append(0.0)
            pair_vals.append(0.0)
            ocd_vals.append(diag)
            continue
        obj_vals.append(float(m["obj_at_25"]))
        pair_vals.append(float(m["pair_at_10cm"]) if m.get("pair_at_10cm") is not None else 0.0)
        ocd_vals.append(float(m["ocd_cm"]) if m.get("ocd_cm") is not None else diag)
    obj_mean = statistics.mean(obj_vals) if obj_vals else None
    pair_mean = statistics.mean(pair_vals) if pair_vals else None
    ocd_mean = statistics.mean(ocd_vals) if ocd_vals else None
    call_vals = [r["calls"] for r in rows if r.get("calls")]
    calls_max = max(call_vals) if call_vals else None
    cfg = yaml.safe_load(Path(args.gate_config).read_text(encoding="utf-8"))
    g = cfg["F2"]["gates"]
    cap = cfg["F2"]["max_calls_per_scene"]
    f2_hard = bool(
        cfg["F2"]["enabled"] and complete and calls_max is not None and calls_max <= cap
        and obj_mean is not None and obj_mean >= g["obj_at_25"]["hard_min"]
        and pair_mean is not None and pair_mean >= g["pair_at_10cm"]["hard_min"]
        and ocd_mean is not None and ocd_mean <= g["ocd_cm"]["hard_max"])
    curve = {
        "anchors": cfg["F2"]["curve_anchors"],
        "ours": [{"scene_id": r["scene_id"], "calls": r.get("calls"),
                  "obj_at_25": (r.get("metrics") or {}).get("obj_at_25")}
                 for r in rows],
        "aggregate": {"calls_mean": statistics.mean(call_vals) if call_vals else None,
                      "calls_max": calls_max, "obj_at_25": obj_mean,
                      "pair_at_10cm": pair_mean, "ocd_cm": ocd_mean},
    }
    summary = {
        "stage": "phase9_p3",
        "run_root": str(root),
        "scenes": rows,
        "obj_at_25": obj_mean,
        "pair_at_10cm": pair_mean,
        "ocd_cm": ocd_mean,
        "calls_per_scene_mean": statistics.mean(call_vals) if call_vals else None,
        "calls_per_scene_max": calls_max,
        "calls_cap_per_scene": cap,
        "over_call_cap": bool(calls_max is not None and calls_max > cap),
        "quality_call_curve": curve,
        "F2_hard_pass": f2_hard,
        "F2_gates": g,
    }
    _write(root / "deep_orchestration_summary.json", summary)
    print(f"[p3-eval] obj={obj_mean} pair={pair_mean} ocd={ocd_mean} "
          f"calls mean={summary['calls_per_scene_mean']} max={calls_max} "
          f"F2_hard={f2_hard}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
