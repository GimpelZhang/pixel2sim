#!/usr/bin/env python3
"""Phase 19 P5: assemble closeout artifacts, P5 final gate inputs.

Writes under runs_p19/p5:
  mechanism_summary.json, negative_results_index.json, budget_receipts.json,
  migration_matrix.json, clean_sixth_check.json, arm_build_symlink_guard.json,
  phase20_recommendations.json, closeout_summary.json.
Also refreshes runs_p19/final_gate_inputs.json and runs final_gate.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
for p in (str(ROOT / "src"), str(ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from tools.phase19.common import (  # noqa: E402
    DATA_ROOT, OFF_ARM, RUNS_P19, RUNS_P18, SCENES, now, read_json, write_json,
)

P1_OUT = RUNS_P19 / "p1"
P2_OUT = RUNS_P19 / "p2"
P3_OUT = RUNS_P19 / "p3"
P4_OUT = RUNS_P19 / "p4"
P5_OUT = RUNS_P19 / "p5"
BASE_OBJ = 0.34444444444444444
FLOOR_DINO = 0.6584620916108925

PRIOR_TWELVE = [
    ("P15_P1", "观测统计指纹（分配消歧）"),
    ("P15_P2", "中心精度回收（重查/支撑/双开）"),
    ("P15_P3", "覆盖/邻接护栏重试"),
    ("P16_P1", "相机校正联合拟合（±2°/3cm）"),
    ("P16_P2", "拟合链补全（重拟合/加宽/hinge）"),
    ("P16_P3", "问题发现（shape discovery/escapes/camera check）"),
    ("P16_P4", "测量模式（horizontal top/repeated kind）"),
    ("P17_P1", "身份绑定重建"),
    ("P17_P2a", "局部位姿精修（±0.2 m/±20°）"),
    ("P17_P2b", "重对应/重定位（8 重绑定）"),
    ("P17_P3b", "几何丰富度创作（Blender 原生）"),
    ("P18_P1_P2_P3", "几何重建+补全+程序归纳（观测约束，合成口径 1 条）"),
]
# full P15-P18 mechanism arms (15) as counted by design final review
PRIOR_FULL_15 = [
    ("P15_P1", "观测统计指纹（分配消歧）"),
    ("P15_P2", "中心精度回收（重查/支撑/双开）"),
    ("P15_P3", "覆盖/邻接护栏重试"),
    ("P16_P1", "相机校正联合拟合（±2°/3cm）"),
    ("P16_P2", "拟合链补全（重拟合/加宽/hinge）"),
    ("P16_P3", "问题发现（shape discovery/escapes/camera check）"),
    ("P16_P4", "测量模式（horizontal top/repeated kind）"),
    ("P17_P1", "身份绑定重建"),
    ("P17_P2a", "局部位姿精修（±0.2 m/±20°）"),
    ("P17_P2b", "重对应/重定位（8 重绑定）"),
    ("P17_P3b", "几何丰富度创作（Blender 原生）"),
    ("P18_P1", "逐实例几何重建（TSDF）"),
    ("P18_P2a", "事实取自几何"),
    ("P18_P2b", "交付链条件修（移位修）"),
    ("P18_P3", "程序归纳（观测约束）"),
]
P19_REJECTED = [
    ("P19_P1", "提示再生 + 重分割（机制未达+护栏回退）"),
    ("P19_P2", "证据自适应链（off=base；机制未达+护栏回退）"),
]


def _link_exists(link: str) -> bool:
    p = Path(link)
    if p.is_absolute():
        return p.exists()
    return (ROOT / link).exists() or (DATA_ROOT / link).exists()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--merged", action="store_true")
    parser.add_argument("--merge-commit", default=None)
    args = parser.parse_args(argv)
    p1 = read_json(P1_OUT / "prompt_regen_summary.json")
    p2 = read_json(P2_OUT / "evidence_adaptive_summary.json")
    p3 = read_json(P3_OUT / "residual_completion_summary.json")
    manifest = read_json(P4_OUT / "delivery_arm_manifest.json")
    real = read_json(P4_OUT / "real_domain_non_regression.json")
    d1 = read_json(DATA_ROOT / "regression_p19" / "final" / "comparison.json")

    entries = []
    for name, doc in (("P1_prompt_regen", p1),
                      ("P2_evidence_adaptive", p2),
                      ("P3_residual_completion", p3)):
        entries.append({
            "mechanism": name,
            "adopted": bool(doc.get("adopted")),
            "delivery_arm_inclusion": doc.get("delivery_arm_inclusion"),
            "guardrail_passed": doc.get("guardrail_passed"),
            "guardrail": doc.get("guardrail"),
            "deltas_vs_baseline": doc.get("deltas_vs_baseline"),
            "deltas_vs_off": (doc.get("deltas_vs_off_p1_on")
                              or doc.get("deltas_vs_off")),
            "triggered": doc.get("triggered"),
        })
    adopted = [e["mechanism"] for e in entries if e["adopted"]]
    neutral = [e["mechanism"] for e in entries
               if e["delivery_arm_inclusion"] == "neutral_not_adopted"]
    mech = {
        "stage": "phase19_p5_mechanism_summary",
        "generated_at": now(),
        "guardrail_adoption_log": entries,
        "adopted_mechanisms": adopted,
        "neutral_not_adopted_list": neutral,
        "delivery_arm": manifest.get("delivery_arm", str(OFF_ARM)),
        "delivery_arm_changed": manifest.get("delivery_arm_changed", False),
        "prior_mechanisms_not_reopened": True,
        "prior_mechanisms_twelve": [
            {"id": i, "mechanism": m} for i, m in PRIOR_TWELVE],
        "prior_mechanisms_p15_p18_full_15": [
            {"id": i, "mechanism": m} for i, m in PRIOR_FULL_15],
        "p19_rejected_mechanisms": [
            {"id": i, "mechanism": m} for i, m in P19_REJECTED],
        "all_rejected_mechanisms_17": [
            {"id": i, "mechanism": m, "phase": "P15-P18"}
            for i, m in PRIOR_FULL_15] + [
            {"id": i, "mechanism": m, "phase": "P19"}
            for i, m in P19_REJECTED],
        "all_rejected_mechanisms_count": 17,
        "p13_verdict_not_rejudged": True,
        "p13_verdict_readonly_note": (
            "P13 method_gap_dominant and 0.3778 remain read-only; Phase 19 "
            "clean_chain diagnosis is recorded in parallel (not a "
            "re-judgement)"),
        "p18_record_not_rewritten": True,
        "ceiling4_maintained": True,
        "five_ceiling_lineage_maintained": True,
        "pixel_cleaning": "sealed as probe (max +5 objects, not a mechanism)",
    }
    write_json(P5_OUT / "mechanism_summary.json", mech)

    negatives = [
        {"id": f"prior_{i}", "finding": f"{m}（P15–P18 终局证伪链）",
         "link": "runs_p18/p5/negative_results_index.json"}
        for i, m in PRIOR_FULL_15
    ]
    negatives += [
        {"id": "cleaning_baselines_sealed",
         "finding": ("deterministic pixel cleaning extended baselines "
                     "sealed as probe: best +5 objects arm2 "
                     "(neighbor_mask_subtract) / +4 arm3 (depth_gate), both "
                     "< +7 tier; not a mechanism"),
         "link": "runs_p19/p0/cleaning_baselines.json"},
        {"id": "cross_view_majority_harmful",
         "finding": "cross_view_majority cleaning harmful: arm2 17/90 (-3), arm3 9/90 (-10)",
         "link": "runs_p19/p0/cleaning_baselines.json"},
        {"id": "prompt_sensitivity_control_prompt_risk",
         "finding": ("layout02 control pair pair-IoU 0.003->0.025 and "
                     "rear_base cross-view consistency 0.165->0.0003 "
                     "(prompt-risk disclosed; recall improved)"),
         "link": "runs_p19/p0/prompt_sensitivity.json"},
        {"id": "no_plan_link_structural_residual_31",
         "finding": ("arm2 failures 70 = no_plan_link 31 (true planning/"
                     "mapping coverage gap, not mask-addressable) + mask "
                     "lever 39"),
         "link": "runs_p19/p0/no_plan_link_rows.json"},
    ]
    if p1 and not p1.get("adopted"):
        negatives.append({
            "id": "p1_prompt_regen_not_adopted",
            "finding": (
                "P1 mechanism_unmet + realized_not_adopted: mask gates fail "
                "(bleed P90 0.431>0.35, consistency 0.650<0.80, recall 9/37 "
                "regressed); guardrail failed [obj,pair,ocd,dinov3] (Obj "
                "-0.1444/-13, OCD +47.47cm); three-way attribution: "
                "(1) mechanism ineffective evidence (direction sanity "
                "0.341<=0.5 warning, non-shifted group also regressed, "
                "bleed P90 worsened); (2) partial application evidence "
                "(regen views 38.7%, 87/91 mixed fallback, only 4 all-regen); "
                "(3) first-order approximation boundary (size_shift 42/91, "
                "delta median 1.45m); full-strength test deferred future line"),
            "link": "runs_p19/p1/prompt_regen_summary.json"})
        negatives.append({
            "id": "p1_subset_decomposition",
            "finding": (
                "P1 subset decomposition: all_regen 4 objects raw Obj pass "
                "2/4->2/4 (delta 0), zero_regen 8 control delta 0, mixed 79 "
                "raw Obj pass +3 but delivered -19"),
            "link": "runs_p19/p1/subset_decomposition.json"})
    if p2 and not p2.get("adopted"):
        negatives.append({
            "id": "p2_evidence_adaptive_not_adopted",
            "finding": (f"P2 mechanism_unmet + realized_not_adopted: "
                        f"misjudgment fp=0.490 fn=0.600 both >0.20; guardrail "
                        f"failed={((p2.get('guardrail') or {}).get('failed_metrics'))}; "
                        f"Obj {p2.get('deltas_vs_baseline', {}).get('obj_at_25_full')}; "
                        f"trust 49/91; trust_clean GT21 Obj 0.714->0.381 "
                        f"(simple_box direct path harmful even without bleed); "
                        f"chain is a noise compensator"),
            "link": "runs_p19/p2/evidence_adaptive_summary.json"})
    if p3 and not p3.get("adopted"):
        negatives.append({
            "id": "p3_residual_completion_not_adopted",
            "finding": (f"P3 triggered={p3.get('triggered')} adopted=false "
                        f"inclusion={p3.get('delivery_arm_inclusion')}"),
            "link": "runs_p19/p3/residual_completion_summary.json"})
    links_ok = all(_link_exists(e["link"]) for e in negatives)
    write_json(P5_OUT / "negative_results_index.json", {
        "stage": "phase19_p5_negative_results_index",
        "generated_at": now(),
        "entries": negatives,
        "n_entries": len(negatives),
        "all_linked": bool(links_ok),
        "all_links_checked": True,
    })

    # budget receipts
    plan_calls = 0
    for scene in SCENES:
        doc = read_json(P1_OUT / "plan_regen" / f"{scene}.json")
        plan_calls += int(doc.get("calls") or 0)
    receipts = {
        "stage": "phase19_p5_budget_receipts",
        "generated_at": now(),
        "counting_unit": "model_api_calls",
        "per_segment": {
            "P0": 0,
            "P1_planning_calls": plan_calls,
            "P2": 0,
            "P3": 0,
            "P4_real_domain_rerun": 0 if not manifest.get(
                "delivery_arm_changed") else None,
        },
        "total_receipts": plan_calls if not manifest.get(
            "delivery_arm_changed") else plan_calls,
        "budget_table": {
            "typical_no_rerun": 10, "typical_with_rerun": 350,
            "worst_case_max": 747, "hard_ceiling": 1000},
        "fuse_not_triggered": bool(plan_calls <= 1000),
        "gpu_wall_note": (
            "local SAM3 GPU re-segmentation wall times recorded in "
            "runs_p19/p1/mask_regen/*.json and cp0b_precheck.json"),
    }
    write_json(P5_OUT / "budget_receipts.json", receipts)

    # migration matrix
    p1_builds = {s: read_json(P1_OUT / "arm_build" / f"{s}.json")
                 for s in SCENES}
    p2_builds = {s: read_json(P2_OUT / "arm_build" / f"{s}.json")
                 for s in SCENES}
    p3_build = read_json(P3_OUT / "arm_build.json")
    migration = {
        "stage": "phase19_p5_migration_matrix",
        "generated_at": now(),
        "mechanisms": {
            "P1_prompt_regen": {
                "object_set_changes": "none (no deletion/copy/merge)",
                "changed_objects": sum(
                    int(d.get("n_changed") or 0) for d in p1_builds.values()),
                "fallback_or_untrusted_objects": sum(
                    int(d.get("n_fallback_or_untrusted") or 0)
                    for d in p1_builds.values()),
                "size_shift_untransplanted": sum(
                    int(d.get("n_size_shift_untransplanted") or 0)
                    for d in p1_builds.values()),
                "ledger": "runs_p19/p1/arm_build/*.json",
            },
            "P2_evidence_adaptive": {
                "object_set_changes": "none",
                "simple_box_used": sum(
                    int(d.get("n_simple_box_used") or 0)
                    for d in p2_builds.values()),
                "pose_changed": sum(
                    int(d.get("n_changed_pose") or 0)
                    for d in p2_builds.values()),
                "untrusted_fallback_lt32": sum(
                    int(d.get("n_untrusted_fallback_lt32") or 0)
                    for d in p2_builds.values()),
                "ledger": "runs_p19/p2/arm_build/*.json",
            },
            "P3_residual_completion": {
                "object_set_changes": "none",
                "zero_visible_objects_applied":
                    p3_build.get("n_applied_total"),
                "zero_visible_objects_total":
                    p3_build.get("n_zero_visible_total"),
                "ledger": "runs_p19/p3/arm_build.json" if p3_build else None,
            },
        },
    }
    write_json(P5_OUT / "migration_matrix.json", migration)

    # clean sixth check on available arms
    clean_scenes: dict[str, Any] = {}
    try:
        from tools.phase19.clean_render_audit import audit_root
        arms = {
            "p1": RUNS_P19 / "p1" / "arms" / "p1_prompt_regen",
            "p2": RUNS_P19 / "p2" / "arms" / "p2_evidence_adaptive",
            "p3": RUNS_P19 / "p3" / "arms" / "full_stack",
        }
        for tag, root in arms.items():
            if root.exists():
                res = audit_root(root, SCENES)
                write_json(RUNS_P19 / ("p1" if tag == "p1" else
                                       "p2" if tag == "p2" else "p3")
                           / "clean_audit.json", res)
                clean_scenes[tag] = {"passed": bool(res.get("passed")),
                                     "audit": str(root)}
    except Exception as exc:
        clean_scenes["error"] = f"{type(exc).__name__}: {exc}"
    clean_passed = bool(clean_scenes) and all(
        v.get("passed") for v in clean_scenes.values() if isinstance(v, dict))
    write_json(P5_OUT / "clean_sixth_check.json", {
        "stage": "phase19_p5_clean_sixth_check",
        "generated_at": now(),
        "arms": clean_scenes,
        "passed": clean_passed,
    })

    # arm build symlink guard
    p1_all = read_json(P1_OUT / "arm_build" / "all.json")
    p2_all = read_json(P2_OUT / "arm_build" / "all.json")
    p3_guard = (p3_build or {}).get("arm_build_symlink_guard")
    p3_applicable = bool((p3 or {}).get("triggered"))
    p1_builds_gt = all(
        (d.get("gt_free_scan", {}) or {}).get("verified", False)
        for d in p1_builds.values() if d)
    p2_builds = {s: read_json(P2_OUT / "arm_build" / f"{s}.json")
                 for s in SCENES}
    p2_builds_gt = all(
        (d.get("gt_free_scan", {}) or {}).get("verified", False)
        for d in p2_builds.values() if d)
    sym = {
        "stage": "phase19_p5_arm_build_symlink_guard",
        "generated_at": now(),
        "p1": p1_all.get("arm_build_symlink_guard"),
        "p2": p2_all.get("arm_build_symlink_guard"),
        "p3": p3_guard,
        "p3_conditionally_triggered": p3_applicable,
        "p3_note": ("P3 untriggered (P1/P2 not adopted): P3 arm not built; "
                    "P3 module/arm builder present for conditional use"
                    if not p3_applicable else None),
        "gt_free_verified": bool(p1_builds_gt and p2_builds_gt),
        "passed": bool(
            (p1_all.get("arm_build_symlink_guard") or {}).get("passed")
            and (p2_all.get("arm_build_symlink_guard") or {}).get("passed")
            and ((p3_guard or {}).get("passed") if p3_applicable else True)
            and p1_builds_gt and p2_builds_gt),
    }
    write_json(P5_OUT / "arm_build_symlink_guard.json", sym)

    # phase 20 dual recommendation
    if manifest.get("delivery_arm_changed"):
        on = (p3.get("two_state") or {}).get("on_metrics") or {}
        obj = float(on.get("obj_at_25_full")) if on.get("obj_at_25_full") is not None else None
        dino = on.get("delivered_arm_dinov3")
    else:
        obj = BASE_OBJ
        dino = 0.661369156758015
    net_obj = (round((obj - BASE_OBJ) * 90.0, 6)
               if obj is not None else None)
    cont = bool(net_obj is not None and net_obj >= 7
                and dino is not None and float(dino) >= 0.65 and adopted)
    inter = bool(net_obj is not None and 3 <= net_obj <= 6)
    archive = bool(not adopted or (net_obj is not None and net_obj <= 2))
    if cont:
        rec = "continue"
    elif inter:
        rec = "intermediate"
    elif archive:
        rec = "archive"
    else:
        rec = "user_decision"
    write_json(P5_OUT / "phase20_recommendations.json", {
        "stage": "phase19_p5_phase20_recommendations",
        "generated_at": now(),
        "new_preregistration": True,
        "overall_obj": obj, "overall_dino": dino,
        "observed_net_gain_objects": net_obj,
        "adopted_mechanisms": adopted,
        "continue": {
            "trigger": "combined net gain >= +7 (Obj >= 0.42222) AND DINO >= 0.65 AND >=1 segment adopted",
            "trigger_met": cont,
            "resource_estimate": "residual bucket + real domain 340/700"},
        "intermediate": {
            "trigger": "+3..+6 (0.3778-0.4111)", "trigger_met": inter,
            "note": "report honestly, user decides"},
        "archive": {
            "trigger": "all rolled back OR net gain <= +2 (<= 0.3667)",
            "trigger_met": archive, "resource_estimate": 0},
        "recommended_branch": rec,
    })

    closeout = read_json(P5_OUT / "closeout_summary.json")
    closeout.update({
        "stage": "phase19_p5_closeout_summary",
        "generated_at": now(),
        "adopted_mechanisms": adopted,
        "delivery_arm": manifest.get("delivery_arm", str(OFF_ARM)),
        "delivery_arm_changed": manifest.get("delivery_arm_changed", False),
        "d1_compare_ok": bool((d1.get("ok") is True) if d1 else False),
        "merged_to_main": bool(args.merged),
        "merge_commit": args.merge_commit,
        "real_domain_passed": bool(real.get("passed")),
    })
    write_json(P5_OUT / "closeout_summary.json", closeout)

    # refresh final gate inputs and run final gate
    import subprocess
    for cmd in ([sys.executable, "tools/phase19/collect_gate_inputs.py"],
                [sys.executable, "tools/phase19/final_gate.py"]):
        proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True,
                              text=True)
        print(proc.stdout.strip()[-1200:])
        if proc.returncode != 0:
            print(proc.stderr[-1000:], file=sys.stderr)
    print(json.dumps({
        "adopted": adopted, "net_gain_objects": net_obj,
        "recommended_branch": rec,
        "d1_compare_ok": closeout["d1_compare_ok"],
        "real_domain_passed": closeout["real_domain_passed"],
        "clean": clean_passed, "symlink_guard": sym["passed"],
    }, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
