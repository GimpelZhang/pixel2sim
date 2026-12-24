#!/usr/bin/env python3
"""Phase 9 P8: assemble final_gate input values from task summaries.

Reads the per-task summary artifacts under ``runs_p9`` and writes
``runs_p9/final_gate_inputs.json``; then evaluates the frozen gate config via
``tools/phase9/final_gate.py`` to produce ``runs_p9/final_gate.json``.

    python3 tools/phase9/collect_gate_inputs.py
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_RUNS = Path("/mnt/E/pixel2sim/runs_p9")


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def collect(runs_root: Path = DEFAULT_RUNS,
            repo_root: Path = ROOT) -> dict[str, Any]:
    f1s = _read(runs_root / "p1" / "measure_loop_summary.json")
    f2s = _read(runs_root / "p3" / "deep_orchestration_summary.json")
    f3s = _read(runs_root / "p2" / "joint_repair_summary.json")
    f4s = _read(runs_root / "p4" / "appearance_summary.json")
    f5s = _read(runs_root / "p3" / "ablation_summary.json")
    f6s = _read(runs_root / "p6" / "real_photos_summary.json")
    f7_judge = _read(runs_root / "p7" / "official_judge_summary.json")
    f7_comm = _read(runs_root / "p7" / "v1_community_check.json")
    audit = _read(runs_root / "p4" / "clean_render_audit.json")
    pin = _read(repo_root / "docs" / "phase9" / "dinov3_weights.json")
    f1 = {
        "fallback_fraction": f1s.get("fallback_fraction"),
        "obj_at_25": f1s.get("obj_at_25"),
        "pair_at_10cm": f1s.get("pair_at_10cm"),
        "ocd_cm": f1s.get("ocd_cm"),
        "remeasure_unit_and_injection_passed": bool(f1s.get("injection_ok")),
    } if f1s else {}
    f2 = {
        "obj_at_25": f2s.get("obj_at_25"),
        "pair_at_10cm": f2s.get("pair_at_10cm"),
        "ocd_cm": f2s.get("ocd_cm"),
        "calls_per_scene_max": f2s.get("calls_per_scene_max"),
    } if f2s else {}
    f3 = {
        "scenes_with_union_penetrating_objects_le_1": f3s.get("scenes_with_union_penetrating_objects_le_1"),
        "ocd_not_rise_after_repair": f3s.get("ocd_not_rise_after_repair"),
        "scenes_with_zero_intra_object_self_intersection": f3s.get("scenes_with_zero_intra_object_self_intersection"),
        "ppen_rest_median_percent": f3s.get("ppen_rest_median_percent"),
        "ppen_union_pair_count_percent": f3s.get("ppen_union_pair_count_percent"),
        "negative_sample_false_repair": f3s.get("negative_sample_false_repair"),
    } if f3s else {}
    f4 = {
        "scene_dinov3": f4s.get("scene_dinov3"),
        "material_delta_e": f4s.get("material_delta_e_median"),
        "lighting_boundary_passed": f4s.get("lighting_boundary_passed"),
        "clean_render_asserted": f4s.get("clean_render_asserted"),
        "mllm_clean": f4s.get("mllm_clean_means") or {},
    } if f4s else {}
    arms = f5s.get("arms") or {}
    f5 = {
        "full_obj_at_25": (arms.get("full") or {}).get("obj_at_25"),
        "w_o_fitting_obj_at_25": (arms.get("w_o_fitting") or {}).get("obj_at_25"),
        "full_minus_wo_repair_closed_pp": f5s.get("full_minus_wo_repair_closed_pp"),
        "v1_full_mean_percent": (arms.get("full") or {}).get("ppen_v1_mean"),
        "v1_w_o_both_mean_percent": (arms.get("w_o_both") or {}).get("ppen_v1_mean"),
    } if f5s else {}
    f6_boundary = f6s.get("boundary") or {}
    f6 = {
        "ycb_c5_passed": f6s.get("ycb_c5_passed"),
        "lighting_boundary_passed": (f6s.get("lighting_boundary_passed")
                                     if f6s.get("lighting_boundary_passed") is not None
                                     else f6_boundary.get("lighting_boundary_passed")),
        "executability_percent": f6s.get("executability_percent"),
    } if f6s else {}
    f7 = {
        "official_judge_completed": f7_judge.get("completed"),
        "official_judge_model": f7_judge.get("judge_model"),
        "official_judge_equivalent_completed": False,
        "dinov3_weight_consistency_verified": bool(pin.get("consistency_verified")),
        "v1_community_check_recorded": bool(f7_comm.get("recorded")),
        "clean_render_audit": {
            "geometry_clean": audit.get("geometry_clean"),
            "texture_clean": audit.get("texture_clean"),
            "passed": audit.get("passed"),
        },
    } if (f7_judge or pin or f7_comm or audit) else {}
    return {"F1": f1, "F2": f2, "F3": f3, "F4": f4, "F5": f5, "F6": f6, "F7": f7}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs-root", default=str(DEFAULT_RUNS))
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)
    runs_root = Path(args.runs_root)
    inputs = collect(runs_root)
    out = Path(args.out) if args.out else runs_root / "final_gate_inputs.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(inputs, indent=2, ensure_ascii=False, default=float) + "\n",
                   encoding="utf-8")
    print(f"WROTE {out}")
    from tools.phase9.final_gate import main as gate_main
    return gate_main(["--summary", str(out),
                      "--out", str(runs_root / "final_gate.json")])


if __name__ == "__main__":
    raise SystemExit(main())
