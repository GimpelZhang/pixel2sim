#!/usr/bin/env python3
"""Phase 9 P5: ablation discrimination + v1 story retest (F5).

* Mechanically derives the three ablation arms from the deep-arm runs
  (zero model calls; ``tools/phase8/run_paper_benchmark.py derive``).
* Evaluates the four arms with the Phase 8 paper metric stack.
* Aggregates F5 with the LOCKED v1 delta convention
  ``delta = full - w/o_both`` (paper v1: 0.67 - 45.41 = -44.74 pp).

F5 hard gates (configs/gate_p9.yaml):
  - full - w/o fitting Obj@25% >= 0.03;
  - w/o repair measurably worse than full: Closed (full - w/o repair) >= 2pp
    OR penetrating objects per scene (w/o repair - full) >= 1;
  - v1 delta (full - w/o_both) < 0 (soft: |delta| >= 20pp).
Absolute v1 values are NOT compared side by side with the paper.

    tools/run.sh python tools/phase9/ablation_v1_retest.py \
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
ARMS = ("full", "w_o_fitting", "w_o_repair", "w_o_both")


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                               default=float) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-root", default="/mnt/E/pixel2sim/runs_p9/p3")
    parser.add_argument("--scene-root", default="/mnt/E/pixel2sim/scenes_p8")
    parser.add_argument("--p2-root", default="/mnt/E/pixel2sim/runs_p8/p2")
    parser.add_argument("--scenes", default=None)
    parser.add_argument("--skip-derive", action="store_true")
    parser.add_argument("--skip-eval", action="store_true")
    parser.add_argument("--gate-config", default=str(ROOT / "configs" / "gate_p9.yaml"))
    args = parser.parse_args(argv)

    from tools.phase8.gap_closure_eval import evaluate_arms
    from tools.phase8.paper_compare import _gt_scene_diagonal_cm, aggregate_arm, collect_scene
    from tools.phase8.run_paper_benchmark import derive_all_arms
    from tools.phase9.final_gate import v1_delta_pp

    scenes = args.scenes.split(",") if args.scenes else list(SCENES)
    root = Path(args.run_root)
    scene_root = Path(args.scene_root)
    p2_root = Path(args.p2_root)
    for scene in scenes:
        full_run = root / scene
        if not (full_run / "scene" / "scene.xml").exists():
            print(f"[p5-eval] {scene}: missing run", flush=True)
            continue
        if not args.skip_derive:
            missing = [a for a in ARMS[1:] if not (full_run / "derived" / a / "scene" / "scene.xml").exists()]
            if missing:
                started = time.monotonic()
                derive_all_arms(full_run)
                print(f"[p5-eval] {scene}: derived arms {missing} in "
                      f"{round(time.monotonic() - started, 1)}s", flush=True)
        if args.skip_eval and (full_run / "evaluation" / "arms_summary.json").exists():
            continue
        started = time.monotonic()
        summary = evaluate_arms(full_run, scene_id=scene,
                                scene_dir=scene_root / scene,
                                p2_dir=p2_root / scene,
                                gt_dir=scene_root / "_gt" / scene,
                                state_mode="rest")
        _write(full_run / "evaluation" / "arms_summary.json", summary)
        print(f"[p5-eval] {scene}: arms evaluated in "
              f"{round(time.monotonic() - started, 1)}s", flush=True)

    scene_data = [collect_scene(s, root, scene_root / "_gt") for s in scenes]
    aggregates = {arm: aggregate_arm(scene_data, arm) for arm in ARMS}
    full = aggregates["full"]
    wo_fit = aggregates["w_o_fitting"]
    wo_rep = aggregates["w_o_repair"]
    wo_both = aggregates["w_o_both"]
    delta = v1_delta_pp(full.get("ppen_v1_mean"), wo_both.get("ppen_v1_mean"))
    cfg = yaml.safe_load(Path(args.gate_config).read_text(encoding="utf-8"))
    g = cfg["F5"]["gates"]
    obj_diff = (full.get("obj_at_25") - wo_fit.get("obj_at_25")
                if full.get("obj_at_25") is not None and wo_fit.get("obj_at_25") is not None
                else None)
    closed_diff = (full.get("closed_primary") - wo_rep.get("closed_primary")
                   if full.get("closed_primary") is not None and wo_rep.get("closed_primary") is not None
                   else None)
    pen_wo = wo_rep.get("penetrating_object_counts") or []
    pen_full = full.get("penetrating_object_counts") or []
    pen_diff = (statistics.mean([a - b for a, b in zip(pen_wo, pen_full)])
                if len(pen_wo) == len(scenes) and len(pen_full) == len(scenes)
                else None)
    repair_worse = bool(
        (closed_diff is not None and closed_diff >= g["wo_repair_vs_full"]["closed_diff_min_pp"])
        or (pen_diff is not None and pen_diff >= g["wo_repair_vs_full"]["penetrating_object_diff_per_scene_mean_min"]))
    f5_hard = bool(
        obj_diff is not None and obj_diff >= g["full_minus_wo_fitting_obj_at_25"]["hard_min"]
        and repair_worse
        and delta is not None and delta < 0.0)
    summary = {
        "stage": "phase9_p5",
        "run_root": str(root),
        "arms": aggregates,
        "per_scene": scene_data,
        "full_minus_wo_fitting_obj_at_25": obj_diff,
        "full_minus_wo_repair_closed_pp": closed_diff,
        "wo_repair_minus_full_penetrating_objects_per_scene": pen_diff,
        "wo_repair_measurably_worse": repair_worse,
        "v1_delta_full_minus_w_o_both_pp": delta,
        "v1_delta_convention": "full - w/o_both",
        "v1_delta_sign_negative": bool(delta is not None and delta < 0.0),
        "v1_delta_abs_ge_20pp": bool(delta is not None and abs(delta) >= 20.0),
        "F5_hard_pass": f5_hard,
        "F5_gates": g,
    }
    _write(root / "ablation_summary.json", summary)
    print(f"[p5-eval] obj full-wo_fit={obj_diff} repair_worse={repair_worse} "
          f"(closed_diff={closed_diff}, pen_diff={pen_diff}) "
          f"v1_delta={delta} F5_hard={f5_hard}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
