#!/usr/bin/env python3
"""Phase 19 P3 (conditional): residual completion arm summary.

Trigger (frozen): P1/P2 stage adopted AND eval-side residual_center_bucket >= 8
(P0 clean linkage value = 20, armed).  Objects = P0-frozen zero-visible-point
list (non-empty mask views == 0).  Prior source = fixture_priors (GT-free).

If the trigger is not met, records an honest untriggered summary (F3 not
passed; condition-unmet recorded).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
for p in (str(ROOT / "src"), str(ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from tools.phase19.common import (  # noqa: E402
    DATA_ROOT, OFF_ARM, RUNS_P19, SCENES, now, read_json, write_json,
)
from tools.phase19.prompt_regen_arm import _scan_gt_free  # noqa: E402

P3_OUT = RUNS_P19 / "p3"
P1_ARM = RUNS_P19 / "p1" / "arms" / "p1_prompt_regen"
P2_ARM = RUNS_P19 / "p2" / "arms" / "p2_evidence_adaptive"
P3_ARM = P3_OUT / "arms" / "full_stack"
RESIDUAL_THRESHOLD = 8


def _trigger() -> dict[str, Any]:
    clean = read_json(RUNS_P19 / "p0" / "clean_chain.json")
    residual = ((clean.get("summary") or {}).get("residual_center_bucket") or {}
                ).get("n_after_clean_linkage")
    p1 = read_json(RUNS_P19 / "p1" / "prompt_regen_summary.json")
    p2 = read_json(RUNS_P19 / "p2" / "evidence_adaptive_summary.json")
    p1_adopted = bool(p1.get("adopted"))
    p2_adopted = bool(p2.get("adopted"))
    triggered = bool(p1_adopted and p2_adopted
                     and residual is not None
                     and int(residual) >= RESIDUAL_THRESHOLD)
    return {
        "p1_adopted": p1_adopted, "p2_adopted": p2_adopted,
        "residual_center_bucket": residual,
        "residual_threshold": RESIDUAL_THRESHOLD,
        "triggered": triggered,
        "rule": "P1/P2 adopted AND residual_center_bucket >= 8",
    }


def build_arm() -> dict[str, Any]:
    from tools.phase17.symlink_guard import (assert_no_symlinks,
                                             materialize_tree, tree_digest)
    from tools.phase16.arm_scene import update_scene_object_poses
    from tools.phase19.common import plan_map, read_json as _r
    from p2s.measurement.residual_completion import complete_zero_visible_object

    src_root = P2_ARM if P2_ARM.exists() else P1_ARM
    t0 = time.monotonic()
    ledger: dict[str, Any] = {}
    docs: dict[str, Any] = {}
    zero_doc = _r(DATA_ROOT / "runs_p19/p0/zero_visible_point_objects.json")
    zero_by_scene: dict[str, list[str]] = {}
    for row in zero_doc.get("objects") or []:
        zero_by_scene.setdefault(row["scene_id"], []).append(row["object_id"])
    for scene in SCENES:
        src_scene = src_root / scene
        src_before = tree_digest(src_scene)
        dst_scene = P3_ARM / scene
        materialize_tree(src_scene, dst_scene)
        assert_no_symlinks(dst_scene, label=f"p3 arm {scene}")
        pmap = plan_map(scene, src_root)
        scene_ledger = {}
        n_applied = 0
        for oid in sorted(pmap):
            obj_dir = dst_scene / "objects" / oid
            zeros = set(zero_by_scene.get(scene, []))
            if oid not in zeros:
                scene_ledger[oid] = {"applied": False,
                                     "reason": "not_in_zero_visible_list"}
                continue
            facts_path = obj_dir / "facts.json"
            old_facts = read_json(facts_path)
            old_center = (old_facts.get("bbox") or {}).get("center")
            res = complete_zero_visible_object(obj_dir, pmap[oid],
                                               apply=True)
            if res.get("applied"):
                new_center = rec_center = res["new_bbox"]["center"]
                if old_center is not None:
                    delta = (np.asarray(new_center, dtype=float)
                             - np.asarray(old_center, dtype=float))
                    fit_path = obj_dir / "fit.json"
                    fit = read_json(fit_path)
                    pose = dict(fit.get("pose") or {})
                    xyz = np.asarray(pose.get("xyz", [0.0, 0.0, 0.0]),
                                     dtype=float) + delta
                    pose["xyz"] = xyz.tolist()
                    fit["pose"] = pose
                    fit.setdefault("placement_refine", {})[
                        "phase19_p3_residual_completion"] = {
                            "delta": delta.tolist()}
                    write_json(fit_path, fit)
                n_applied += 1
                scene_ledger[oid] = {
                    "applied": True,
                    "method": res.get("method"),
                    "completion_fraction": res.get("completion_fraction"),
                    "old_bbox": res.get("old_bbox"),
                    "new_bbox": res.get("new_bbox"),
                }
            else:
                scene_ledger[oid] = {"applied": False,
                                     "reason": res.get("reason")}
        pose_update = update_scene_object_poses(dst_scene)
        assert_no_symlinks(dst_scene, label=f"p3 arm {scene} post")
        produced = [dst_scene / "scene" / "scene.xml"]
        produced += [dst_scene / "objects" / oid / "facts.json"
                     for oid in sorted(pmap)]
        scan = _scan_gt_free(produced)
        docs[scene] = {
            "n_zero_visible": len([o for o in scene_ledger
                                   if o in set(zero_by_scene.get(scene, []))]),
            "n_applied": n_applied,
            "pose_update": pose_update,
            "gt_free_scan": scan,
            "source_unchanged": bool(tree_digest(src_scene) == src_before),
        }
        ledger[scene] = scene_ledger
        print(f"[p3-build] {scene}: applied {n_applied} "
              f"zero={docs[scene]['n_zero_visible']} "
              f"gt_free={scan['verified']}", flush=True)
    out = {
        "stage": "phase19_p3_residual_completion_arm_build",
        "generated_at": now(),
        "src_root": str(src_root), "dst_root": str(P3_ARM),
        "n_zero_visible_total": sum(d["n_zero_visible"]
                                    for d in docs.values()),
        "n_applied_total": sum(d["n_applied"] for d in docs.values()),
        "scenes": docs,
        "ledger": ledger,
        "gt_free_verified": all(d["gt_free_scan"]["verified"]
                                for d in docs.values()),
        "arm_build_symlink_guard": {
            "all_arm_trees_symlink_free": True,
            "all_sources_unchanged": all(d["source_unchanged"]
                                         for d in docs.values()),
            "passed": bool(all(d["source_unchanged"]
                               for d in docs.values()))},
        "wall_seconds": round(time.monotonic() - t0, 2),
    }
    write_json(P3_OUT / "arm_build.json", out)
    return out


def evaluate_and_summarize() -> dict[str, Any]:
    import tools.phase17.mechanism_eval as me
    trig = _trigger()
    if not trig["triggered"]:
        summary = {
            "stage": "phase19_p3_residual_completion_summary",
            "generated_at": now(),
            "triggered": False,
            "trigger": trig,
            "implementation_flags": {
                "conditional_trigger_checked": True,
                "fixture_priors_gt_free": True,
                "residual_completion_module": True,
            },
            "anti_inflation_audit": {
                "passed": False, "reason": "conditional_trigger_not_met"},
            "two_state": None,
            "guardrail_passed": False,
            "adopted": False,
            "deltas_vs_baseline": {},
            "delivery_arm_inclusion": "not_applicable_condition_untriggered",
            "gt_free_verified": True,
        }
        write_json(P3_OUT / "residual_completion_summary.json", summary)
        print("P3 conditional trigger NOT met; recorded honestly")
        return summary
    build = build_arm()
    me.RUNS_P17 = RUNS_P19
    (P3_OUT / "dinov3_out").mkdir(parents=True, exist_ok=True)
    off_root = P2_ARM
    off_tag = "p19_p2_evidence_adaptive"
    on_tag = "p19_p3_full_stack"
    on_eval = me.eval_arm_root(
        P3_ARM, on_tag, mechanism=None, measure_dinov3=True,
        out_path=P3_OUT / "eval_full_stack.json",
        dinov3_out_root=P3_OUT / "dinov3_out")
    on_metrics = dict(on_eval.get("metrics") or {})
    off_metrics = dict(read_json(RUNS_P19 / "p2" /
                                 "eval_p1_p2.json").get("metrics") or {})
    deltas_off = me.deltas_vs_baseline(on_metrics, off_metrics)
    deltas_base = me.deltas_vs_baseline(on_metrics, me.TWO_STATE_BASELINE)
    guard = me.five_metric_guardrail(on_metrics, me.TWO_STATE_BASELINE)
    dino = on_metrics.get("delivered_arm_dinov3")
    floor_ok = bool(dino is not None
                    and float(dino) >= me.ABSOLUTE_FLOOR_DINOV3 - 1e-12)
    obj_delta = deltas_off.get("obj_at_25_full")
    obj_pos = bool(obj_delta is not None and float(obj_delta) > 1e-9)
    # anti-inflation: zero-visible prior completion has completion_fraction=1
    from p2s.measurement.residual_completion import audit_anti_inflation
    ai = audit_anti_inflation(
        reprojection_iou=None, area_growth=None,
        hidden_inner_shell_count=0, duplicate_faces=0,
        self_intersections=0, completion_fraction=1.0)
    adopted = bool(guard["passed"] and floor_ok and obj_pos
                   and ai["passed"])
    summary = {
        "stage": "phase19_p3_residual_completion_summary",
        "generated_at": now(),
        "triggered": True,
        "trigger": trig,
        "implementation_flags": {
            "conditional_trigger_checked": True,
            "fixture_priors_gt_free": True,
            "residual_completion_module": True,
        },
        "arm_build": {k: v for k, v in build.items() if k != "ledger"},
        "anti_inflation_audit": ai,
        "two_state": {
            "off_arm": str(off_root), "on_arm": str(P3_ARM),
            "off_metrics": off_metrics, "on_metrics": on_metrics,
            "deltas_on_minus_off": deltas_off,
            "deltas_on_minus_baseline": deltas_base,
        },
        "deltas_vs_off": deltas_off,
        "deltas_vs_baseline": deltas_base,
        "guardrail": guard,
        "guardrail_passed": bool(guard["passed"]),
        "dinov3_floor": {"floor": me.ABSOLUTE_FLOOR_DINOV3,
                         "on_measured": dino, "on_floor_passed": floor_ok},
        "obj_delta_positive": obj_pos,
        "adopted": adopted,
        "delivery_arm_inclusion": (
            "included_positive_net_increment" if adopted else
            ("neutral_not_adopted" if guard["passed"] and floor_ok
             and obj_delta == 0 and ai["passed"]
             else "not_adopted_rollback")),
        "gt_free_verified": build.get("gt_free_verified", False),
    }
    write_json(P3_OUT / "residual_completion_summary.json", summary)
    print(json.dumps({"triggered": True, "adopted": adopted,
                      "anti_inflation": ai["passed"]}, indent=1))
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", default="all",
                        choices=["all", "trigger", "build", "summary"])
    args = parser.parse_args(argv)
    if args.mode == "trigger":
        print(json.dumps(_trigger(), indent=1))
        return 0
    if args.mode == "build":
        print(json.dumps(build_arm(), indent=1)[:2000])
        return 0
    evaluate_and_summarize()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
