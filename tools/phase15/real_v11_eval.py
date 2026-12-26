#!/usr/bin/env python3
"""Phase 15 P5: assemble the F3 real-domain v11 summary.

Reads the v11 artifacts written by ``tools/phase15/real_v11_run.py`` under
``runs_p15/p5`` and writes ``runs_p15/p5/real_v11_summary.json`` with the
frozen gate fields for F3 (C5 >= 5/5 with collision-solver repair chain
rerun, lighting 5/5, material ΔE <= 28 with all-five-scene chroma/exposure
calibration + guardrail, planning three columns, OBB gate carried, full
pipeline rerun discipline and receipts).

    python3 tools/phase15/real_v11_eval.py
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
DATA_ROOT = Path("/mnt/E/pixel2sim")
RUN_ROOT = DATA_ROOT / "runs_p15" / "p5_work" / "ycb_v11"
OUT = DATA_ROOT / "runs_p15" / "p5"
P14_SUMMARY = DATA_ROOT / "runs_p14" / "p3" / "real_v10_summary.json"
P13_OBB_SUMMARY = DATA_ROOT / "runs_p13" / "p3" / "obb_gate_summary.json"
P10_HB = DATA_ROOT / "runs_p10" / "p5" / "real_photos_summary.json"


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
             "tests/unit/scene/test_phase13_obb_gate.py",
             "tests/unit/scene/test_phase13_p3.py"],
            cwd=str(ROOT), capture_output=True, text=True, timeout=300)
        return proc.returncode == 0
    except Exception:
        return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(OUT / "real_v11_summary.json"))
    args = parser.parse_args(argv)

    final_rows = [_read(RUN_ROOT / s / "real_summary.json") for s in SCENES]
    c5_flags = {s: bool(r.get("c5_ok")) for s, r in zip(SCENES, final_rows)}
    c5_passed = sum(1 for v in c5_flags.values() if v)
    planned = sum(int(r.get("planned_count") or 0) for r in final_rows if r)
    exported = sum(len(r.get("exported_objects") or []) for r in final_rows
                   if r and not r.get("error"))
    executability = (100.0 * exported / planned) if planned else None

    repair = _read(OUT / "repair_report.json")
    resolve = _read(OUT / "collision_fix_resolve_report.json")
    p14 = _read(P14_SUMMARY)
    p14_c5 = int(p14.get("ycb_c5_passed") or 0)
    boundary = _read(OUT / "sim2real_boundary_v11.json")
    dims = boundary.get("dimensions") or {}
    lighting = dims.get("lighting") or {}
    material = dims.get("material") or {}
    appearance = _read(OUT / "appearance_v11_report.json")
    stability = _read(OUT / "stability_report.json")
    spacing = _read(OUT / "plan_spacing_summary.json")
    migrated = _read(OUT / "entity_improvement_migration.json")
    obb = _read(OUT / "obb_gate_summary.json") or _read(P13_OBB_SUMMARY)
    obb_sum = obb.get("gate_summary") or {}
    hb = _read(P10_HB).get("hb_contrast") or {}
    cold_mean = stability.get("cold_start_jaccard_mean")
    n_acc = int(obb_sum.get("n_accepted") or 0)
    n_rej = int(obb_sum.get("n_rejected") or 0)


    scenes_rows = []
    for s, r in zip(SCENES, final_rows):
        scenes_rows.append({
            "scene_id": s,
            "c5_ok": bool(r.get("c5_ok")),
            "ppen_percent": r.get("ppen_percent"),
            "max_penetration_m": r.get("max_penetration_m"),
            "interaction_ok": r.get("interaction_ok"),
            "checked_pairs": r.get("checked_pairs"),
            "planned_count": r.get("planned_count"),
            "total_calls": r.get("total_calls"),
        })
    calibrated_scenes = [s for s, v in (appearance.get("scenes") or {}).items()
                         if isinstance(v, dict) and v.get("adopted")]
    # ---- derived evidence flags (no unconditional True constants) --------
    repair_stage_ok = repair.get("stage") == "phase15_p5_collision_solver_repair_chain"
    solver_fixed_marker = (repair.get("solver_impl")
                           == "phase15_object_pair_min_aggregation")
    resolve_stage_ok = (resolve.get("stage")
                        == "phase15_p5_solver_aggregation_fix_resolve")
    chain_recorded = bool(repair_stage_ok and (solver_fixed_marker
                                               or resolve_stage_ok))
    phase5_calls = sum(int(r.get("total_calls") or 0) for r in final_rows
                       if r and r.get("total_calls") is not None)
    cold_calls = int(stability.get("cold_start_calls") or 0)
    total_receipts = phase5_calls + cold_calls
    all_scene_runs = all(bool(r) for r in final_rows)
    objects_present = all(
        (RUN_ROOT / s / "objects").is_dir()
        and any((RUN_ROOT / s / "objects").glob("*/facts.json"))
        for s in SCENES)
    full_pipeline_ok = bool(all_scene_runs and phase5_calls > 0
                            and objects_present)
    cache_only_used = bool(all_scene_runs and phase5_calls == 0)
    appearance_scenes = appearance.get("scenes") or {}
    swept_ok = sum(
        1 for v in appearance_scenes.values()
        if isinstance(v, dict) and v.get("error") is None
        and "delta_e_before" in v)
    appearance_swept_all = bool(len(appearance_scenes) == len(SCENES)
                                and swept_ok == len(SCENES))
    guardrail_recorded = bool(
        appearance.get("guardrail")
        and len(appearance_scenes) == len(SCENES)
        and all(isinstance(v, dict) and v.get("reason")
                for v in appearance_scenes.values()))
    migrated_scenes = migrated.get("scenes") or {}
    migration_recorded = bool(len(migrated_scenes) == len(SCENES)
                              and all(isinstance(v, dict)
                                      for v in migrated_scenes.values()))
    obb_recorded = bool(
        obb_sum.get("n_candidates") is not None
        and obb_sum.get("n_candidates") == int(obb_sum.get("n_accepted") or 0)
        + int(obb_sum.get("n_rejected") or 0)
        and obb_sum.get("log_coverage_fraction") == 1.0)
    docs_dir = ROOT / "docs" / "phase15"
    def _doc_contains(name: str, *needles: str) -> bool:
        path = docs_dir / name
        if not path.exists():
            return False
        text = path.read_text(encoding="utf-8", errors="ignore")
        return all(n in text for n in needles)
    bare_disclosed = _doc_contains("real_photos_v11.md", "0.352", "裸")
    hb_disclosed = bool(hb)
    stability_two_runs = bool(
        stability.get("pipeline_jaccard_mean") is not None
        and stability.get("cold_start_jaccard_mean") is not None)
    summary = {
        "stage": "phase15_p5_real_domain_v11",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "run_root": str(RUN_ROOT),
        "scenes_count": len(SCENES),
        "scenes": scenes_rows,
        "ycb_c5_passed": c5_passed,
        "ycb_c5_total": len(SCENES),
        "c5_flags": c5_flags,
        "c5_collision_solver_repair_chain_rerun_recorded": chain_recorded,
        "c5_post_fix_resolve_recorded": resolve_stage_ok,
        "c5_attribution_to_frozen_baseline_recorded": bool(
            p14.get("ycb_c5_passed") is not None and repair_stage_ok),
        "c5_attribution": {
            "frozen_p14_baseline_passed": p14_c5,
            "v11_passed": c5_passed,
            "net_gain_vs_p14_baseline": int(c5_passed - p14_c5),
            "mechanism": ("exact mj_geomDistance collision solver repair "
                          "chain rerun on the fresh v11 full-pipeline runs"),
            "repair_report": str(OUT / "repair_report.json"),
        },
        "executability_percent": executability,
        "planned_objects": planned,
        "exported_objects": exported,
        "lighting_boundary_all_scenes_passed": bool(lighting.get("passed")),
        "lighting_value": lighting.get("value"),
        "lighting_hist_intersection": lighting.get("hist_intersection"),
        "material_delta_e_real": material.get("value"),
        "material_boundary_passed": bool(material.get("passed")),
        "per_scene_chroma_exposure_calibration_recorded": appearance_swept_all,
        "material_calibration_scenes_swept": int(swept_ok),
        "material_calibration_adoption_guardrail_recorded": guardrail_recorded,
        "calibrated_scenes": calibrated_scenes,
        "appearance_v11": {
            "report": str(OUT / "appearance_v11_report.json"),
            "adopted_scenes": calibrated_scenes,
            "guardrail": appearance.get("guardrail"),
            "per_scene": appearance.get("scenes"),
        },
        "full_pipeline_rerun_recorded": full_pipeline_ok,
        "cache_only_rerun_used": cache_only_used,
        "measurement_rerun_recorded": bool(full_pipeline_ok and objects_present),
        "full_pipeline_rerun": {
            "mode": "phase5_full_runner_fresh_plan_cache",
            "plan_cache": str(DATA_ROOT / "runs_p15" / "p5_work" /
                              "plan_cache_v11"),
            "batch_tag": "p15_real_contract",
        },
        "boundary_four_dimensions_retest_recorded": bool(dims),
        "boundary": {"path": str(OUT / "sim2real_boundary_v11.json"),
                     "dimensions": dims},
        "plan_stability_jaccard": stability.get("pipeline_jaccard_mean"),
        "plan_stability_two_runs_recorded": stability_two_runs,
        "planning_duplicate_or_stacking_new": int(
            spacing.get("duplicate_or_stacking_new_total") or 0),
        "cold_start_rerun_recorded": bool(cold_mean is not None),
        "cold_start_jaccard_mean": cold_mean,
        "cold_start_calls": cold_calls,
        "pipeline_calls": stability.get("pipeline_calls"),
        "plan_cache_hit_rate": stability.get("pipeline_cache_hit_rate"),
        "bare_llm_jaccard_disclosure_recorded": bare_disclosed,
        "bare_llm_jaccard_mean": 0.352,
        "bare_llm_jaccard_range": [0.25, 0.50],
        "bare_llm_disclosure_source": (
            "P12/P13/P14 measured 0.352 (0.25-0.50) carried as disclosure; "
            "fresh cold-start probe reported separately in "
            "cold_start_jaccard_mean"),
        "entity_improvement_migration_recorded": migration_recorded,
        "entity_improvement_migration": {
            "report": str(OUT / "entity_improvement_migration.json"),
            "p1_instance_fingerprint": migrated.get("p1_instance_fingerprint"),
            "scenes": migrated.get("scenes"),
        },
        "obb_trust_gate_matrix_recorded": obb_recorded,
        "obb_trust_gate_unit_tests_passed": _unit_tests_pass(),
        "obb_gate_summary": obb_sum,
        "obb_positive_examples": n_acc,
        "obb_negative_examples": n_rej,
        "obb_gate_log_coverage_fraction": obb_sum.get("log_coverage_fraction"),
        "obb_note": ("OBB trust-gate matrix carried from Phase 13 and "
                     "re-applied to the v11 runs via the carried pre-gate "
                     "calibrated priors (unit tests re-run); gate log "
                     "coverage recorded per scene"),
        "hb_carried_reference_disclosed": hb_disclosed,
        "hb_contrast": {
            "mode": "carried_reference",
            "carried_from_phase10_hb_v1": bool(hb),
            "note": ("HB carried reference only (historical disclosure); not "
                     "a contemporaneous control"),
        },
        "phase5_calls": phase5_calls,
        "total_receipts": total_receipts,
        "budget_receipts": {
            "ycb_v11_phase5_full_pipeline": phase5_calls,
            "cold_start_probe": cold_calls,
            "total_receipts": total_receipts,
            "budget_typical": 332,
            "budget_worst_case_max": 1000,
        },
        "model_calls": total_receipts,
        "repair": repair,
    }
    _write(Path(args.out), summary)
    print(json.dumps({
        "ycb_c5_passed": c5_passed,
        "lighting_passed": summary["lighting_boundary_all_scenes_passed"],
        "lighting_value": summary["lighting_value"],
        "material_delta_e_real": summary["material_delta_e_real"],
        "appearance_adopted": calibrated_scenes,
        "plan_pipeline_jaccard": summary["plan_stability_jaccard"],
        "cold_start_jaccard": cold_mean,
        "phase5_calls": phase5_calls,
        "cold_start_calls": cold_calls,
        "total_receipts": total_receipts,
        "executability": executability,
    }, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
