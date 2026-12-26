#!/usr/bin/env python3
"""Phase 15 P5 follow-up (CP2 design ruling): re-solve v11 scenes with the
fixed object-pair aggregation in ``solve_scene_distance`` and re-score.

Zero model calls: planning/measurement caches are untouched; only the
deterministic exact-geometry repair + score + appearance/boundary re-evaluation
run on the existing v11 scenes.

Writes ``runs_p15/p5/collision_fix_resolve_report.json`` preserving the
pre-fix repair/report artifacts as ``*_pre_aggregation_fix.json``.

    python3 tools/phase15/resolve_v11_after_solver_fix.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.phase15.real_v11_run import (  # noqa: E402
    P5_OUT, RUN_ROOT, SCENES, _read, _write, stage_appearance,
    stage_boundary, stage_score)

MAX_BUGFIX_ROUNDS = 3


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-rounds", type=int, default=MAX_BUGFIX_ROUNDS)
    args = parser.parse_args(argv)
    from p2s.scene.collision_solve import solve_scene_distance

    pre_repair = _read(P5_OUT / "repair_report_pre_aggregation_fix.json")
    report: dict[str, Any] = {
        "stage": "phase15_p5_solver_aggregation_fix_resolve",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "authority": ("CP2 p2s_design ruling: fix solve_scene_distance "
                      "object-pair aggregation (min over body pairs) and "
                      "re-solve/re-score existing v11 scenes; zero model calls"),
        "max_bugfix_rounds": int(args.max_rounds),
        "scenes": {},
        "model_calls": 0,
    }
    for scene in SCENES:
        run_dir = RUN_ROOT / scene
        if not (run_dir / "scene" / "scene.xml").exists():
            report["scenes"][scene] = {"error": "missing run"}
            continue
        rounds = []
        prev_viol = None
        last = {}
        anchor = {}
        for obj_dir in sorted(p for p in (run_dir / "objects").iterdir()
                              if p.is_dir()):
            fit = _read(obj_dir / "fit.json")
            pose = (fit.get("pose") or {}).get("xyz")
            if pose:
                anchor[obj_dir.name] = pose
        for round_index in range(1, int(args.max_rounds) + 1):
            res = solve_scene_distance(run_dir, apply=True, max_iters=40,
                                       tol_m=0.002, trust_anchor=anchor)
            last = res
            rounds.append({
                "round": round_index,
                "initial_violations": res.get("initial_violations"),
                "final_violations": res.get("final_violations"),
                "initial_min_distance_m": res.get("initial_min_distance_m"),
                "final_min_distance_m": res.get("final_min_distance_m"),
                "n_steps": res.get("n_steps"),
                "deltas": res.get("deltas"),
            })
            final_viol = res.get("final_violations")
            if final_viol in (0, None) or final_viol == prev_viol:
                break
            prev_viol = final_viol
        previous_buggy_rounds = int(
            ((pre_repair.get("scenes") or {}).get(scene) or {}).get("rounds") or 0)
        report["scenes"][scene] = {
            "bugfix_rounds": len(rounds),
            "previous_buggy_rounds_preserved": previous_buggy_rounds,
            "round_log": rounds,
            "final_violations": last.get("final_violations"),
            "final_min_distance_m": last.get("final_min_distance_m"),
        }
        print(f"[v11-resolve] {scene}: bugfix rounds={len(rounds)} "
              f"initial_violations={rounds[0].get('initial_violations') if rounds else None} "
              f"final_violations={last.get('final_violations')} "
              f"min_d={last.get('final_min_distance_m')}", flush=True)
    _write(P5_OUT / "collision_fix_resolve_report.json", report)
    # Re-score all scenes from the repaired scene.xml (no model calls).
    stage_score(SCENES, "score_report_fixed.json")
    # Geometry changed -> re-evaluate appearance + boundary (no model calls).
    stage_appearance(SCENES)
    stage_boundary(SCENES)
    from tools.phase15.real_v11_eval import main as eval_main
    eval_main([])
    summary = _read(P5_OUT / "real_v11_summary.json")
    report["after_fix"] = {
        "ycb_c5_passed": summary.get("ycb_c5_passed"),
        "c5_flags": summary.get("c5_flags"),
        "material_delta_e_real": summary.get("material_delta_e_real"),
        "lighting_boundary_all_scenes_passed": summary.get(
            "lighting_boundary_all_scenes_passed"),
        "calibrated_scenes": summary.get("calibrated_scenes"),
    }
    _write(P5_OUT / "collision_fix_resolve_report.json", report)
    print(json.dumps(report["after_fix"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
