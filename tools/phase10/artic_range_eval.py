#!/usr/bin/env python3
"""Phase 10 P6: range IoU / motion capability evaluation (F6②, hard).

Evaluates the joint-range narrowing introduced by Phase 9 P2 (evidence-gated
range repairs) from the frozen joint-repair ledgers:

* declared -> feasible range IoU per narrowed joint (chained evidence entries,
  interval intersection / union), plus per-stage IoUs and infeasible fraction;
* sweep before/after statistics (penetrating pair counts before/after repair);
* motion capability annotation: full / narrowed / collapsed;
* object-level summary for the five narrowed objects listed in
  ``configs/gate_p10.yaml::F6.range_iou_eval.narrowed_objects``.

    python3 tools/phase10/artic_range_eval.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def interval_iou(a: list[float], b: list[float]) -> float:
    a0, a1 = float(min(a)), float(max(a))
    b0, b1 = float(min(b)), float(max(b))
    inter = max(0.0, min(a1, b1) - max(a0, b0))
    union = max(a1, b1) - min(a0, b0)
    if union <= 1e-12:
        return 1.0 if abs(a1 - a0) < 1e-12 and abs(b1 - b0) < 1e-12 else 0.0
    return float(inter / union)


def motion_capability(declared: list[float], feasible: list[float], iou: float) -> str:
    d_len = abs(float(max(declared)) - float(min(declared)))
    f_len = abs(float(max(feasible)) - float(min(feasible)))
    if f_len <= 1e-6:
        return "collapsed"
    if iou >= 0.95:
        return "full"
    if d_len > 0 and f_len / d_len < 0.5:
        return "severely_narrowed"
    return "narrowed"


def evaluate(root: Path, narrowed_list: list[dict[str, str]] | None = None
             ) -> dict[str, Any]:
    scenes: dict[str, Any] = {}
    object_rows: list[dict[str, Any]] = []
    for ledger_path in sorted(root.glob("robocasa_*/joint_repair_ledger.json")):
        scene = ledger_path.parent.name
        ledger = _read(ledger_path)
        repairs = ledger.get("sweep_repairs") or []
        scene_rows = []
        for repair in repairs:
            evidence = repair.get("evidence") or []
            narrowed_joints = []
            for item in evidence:
                if "declared" not in item or "feasible" not in item:
                    continue
                declared = [float(v) for v in item["declared"]]
                feasible = [float(v) for v in item["feasible"]]
                iou = interval_iou(declared, feasible)
                narrowed_joints.append({
                    "joint": item.get("joint"),
                    "reason": item.get("reason"),
                    "declared": declared,
                    "feasible": feasible,
                    "range_iou": iou,
                    "feasible_fraction": (
                        abs(feasible[1] - feasible[0])
                        / max(abs(declared[1] - declared[0]), 1e-12)),
                    "infeasible_fraction": item.get("infeasible_fraction"),
                    "collision_intervals": item.get("collision_intervals"),
                    "motion_capability": motion_capability(declared, feasible, iou),
                })
            row = {
                "scene": scene,
                "object_id": repair.get("object_id"),
                "repaired": repair.get("repaired"),
                "repair_type": repair.get("type"),
                "before_pairs": repair.get("before_pairs"),
                "after_pairs": repair.get("after_pairs"),
                "reason": repair.get("reason"),
                "joints": narrowed_joints,
            }
            scene_rows.append(row)
            if narrowed_joints:
                object_rows.append(row)
        scenes[scene] = {
            "ledger": str(ledger_path),
            "before": ledger.get("before"),
            "after": ledger.get("after"),
            "n_sweep_repairs": len(repairs),
            "repairs": scene_rows,
        }
    all_joints = [j for row in object_rows for j in row["joints"]]
    labels: dict[str, int] = {}
    for row in object_rows:
        declared_overall = row["joints"][0]["declared"]
        feasible_overall = row["joints"][-1]["feasible"]
        overall_iou = interval_iou(declared_overall, feasible_overall)
        cap = motion_capability(declared_overall, feasible_overall, overall_iou)
        row["declared_overall"] = declared_overall
        row["feasible_overall"] = feasible_overall
        row["object_range_iou"] = overall_iou
        row["motion_capability"] = cap
        labels[cap] = labels.get(cap, 0) + 1
        object_rows[object_rows.index(row)] = row
    ious = [row["object_range_iou"] for row in object_rows]
    # cross-check the gate's narrowed objects list
    found = {(row["scene"], row["object_id"]) for row in object_rows}
    required = [(item["scene"], item["object"]) for item in (narrowed_list or [])]
    missing_required = [item for item in required if item not in found]
    sweep_before = [row["before_pairs"] for row in object_rows
                    if row.get("before_pairs") is not None]
    sweep_after = [row["after_pairs"] for row in object_rows
                   if row.get("after_pairs") is not None]
    return {
        "stage": "phase10_p6_artic_range_eval",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "root": str(root),
        "range_iou_eval_completed": True,
        "sweep_stats_recorded": True,
        "narrowed_objects_count": len(object_rows),
        "narrowed_joints_count": len(all_joints),
        "mean_range_iou": (sum(ious) / len(ious)) if ious else None,
        "mean_stage_range_iou": (sum(j["range_iou"] for j in all_joints) / len(all_joints))
        if all_joints else None,
        "motion_capability_counts": labels,
        "sweep_pairs_before_total": sum(sweep_before) if sweep_before else 0,
        "sweep_pairs_after_total": sum(sweep_after) if sweep_after else 0,
        "required_objects": required,
        "required_objects_missing": missing_required,
        "objects": object_rows,
        "scenes": scenes,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default="/mnt/E/pixel2sim/runs_p9/p2")
    parser.add_argument("--out", default="/mnt/E/pixel2sim/runs_p10/p6/artic_range_summary.json")
    args = parser.parse_args(argv)
    import yaml

    cfg = yaml.safe_load((ROOT / "configs" / "gate_p10.yaml").read_text(encoding="utf-8"))
    required = ((cfg.get("F6") or {}).get("range_iou_eval") or {}).get("narrowed_objects")
    summary = evaluate(Path(args.root), required)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2, ensure_ascii=False,
                              default=float) + "\n", encoding="utf-8")
    print(json.dumps({k: summary[k] for k in (
        "narrowed_objects_count", "narrowed_joints_count", "mean_range_iou",
        "motion_capability_counts", "sweep_pairs_before_total",
        "sweep_pairs_after_total", "required_objects_missing")},
        indent=1, default=float))
    print(f"WROTE {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
