#!/usr/bin/env python3
"""Phase 18 CP0b once-only retest on the feasible layer (7 scenes).

Design ruling 2026-12-27: after the >=5% significant-component bug fix, rerun
CP0b on the feasible layer (scenes with scale-aligned cross-view depth median
<= 8 cm: layout02/04/05/06/07/09/10) plus the completion-benefit judgement
(visible-only mesh centre vs full completed mesh centre vs GT centre; SAM mask
point centroid vs GT visible points centroid).  Release rule:

  CP0b retest (feasible layer): coverage A >= 0.50, residual median <= 8 cm,
  wall <= 20 min/scene, AND completion judgement not harmful (neutral or
  beneficial) -> release layered P1/P2 full two-state; else branch S3/stop.

    tools/run.sh python tools/phase18/cp0b_retest.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DATA_ROOT = Path("/mnt/E/pixel2sim")
RUNS_P18 = DATA_ROOT / "runs_p18"
CENSUS = RUNS_P18 / "p0" / "depth_consistency_census.json"
DEFAULT_OUT_ROOT = RUNS_P18 / "p0" / "prototype_gate_retest"
DEFAULT_OUT = RUNS_P18 / "p0" / "cp0b_retest_judgement.json"
CP0B_COVERAGE_MIN = 0.50
CP0B_RESIDUAL_MAX_M = 0.08
CP0B_WALL_MAX_S = 1200.0


def _now() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-root", default=str(DEFAULT_OUT_ROOT))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)
    from tools.phase18.prototype_gate import run_scene

    census = json.loads(CENSUS.read_text(encoding="utf-8"))
    feasible = list(census["summary"]["feasible_scenes"])
    out_root = Path(args.out_root)
    summaries = []
    for scene in feasible:
        print(f"[cp0b-retest] scene {scene}: start", flush=True)
        summaries.append(run_scene(scene, out_root))
        print(f"[cp0b-retest] scene {scene}: done wall="
              f"{summaries[-1]['wall_s']}s", flush=True)
    eligible = sum(s["eligible_gt_instances"] for s in summaries)
    cov_a = (sum(s["coverage_a_count"] for s in summaries) / eligible
             if eligible else 0.0)
    cov_b = (sum(s["coverage_b_count"] for s in summaries) / eligible
             if eligible else 0.0)
    res_vals = [s["depth_residual_median_m"] for s in summaries
                if s["depth_residual_median_m"] is not None]
    residual_median = float(np.median(res_vals)) if res_vals else None
    max_wall = max((s["wall_s"] for s in summaries), default=0.0)
    med_delta = None
    deltas = []
    for s in summaries:
        for row in (s.get("completion_judgement") or {}).get("rows") or []:
            if row.get("completion_center_delta_m") is not None:
                deltas.append(float(row["completion_center_delta_m"]))
    if deltas:
        med_delta = float(np.median(deltas))
    if med_delta is None:
        verdict = "no_completed_pairs"
        completion_ok = True
    elif med_delta > 0.01:
        verdict = "completion_harmful"
        completion_ok = False
    elif med_delta < -0.01:
        verdict = "completion_beneficial"
        completion_ok = True
    else:
        verdict = "completion_neutral"
        completion_ok = True
    cp0b_pass = bool(
        cov_a >= CP0B_COVERAGE_MIN
        and residual_median is not None
        and residual_median <= CP0B_RESIDUAL_MAX_M
        and max_wall <= CP0B_WALL_MAX_S)
    released = bool(cp0b_pass and completion_ok)
    payload = {
        "stage": "phase18_cp0b_retest_judgement",
        "generated_at": _now(),
        "feasible_scenes": feasible,
        "scenes": summaries,
        "aggregate": {
            "eligible_gt_instances": eligible,
            "coverage_a": cov_a,
            "coverage_b": cov_b,
            "depth_residual_median_m": residual_median,
            "depth_residual_median_cm": (residual_median * 100.0
                                         if residual_median is not None
                                         else None),
            "max_scene_wall_s": round(max_wall, 2),
            "n_completed_pairs": len(deltas),
            "median_completion_center_delta_m": med_delta,
            "n_completed_closer_to_gt": int(sum(1 for d in deltas if d < 0)),
            "n_completed_farther_from_gt": int(sum(1 for d in deltas if d > 0)),
            "completion_verdict": verdict,
        },
        "thresholds": {
            "cp0b_coverage_a_min": CP0B_COVERAGE_MIN,
            "cp0b_residual_median_max_m": CP0B_RESIDUAL_MAX_M,
            "cp0b_wall_max_s": CP0B_WALL_MAX_S,
            "completion_harmful_median_delta_m": 0.01,
        },
        "cp0b_retest_passed": cp0b_pass,
        "completion_not_harmful": completion_ok,
        "release_decision": ("release_layered_full_run" if released
                             else "stop_or_branch_S3"),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                              default=float) + "\n", encoding="utf-8")
    print(json.dumps({k: payload[k] for k in (
        "aggregate", "cp0b_retest_passed", "completion_not_harmful",
        "release_decision")}, indent=1))
    return 0 if released else 1


if __name__ == "__main__":
    raise SystemExit(main())
