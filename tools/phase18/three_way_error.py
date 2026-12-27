#!/usr/bin/env python3
"""Phase 18 P0 diagnostic 2: three-way error table (measured / delivered / GT).

Evaluation-side only.  For every GT object (90 rows, join with the Phase 16
baseline audit) computes:

    |measured_box - delivered|   (runtime frame)
    |delivered     - GT|         (after frozen Umeyama alignment)
    |measured      - GT|         (after frozen Umeyama alignment)

for the Phase 17 repaired off arm (``runs_p17/p0/off_arm_repaired``) and for
the Phase 13 oracle arm artifacts (``runs_p13/p4/oracle_perception`` with
``oracle_p2`` measurement products and the frozen ``runs_p13/p4/cache``
alignment).  Also records the P0 §4.3 delivery-chain damage trigger
(count of objects with |delivered - measured| > 0.2 m; >= 10 enables the F2
conditional delivery-chain repair item).

    tools/run.sh python tools/phase18/three_way_error.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import statistics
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
RUNS_P17 = DATA_ROOT / "runs_p17"
RUNS_P18 = DATA_ROOT / "runs_p18"
OFF_ARM = RUNS_P17 / "p0" / "off_arm_repaired"
ORACLE_ARM = DATA_ROOT / "runs_p13" / "p4" / "oracle_perception"
ORACLE_P2 = DATA_ROOT / "runs_p13" / "p4" / "oracle_p2"
ORACLE_CACHE = DATA_ROOT / "runs_p13" / "p4" / "cache"
P2_ROOT = DATA_ROOT / "runs_p8" / "p2"
GT_ROOT = DATA_ROOT / "scenes_p8" / "_gt"
BASELINE_AUDIT = DATA_ROOT / "runs_p16" / "p0" / "gt_unmatched_audit_baseline.json"
DEFAULT_OUT = RUNS_P18 / "p0" / "three_way_error.json"

DELIVERY_DAMAGE_THRESHOLD_M = 0.2
DELIVERY_DAMAGE_TRIGGER_COUNT = 10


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


def _now() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _facts_center(run_dir: Path, oid: str) -> list[float] | None:
    facts = _read(run_dir / "objects" / oid / "facts.json")
    bbox = facts.get("bbox") or {}
    if bbox.get("center") is not None:
        return [float(x) for x in bbox["center"]]
    if bbox.get("min") is not None and bbox.get("max") is not None:
        lo = np.asarray(bbox["min"], dtype=float)
        hi = np.asarray(bbox["max"], dtype=float)
        return ((lo + hi) / 2.0).tolist()
    return None


def _aligned_center(point: list[float], alignment: dict[str, Any]) -> np.ndarray:
    R = np.asarray(alignment["rotation"], dtype=float)
    s = float(alignment["scale"])
    t = np.asarray(alignment["translation"], dtype=float)
    return s * (np.asarray(point, dtype=float) @ R.T) + t


def _dist(a: Any, b: Any) -> float | None:
    if a is None or b is None:
        return None
    return float(np.linalg.norm(np.asarray(a, dtype=float)
                                - np.asarray(b, dtype=float)))


def _arm_tables(arm_root: Path, alignment_fn, *, measured_root: Path | None = None
                ) -> dict[str, Any]:
    """Per-scene delivered/measured boxes and GT assignment for one arm."""
    from tools.phase8.gap_closure_eval import (assign_predictions_to_gt,
                                               predicted_object_boxes,
                                               transform_box)

    tables: dict[str, Any] = {}
    scenes = sorted(p.name for p in arm_root.iterdir()
                    if p.is_dir() and (p / "scene" / "scene.xml").exists())
    for scene in scenes:
        run_dir = arm_root / scene
        gt_objects = _read(GT_ROOT / scene / "gt_objects.json").get("objects") or []
        plan = _read(run_dir / "scene" / "plan.json")
        plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
        alignment = alignment_fn(scene)
        raw_boxes = predicted_object_boxes(run_dir / "scene" / "scene.xml")
        predicted = {oid: transform_box(box, alignment)
                     for oid, box in raw_boxes.items()}
        assignment = assign_predictions_to_gt(gt_objects, predicted, plan_map,
                                              version="semantic_v2")
        meas_root = measured_root or run_dir
        tables[scene] = {
            "alignment": alignment,
            "raw_boxes": raw_boxes,
            "assignment": assignment,
            "meas_root": meas_root,
            "plan_map": plan_map,
            "gt": {str(o["id"]): o for o in gt_objects},
        }
    return tables


def _off_alignment(scene: str) -> dict[str, Any]:
    from tools.phase8.gap_closure_eval import scene_similarity_alignment
    return scene_similarity_alignment(
        P2_ROOT / scene / "runtime_input" / "cameras.json",
        GT_ROOT / scene / "cameras.json")


def _oracle_alignment(scene: str) -> dict[str, Any]:
    cached = _read(ORACLE_CACHE / f"{scene}__umeyama.json")
    if cached:
        return cached
    from tools.phase8.gap_closure_eval import scene_similarity_alignment
    return scene_similarity_alignment(
        P2_ROOT / scene / "runtime_input" / "cameras.json",
        GT_ROOT / scene / "cameras.json")


def _component_map(assignment: dict[str, Any]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for gt_id, comps in (assignment.get("assignments") or {}).items():
        out[str(gt_id)] = [str(c) for c in comps]
    return out


def compute(out_path: Path | None = None) -> dict[str, Any]:
    baseline = _read(BASELINE_AUDIT)
    rows_in = baseline.get("rows") or []
    off_tables = _arm_tables(OFF_ARM, _off_alignment)
    oracle_tables = _arm_tables(ORACLE_ARM, _oracle_alignment,
                                measured_root=ORACLE_P2)

    out_rows: list[dict[str, Any]] = []
    for row in rows_in:
        scene = str(row["scene_id"])
        gt_id = str(row["gt_id"])
        entry: dict[str, Any] = {
            "scene_id": scene,
            "gt_id": gt_id,
            "category": row.get("category"),
            "status": row.get("status"),
            "gt_center": row.get("gt_center"),
        }
        for arm_name, tables in (("off", off_tables),
                                 ("oracle", oracle_tables)):
            table = tables.get(scene) or {}
            gt = (table.get("gt") or {}).get(gt_id) or {}
            gt_center = gt.get("center")
            if gt_center is None and gt.get("bbox_min") is not None:
                gt_center = ((np.asarray(gt["bbox_min"]) + np.asarray(
                    gt["bbox_max"])) / 2.0).tolist()
            assignment = table.get("assignment") or {}
            comp_map = _component_map(assignment)
            comps = comp_map.get(gt_id) or []
            pred_id = comps[0] if comps else None
            raw_box = (table.get("raw_boxes") or {}).get(pred_id) \
                if pred_id else None
            measured = (_facts_center(table["meas_root"], pred_id)
                        if pred_id else None)
            if measured is None and pred_id:
                # oracle_p2 measurement root may have the object under the same
                # id; fall back to the delivered arm's own facts (already
                # shifted from oracle_p2 for the oracle arm).
                measured = _facts_center(ORACLE_ARM / scene, pred_id)
            alignment = table.get("alignment") or {}
            delivered_center = (raw_box.get("center") if raw_box else None)
            delivered_aligned = (_aligned_center(delivered_center, alignment)
                                 if delivered_center is not None and alignment
                                 else None)
            measured_aligned = (_aligned_center(measured, alignment)
                                if measured is not None and alignment else None)
            entry[arm_name] = {
                "pred_id": pred_id,
                "assigned_components": comps,
                "measured_center": measured,
                "delivered_center": delivered_center,
                "gt_center": gt_center,
                "measured_minus_delivered_m": _dist(measured,
                                                    delivered_center),
                "delivered_minus_gt_m": (
                    float(np.linalg.norm(delivered_aligned
                                         - np.asarray(gt_center, dtype=float)))
                    if delivered_aligned is not None and gt_center is not None
                    else None),
                "measured_minus_gt_m": (
                    float(np.linalg.norm(measured_aligned
                                         - np.asarray(gt_center, dtype=float)))
                    if measured_aligned is not None and gt_center is not None
                    else None),
            }
        out_rows.append(entry)

    def _agg(arm_name: str) -> dict[str, Any]:
        vals = {k: [] for k in ("measured_minus_delivered_m",
                                "delivered_minus_gt_m",
                                "measured_minus_gt_m")}
        for r in out_rows:
            a = r.get(arm_name) or {}
            for k in vals:
                if a.get(k) is not None:
                    vals[k].append(float(a[k]))
        out: dict[str, Any] = {}
        for k, v in vals.items():
            out[k] = {
                "n": len(v),
                "mean": float(statistics.fmean(v)) if v else None,
                "median": float(statistics.median(v)) if v else None,
                "max": float(max(v)) if v else None,
            }
        damage = [r for r in out_rows
                  if (r.get(arm_name) or {}).get(
                      "measured_minus_delivered_m") is not None
                  and float(r[arm_name]["measured_minus_delivered_m"])
                  > DELIVERY_DAMAGE_THRESHOLD_M]
        out["delivery_damage_count_gt_0_2m"] = len(damage)
        out["delivery_damage_objects"] = [
            {"scene_id": r["scene_id"], "gt_id": r["gt_id"],
             "pred_id": r[arm_name].get("pred_id"),
             "delta_m": r[arm_name]["measured_minus_delivered_m"]}
            for r in damage]
        bucket = [r for r in out_rows
                  if str(r.get("status") or "").startswith("wrong_assignment")]
        out["wrong_assignment_bucket"] = {
            "n": len(bucket),
            "measured_minus_delivered_median_m": float(statistics.median(
                [r[arm_name]["measured_minus_delivered_m"] for r in bucket
                 if r.get(arm_name) and
                 r[arm_name].get("measured_minus_delivered_m") is not None]))
            if bucket else None,
            "delivered_minus_gt_median_m": float(statistics.median(
                [r[arm_name]["delivered_minus_gt_m"] for r in bucket
                 if r.get(arm_name) and
                 r[arm_name].get("delivered_minus_gt_m") is not None]))
            if bucket else None,
            "measured_minus_gt_median_m": float(statistics.median(
                [r[arm_name]["measured_minus_gt_m"] for r in bucket
                 if r.get(arm_name) and
                 r[arm_name].get("measured_minus_gt_m") is not None]))
            if bucket else None,
        }
        return out

    off_agg = _agg("off")
    oracle_agg = _agg("oracle")
    damage_trigger = bool(
        off_agg["delivery_damage_count_gt_0_2m"] >= DELIVERY_DAMAGE_TRIGGER_COUNT)
    payload = {
        "stage": "phase18_p0_three_way_error",
        "generated_at": _now(),
        "diagnostic_note": (
            "Evaluation-side only: GT boxes are read here to compare measured, "
            "delivered and GT boxes; never fed to runtime artifacts."),
        "inputs": {
            "off_arm": str(OFF_ARM),
            "oracle_arm": str(ORACLE_ARM),
            "oracle_measurement": str(ORACLE_P2),
            "baseline_audit": str(BASELINE_AUDIT),
        },
        "definitions": {
            "measured_box": "facts.json bbox centre of the assigned delivered object",
            "delivered_box": "visual-geometry AABB centre from scene.xml",
            "measured_minus_delivered_m": "||measured - delivered|| in the runtime frame",
            "delivered_minus_gt_m": "||Umeyama-aligned delivered - GT centre||",
            "measured_minus_gt_m": "||Umeyama-aligned measured - GT centre||",
            "delivery_damage_threshold_m": DELIVERY_DAMAGE_THRESHOLD_M,
            "delivery_damage_trigger_count": DELIVERY_DAMAGE_TRIGGER_COUNT,
        },
        "n_rows": len(out_rows),
        "aggregate": {"off": off_agg, "oracle": oracle_agg},
        "delivery_chain_damage_trigger": {
            "rule": "count(|measured - delivered| > 0.2 m) >= 10 -> F2 conditional delivery-chain item enabled",
            "count": off_agg["delivery_damage_count_gt_0_2m"],
            "enabled": damage_trigger,
        },
        "rows": out_rows,
    }
    _write(Path(out_path or DEFAULT_OUT), payload)
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)
    payload = compute(Path(args.out))
    print(f"WROTE {args.out}")
    print(json.dumps({k: payload[k] for k in (
        "n_rows", "delivery_chain_damage_trigger")}, indent=1))
    for arm in ("off", "oracle"):
        agg = payload["aggregate"][arm]
        print(arm, json.dumps({k: agg[k] for k in (
            "measured_minus_delivered_m", "delivered_minus_gt_m",
            "measured_minus_gt_m", "delivery_damage_count_gt_0_2m",
            "wrong_assignment_bucket")}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
