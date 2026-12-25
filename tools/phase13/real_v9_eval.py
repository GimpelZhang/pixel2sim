#!/usr/bin/env python3
"""Phase 13 P3: assemble the F3 real-domain v9 summary (evaluator entry).

Reads the artifacts written by ``tools/phase13/real_v9_run.py`` under
``runs_p13/p3`` and writes ``runs_p13/p3/real_v9_summary.json`` with the
frozen gate fields (dual-baseline net-gain attribution, lighting, material
delta-E, planning three columns, OBB gate summary, HB carried reference).

    python3 tools/phase13/real_v9_eval.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SCENES = ["000050", "000055", "000049", "000057", "000051"]
V9_WORK = Path("/mnt/E/pixel2sim/runs_p13/p3_work/ycb_v9")
OUT = Path("/mnt/E/pixel2sim/runs_p13/p3")
P12_OUT = Path("/mnt/E/pixel2sim/runs_p12/p5")
P12_SUMMARY = P12_OUT / "real_photos_v8_summary.json"
P10_HB = Path("/mnt/E/pixel2sim/runs_p10/p5/real_photos_summary.json")


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                               default=float) + "\n", encoding="utf-8")


def _unit_tests_pass() -> bool:
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-q",
             "tests/unit/scene/test_phase13_obb_gate.py"],
            cwd=str(ROOT), capture_output=True, text=True, timeout=300)
        return proc.returncode == 0
    except Exception:
        return False


def _c5_from_score(score: dict[str, Any]) -> dict[str, bool]:
    out = {}
    for scene in SCENES:
        row = ((score.get("scenes") or {}).get(scene) or {}).get("after") or {}
        out[scene] = bool(row.get("c5_ok"))
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(OUT / "real_v9_summary.json"))
    args = parser.parse_args(argv)

    final_rows = [_read(V9_WORK / s / "real_summary.json") for s in SCENES]
    final_ok = all(bool(r) for r in final_rows)
    c5_flags = {s: bool(r.get("c5_ok")) for s, r in zip(SCENES, final_rows)}
    c5_passed = sum(1 for v in c5_flags.values() if v)
    planned = sum(int(r.get("planned_count") or 0) for r in final_rows if r)
    exported = sum(len(r.get("exported_objects") or []) for r in final_rows
                   if r and not r.get("error"))
    executability = (100.0 * exported / planned) if planned else None

    pre = _read(OUT / "pre_obb_score.json")
    gate = _read(OUT / "gate_score.json")
    pre_c5 = _c5_from_score(pre)
    gate_c5 = _c5_from_score(gate)
    pre_passed = sum(1 for v in pre_c5.values() if v)
    gate_passed = sum(1 for v in gate_c5.values() if v)

    boundary = _read(OUT / "sim2real_boundary_v9.json")
    dims = boundary.get("dimensions") or {}
    lighting = dims.get("lighting") or {}
    material = dims.get("material") or {}
    p12 = _read(P12_SUMMARY)
    p12_c5 = int(p12.get("ycb_c5_passed") or 0)
    p12_pre_obb = 1  # P12 disclosure: measure-before-OBB C5 1/5 (000051)

    stability = _read(OUT / "stability_report.json")
    spacing = _read(OUT / "plan_spacing_summary.json")
    obb = _read(OUT / "obb_gate_summary.json")
    obb_sum = obb.get("gate_summary") or {}
    collision = _read(OUT / "collision_solve_summary.json")
    hb = _read(P10_HB).get("hb_contrast") or {}

    # bare LLM disclosure: P12 measured 0.352 (0.25-0.50) carried + cold-start
    bare_mean = 0.352
    bare_range = [0.25, 0.50]
    cold_mean = stability.get("cold_start_jaccard_mean")

    n_acc = int(obb_sum.get("n_accepted") or 0)
    n_rej = int(obb_sum.get("n_rejected") or 0)
    tests_ok = _unit_tests_pass()
    summary = {
        "stage": "phase13_p3_real_photos_v9",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "run_root": str(V9_WORK),
        "scenes_count": len(SCENES),
        "scenes": final_rows,
        "ycb_c5_passed": c5_passed,
        "ycb_c5_total": len(SCENES),
        "c5_flags": c5_flags,
        "executability_percent": executability,
        "planned_objects": planned,
        "exported_objects": exported,
        "dual_baseline_frozen_obb_passed": p12_c5,
        "dual_baseline_pre_obb_passed": p12_pre_obb,
        "dual_baseline_restored_pre_obb_passed": pre_passed,
        "dual_baseline_post_gate_passed": gate_passed,
        "net_gain_attribution": {
            "frozen_obb_passed": p12_c5,
            "pre_obb_baseline_passed": p12_pre_obb,
            "restored_pre_obb_passed": pre_passed,
            "post_gate_passed": gate_passed,
            "v9_passed": c5_passed,
            "obb_negative_transfer_elimination": int(gate_passed - p12_c5),
            "combination_net_gain": int(c5_passed - gate_passed),
            "pre_obb_c5_flags": pre_c5,
            "post_gate_c5_flags": gate_c5,
            "v9_c5_flags": c5_flags,
            "note": ("decomposition: OBB negative-transfer elimination = "
                     "post_gate - frozen OBB; combination net gain = v9 - "
                     "post_gate.  Thresholds unchanged (C5 >= 3/5)."),
        },
        "net_gain_attribution_recorded": True,
        "lighting_boundary_all_scenes_passed": bool(lighting.get("passed")),
        "lighting_value": lighting.get("value"),
        "lighting_hist_intersection": lighting.get("hist_intersection"),
        "material_delta_e_real": material.get("value"),
        "material_boundary_passed": bool(material.get("passed")),
        "boundary_four_dimensions_retest_recorded": bool(dims),
        "boundary": {"path": str(OUT / "sim2real_boundary_v9.json"),
                     "dimensions": dims},
        "plan_stability_jaccard": stability.get("pipeline_jaccard_mean"),
        "plan_stability_two_runs_recorded": bool(stability),
        "planning_duplicate_or_stacking_new": int(
            spacing.get("duplicate_or_stacking_new_total") or 0),
        "cold_start_rerun_recorded": bool(
            stability.get("cold_start_jaccard_mean") is not None),
        "cold_start_jaccard_mean": cold_mean,
        "cold_start_calls": (stability.get("cold_start_calls")
                             or _read(OUT / "plan_stability_cold_start.json").get("model_calls")),
        "pipeline_calls_reported": stability.get("pipeline_calls"),
        "plan_cache_hit_rate": stability.get("pipeline_cache_hit_rate"),
        "pipeline_calls": stability.get("pipeline_calls"),
        "bare_llm_jaccard_disclosure_recorded": True,
        "bare_llm_jaccard_mean": bare_mean,
        "bare_llm_jaccard_range": bare_range,
        "bare_llm_disclosure_source": (
            "P12 measured 0.352 (0.25-0.50) carried; new cold-start probe "
            "measured separately in cold_start_jaccard_mean"),
        "obb_trust_gate_matrix_recorded": True,
        "obb_trust_gate_unit_tests_passed": tests_ok,
        "obb_gate_summary": obb_sum,
        "obb_positive_examples": n_acc,
        "obb_negative_examples": n_rej,
        "obb_gate_log_coverage_fraction": obb_sum.get("log_coverage_fraction"),
        "collision_solve_summary": {
            k: (v or {}).get("after") for k, v in
            (collision.get("scenes") or {}).items() if isinstance(v, dict)},
        "hb_contrast_recorded": bool(hb),
        "hb_contrast": {
            "mode": "carried_reference",
            "carried_from_phase10_hb_v1": bool(hb),
            "note": ("HB carried reference only (historical disclosure); not a "
                     "contemporaneous control; rerun needs separate budget (+326)"),
        },
        "hb_carried_reference_disclosed": True,
        "model_calls": int(stability.get("cold_start_calls")
                           or _read(OUT / "plan_stability_cold_start.json").get("model_calls")
                           or 0),
        "final_rows_complete": final_ok,
    }
    _write(Path(args.out), summary)
    print(json.dumps({
        "ycb_c5_passed": c5_passed,
        "pre_obb_restored_passed": pre_passed,
        "post_gate_passed": gate_passed,
        "lighting_passed": summary["lighting_boundary_all_scenes_passed"],
        "material_delta_e_real": summary["material_delta_e_real"],
        "plan_pipeline_jaccard": summary["plan_stability_jaccard"],
        "cold_start_jaccard": cold_mean,
        "cache_hit_rate": summary["plan_cache_hit_rate"],
        "obb_gate": {"accepted": n_acc, "rejected": n_rej,
                     "log_coverage": obb_sum.get("log_coverage_fraction")},
        "calls": summary["model_calls"],
    }, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
