#!/usr/bin/env python3
"""Phase 11 P5: assemble F5 summary (PartNet-Mobility-77 sample + range IoU
all-narrowed extension + Astra soft exploration record).

    python3 tools/phase11/partnet_artic_run.py
"""

from __future__ import annotations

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


def main() -> int:
    out_root = Path("/mnt/E/pixel2sim/runs_p11/p5")
    out_root.mkdir(parents=True, exist_ok=True)
    partnet = _read(out_root / "partnet_sample_eval.json")
    p2 = _read(Path("/mnt/E/pixel2sim/runs_p10/p6/artic_range_summary.json"))
    p3 = _read(out_root / "artic_range_p3.json")
    objects = []
    for source, payload in (("runs_p9/p2", p2), ("runs_p9/p3", p3)):
        for row in payload.get("objects") or []:
            objects.append({**row, "source_root": source})
    ious = [float(r.get("object_range_iou") or 0.0) for r in objects]
    joints = sum(len(r.get("joints") or []) for r in objects)
    # full scan of joint_repair_ledger narrowed entries (excluding debug root)
    narrowed_entries = []
    for root_dir in (Path("/mnt/E/pixel2sim/runs_p9/p2"),
                     Path("/mnt/E/pixel2sim/runs_p9/p3")):
        for path in sorted(root_dir.glob("robocasa_*/joint_repair_ledger.json")):
            ledger = _read(path)
            for rep in ledger.get("sweep_repairs") or []:
                if any("declared" in item and "feasible" in item
                       for item in rep.get("evidence") or []):
                    narrowed_entries.append({
                        "scene": path.parent.name,
                        "object_id": rep.get("object_id")})
    evaluated = {(r["scene"], r["object_id"]) for r in objects}
    missing = [e for e in narrowed_entries
               if (e["scene"], e["object_id"]) not in evaluated]
    summary = {
        "stage": "phase11_p5_partnet_artic_summary",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "partnet_mobility_dataset_available": bool(partnet.get("n_objects_sampled")),
        "partnet_mobility_objects_sampled": partnet.get("n_objects_sampled"),
        "partnet_mobility_objects_ok": partnet.get("objects_ok"),
        "partnet_measurement_recorded": bool(partnet.get("rows")),
        "partnet_rest_ppen_percent_mean": partnet.get("rest_ppen_percent_mean"),
        "partnet_objects_with_rest_penetration": partnet.get(
            "objects_with_rest_penetration"),
        "partnet_objects_with_any_state_penetration": partnet.get(
            "objects_with_any_state_penetration"),
        "partnet_eval_path": str(out_root / "partnet_sample_eval.json"),
        "range_iou_all_narrowed_evaluated": len(missing) == 0 and bool(objects),
        "range_iou_narrowed_objects_count": len(objects),
        "range_iou_narrowed_joints_count": joints,
        "range_iou_mean": (sum(ious) / len(ious)) if ious else None,
        "range_iou_sources": ["runs_p9/p2", "runs_p9/p3"],
        "range_iou_narrowed_entries_scanned": len(narrowed_entries),
        "range_iou_missing": missing,
        "range_iou_objects": objects,
        "astra_obtained": False,
        "astra_exploration": {
            "recorded": True, "obtained": False,
            "note": ("Astra / official equivalent availability investigated in "
                     "Phase 9 (docs/phase9/judge_and_audit.md): only the "
                     "gpt-6-luna endpoint is available and no public official "
                     "implementation exists; soft exploratory item, no penalty."),
        },
        "model_calls": 0,
    }
    out = out_root / "partnet_artic_summary.json"
    out.write_text(json.dumps(summary, indent=2, ensure_ascii=False,
                              default=float) + "\n", encoding="utf-8")
    print(f"WROTE {out}")
    print(json.dumps({k: summary[k] for k in (
        "partnet_mobility_objects_sampled", "range_iou_narrowed_objects_count",
        "range_iou_narrowed_joints_count", "range_iou_mean",
        "range_iou_all_narrowed_evaluated", "range_iou_missing")}, default=float))
    return 0


if __name__ == "__main__":
    sys.exit(main())
