#!/usr/bin/env python3
"""Phase 14 P0/P1: GT unmatched decomposition audit (evaluation-side only).

Decomposes all 90 GT objects of the 9 synthetic scenes into a machine-readable
table with one row per GT object: status, cause (unplanned / unmeasured /
unassigned / wrong_assignment), evidence, and the general (GT-free-at-runtime)
fix action.  The audit reads GT only on the evaluation side; it never feeds GT
to the runtime pipeline.

Statuses (taxonomy frozen in ``configs/gate_p14.yaml::F1.gates``):

  * ``matched_passed``            - assigned and center within E.3.3 tolerance;
  * ``unplanned``                 - no semantically compatible delivered/planned
                                    object exists (category missing from plan);
  * ``unmeasured``                - compatible plan object exists but no measured
                                    delivered box / facts (not delivered);
  * ``unassigned``                - compatible measured box exists and is
                                    unassigned by semantic_v2;
  * ``wrong_assignment_center``   - assigned, but the merged center error exceeds
                                    the GT tolerance;
  * ``wrong_assignment_consumed`` - compatible measured predictions exist but
                                    all were consumed by other GT objects.

    tools/run.sh python tools/phase14/gt_unmatched_audit.py \
        --run-root /mnt/E/pixel2sim/runs_p13/p1 \
        --out /mnt/E/pixel2sim/runs_p14/p0/gt_unmatched_audit_baseline.json
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path
from typing import Any, Mapping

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
P2_ROOT = Path("/mnt/E/pixel2sim/runs_p8/p2")
GT_ROOT = Path("/mnt/E/pixel2sim/scenes_p8/_gt")

CAUSES = ("unplanned", "unmeasured", "unassigned", "wrong_assignment")

FIX_ACTIONS = {
    "unplanned": ("planning completeness: generic image-evidence + category-prior "
                  "enumeration (GT-free runtime; never feed the GT list)"),
    "unmeasured": "measurement recheck + re-deliver the planned object into the scene",
    "unassigned": "semantic assignment / free-flag reconciliation",
    "wrong_assignment_center": (
        "entity adjacency model / measurement refinement (center exceeds tolerance)"),
    "wrong_assignment_consumed": (
        "entity split materialisation (expose module-level predictions) or "
        "entity adjacency model"),
}


def classify_object_status(*, passed: bool, has_assignment: bool,
                           has_compatible_pred: bool,
                           compatible_measured: bool = True,
                           compatible_unassigned: bool | None = None
                           ) -> str:
    """Deterministic taxonomy for one GT object (pure function)."""
    if has_assignment:
        return "matched_passed" if passed else "wrong_assignment_center"
    if not has_compatible_pred:
        return "unplanned"
    if not compatible_measured:
        return "unmeasured"
    if compatible_unassigned:
        return "unassigned"
    return "wrong_assignment_consumed"


def cause_for_status(status: str) -> str | None:
    if status == "matched_passed":
        return None
    if status.startswith("wrong_assignment"):
        return "wrong_assignment"
    return status


def fix_action_for(status: str) -> str | None:
    if status == "matched_passed":
        return None
    return FIX_ACTIONS.get(status, FIX_ACTIONS.get(cause_for_status(status) or "", None))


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


def _alignment(scene: str) -> dict[str, Any]:
    from tools.phase8.gap_closure_eval import scene_similarity_alignment

    return scene_similarity_alignment(
        P2_ROOT / scene / "runtime_input" / "cameras.json",
        GT_ROOT / scene / "cameras.json")


def _facts_bbox(run_dir: Path, oid: str) -> dict[str, Any] | None:
    facts = _read(run_dir / "objects" / oid / "facts.json")
    bbox = facts.get("bbox") or {}
    if bbox.get("min") is None or bbox.get("max") is None:
        return None
    return bbox


def audit_scene(scene: str, run_root: Path) -> dict[str, Any]:
    from p2s.metrics.placement import evaluate_placement
    from tools.phase8.gap_closure_eval import (_category_compatible,
                                               _is_free_entry,
                                               assign_predictions_to_gt,
                                               predicted_object_boxes,
                                               transform_box)

    run_dir = Path(run_root) / scene
    alignment = _alignment(scene)
    gt_objects = _read(GT_ROOT / scene / "gt_objects.json").get("objects") or []
    plan = _read(run_dir / "scene" / "plan.json")
    plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
    raw_boxes = predicted_object_boxes(run_dir / "scene" / "scene.xml")
    predicted = {oid: transform_box(box, alignment)
                 for oid, box in raw_boxes.items()}
    assignment = assign_predictions_to_gt(gt_objects, predicted, plan_map,
                                          version="semantic_v2")
    placement = evaluate_placement(gt_objects, assignment["merged"])
    obj_details = {str(d["object_id"]): d for d in placement["obj_at_25_details"]}
    unassigned = set(str(x) for x in assignment["unassigned"])
    assigned_to: dict[str, str] = {}
    for gid, comps in assignment["assignments"].items():
        for cid in comps:
            assigned_to[str(cid)] = str(gid)

    rows: list[dict[str, Any]] = []
    for gt in gt_objects:
        gid = str(gt["id"])
        comps = [str(c) for c in (assignment["assignments"].get(gid) or [])]
        d = obj_details.get(gid) or {}
        detail = d.get("detail") or d
        passed = bool(detail.get("passed"))
        center_error = detail.get("center_error_m")
        tolerance = detail.get("tolerance_m")
        # compatible delivered/plan objects for this GT
        compat_pred: list[str] = []
        compat_measured: list[str] = []
        compat_plan_only: list[str] = []
        for pid in sorted(set(plan_map) | set(predicted)):
            pe = plan_map.get(pid) or {}
            if _is_free_entry(pe, pid) != bool(gt.get("free")):
                continue
            if not _category_compatible(pe, pid, gt):
                continue
            compat_pred.append(pid)
            if pid in predicted:
                compat_measured.append(pid)
            else:
                compat_plan_only.append(pid)
        has_assignment = bool(comps)
        status = classify_object_status(
            passed=passed, has_assignment=has_assignment,
            has_compatible_pred=bool(compat_pred),
            compatible_measured=bool(compat_measured),
            compatible_unassigned=any(p in unassigned
                                      for p in compat_measured))
        cause = cause_for_status(status)
        row = {
            "scene_id": scene,
            "gt_id": gid,
            "category": gt.get("category"),
            "free": bool(gt.get("free")),
            "status": status,
            "cause": cause,
            "fix_action": fix_action_for(status),
            "passed": passed,
            "center_error_m": center_error,
            "tolerance_m": tolerance,
            "gt_center": [float(v) for v in gt.get("center") or []],
            "assigned_components": comps,
            "compatible_predictions": compat_pred,
            "compatible_measured": compat_measured,
            "compatible_planned_not_delivered": compat_plan_only,
            "compatible_assigned_to": {p: assigned_to.get(p)
                                       for p in compat_measured},
            "compatible_unassigned": [p for p in compat_measured
                                      if p in unassigned],
            "unmatched_gt_confirmed": gid in set(assignment["unmatched_gt"]),
        }
        rows.append(row)
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    return {
        "scene_id": scene,
        "n_gt_objects": len(gt_objects),
        "counts": counts,
        "rows": rows,
    }


def audit_run(run_root: str | Path, *, out: str | Path | None = None,
              scenes: list[str] | None = None) -> dict[str, Any]:
    run_root = Path(run_root)
    scenes = list(scenes or SCENES)
    per_scene = [audit_scene(scene, run_root) for scene in scenes]
    rows = [row for scene in per_scene for row in scene["rows"]]
    cause_counts = {c: 0 for c in CAUSES}
    status_counts: dict[str, int] = {}
    for row in rows:
        status_counts[row["status"]] = status_counts.get(row["status"], 0) + 1
        if row["cause"] in cause_counts:
            cause_counts[row["cause"]] += 1
    payload = {
        "stage": "phase14_gt_unmatched_audit",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "run_root": str(run_root),
        "scenes": per_scene,
        "n_gt_objects": len(rows),
        "status_counts": status_counts,
        "cause_counts": cause_counts,
        "causes_covered": list(CAUSES),
        "decomposition_recorded": True,
        "rows": rows,
        "note": ("Evaluation-side only: GT is read here, never fed to runtime. "
                 "Fix actions name the general GT-free mechanism that addresses "
                 "each cause."),
    }
    if out is not None:
        _write(Path(out), payload)
    return payload


def compare_audits(before: dict[str, Any], after: dict[str, Any]
                   ) -> dict[str, Any]:
    """Migration matrix between two audits (gained/lost/passed transitions)."""
    def _key(row: Mapping[str, Any]) -> str:
        return f"{row['scene_id']}::{row['gt_id']}"

    b = {_key(r): r for r in before.get("rows") or []}
    a = {_key(r): r for r in after.get("rows") or []}
    transitions: dict[str, int] = {}
    passed_gained, passed_lost, fixed, regressed = [], [], [], []
    for key in sorted(set(b) | set(a)):
        rb, ra = b.get(key), a.get(key)
        sb = rb.get("status") if rb else "absent"
        sa = ra.get("status") if ra else "absent"
        transitions[f"{sb}->{sa}"] = transitions.get(f"{sb}->{sa}", 0) + 1
        pb = bool(rb and rb.get("passed"))
        pa = bool(ra and ra.get("passed"))
        if pa and not pb:
            passed_gained.append(key)
        if pb and not pa:
            passed_lost.append(key)
        if rb and ra and rb.get("cause") and not ra.get("cause"):
            fixed.append({"key": key, "from": sb, "to": sa,
                          "fix": ra.get("fix_action")})
        if rb and ra and not rb.get("cause") and ra.get("cause"):
            regressed.append({"key": key, "from": sb, "to": sa})
    return {
        "before_run_root": before.get("run_root"),
        "after_run_root": after.get("run_root"),
        "n_gt_objects_before": before.get("n_gt_objects"),
        "n_gt_objects_after": after.get("n_gt_objects"),
        "status_counts_before": before.get("status_counts"),
        "status_counts_after": after.get("status_counts"),
        "cause_counts_before": before.get("cause_counts"),
        "cause_counts_after": after.get("cause_counts"),
        "transitions": transitions,
        "passed_gained": passed_gained,
        "passed_lost": passed_lost,
        "fixed": fixed,
        "regressed": regressed,
        "migration_matrix_recorded": True,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-root", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--before-run-root", default=None,
                        help="optional before arm for the migration matrix")
    parser.add_argument("--migration-out", default=None)
    args = parser.parse_args(argv)
    payload = audit_run(args.run_root, out=args.out)
    print(f"WROTE {args.out}")
    print(json.dumps({
        "n_gt_objects": payload["n_gt_objects"],
        "status_counts": payload["status_counts"],
        "cause_counts": payload["cause_counts"],
    }, indent=1))
    if args.before_run_root:
        before = audit_run(args.before_run_root)
        migration = compare_audits(before, payload)
        mobj = Path(args.migration_out) if args.migration_out else (
            Path(args.out).with_name("gt_unmatched_migration.json"))
        _write(mobj, migration)
        print(f"WROTE {mobj}")
        print(json.dumps({k: migration[k] for k in (
            "passed_gained", "passed_lost", "cause_counts_before",
            "cause_counts_after")}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
