#!/usr/bin/env python3
"""Phase 10 P0: dual-instrument recompute of the Phase 9 clean baseline.

Recomputes F1 placement metrics (Obj@25% / Pair@10cm / OCD) and F2 coverage
metrics for the frozen Phase 9 clean runs (``runs_p9/p3`` and ``runs_p9/p4``)
under the old and corrected instruments:

  * assignment: ``v1_legacy`` vs ``semantic_v2`` (E.3.3 fix);
  * eval alignment: ``umeyama`` vs ``plane_anchored``.

F2 fixed-denominator coverage (anti-inflation):
    numerator   = sum over GT objects e of min(passing closed delivered area
                  of the meshes assigned to e, gt_bbox_surface_area(e))
    denominator = sum over GT objects e of gt_bbox_surface_area(e)
(Delivered-area-weighted coverage is reported separately as reference only.)

Scene DINOv3 is instrument-independent; for ``runs_p9/p4`` the stored clean
values from ``metrics_p4_clean.json`` are carried into the output.

    tools/run.sh python tools/phase10/recompute_baseline.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import statistics
import sys
from pathlib import Path
from typing import Any, Mapping

import numpy as np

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


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def evaluate_scene(scene: str, *, run_dir: Path, p2_dir: Path, gt_dir: Path,
                   alignment_method: str, assignment_version: str,
                   cache_dir: Path) -> dict[str, Any]:
    from p2s.metrics.closure import scene_closure_from_run
    from p2s.metrics.placement import evaluate_placement
    from tools.phase8.gap_closure_eval import (
        _scene_alignment, assign_predictions_to_gt, predicted_object_boxes,
        transform_box)

    est_cameras = p2_dir / "runtime_input" / "cameras.json"
    if not est_cameras.exists():
        est_cameras = p2_dir / "estimated_cameras.json"
    gt_cameras = gt_dir / "cameras.json"
    # Cache plane-anchored alignment per scene (CPU heavy RANSAC).
    cache_path = cache_dir / f"{scene}__{alignment_method}.json"
    if cache_path.exists():
        alignment = json.loads(cache_path.read_text(encoding="utf-8"))
    else:
        alignment = _scene_alignment(est_cameras, gt_cameras, p2_dir, gt_dir,
                                     alignment_method)
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(alignment, indent=2, default=float),
                              encoding="utf-8")
    xml = run_dir / "scene" / "scene.xml"
    raw = predicted_object_boxes(xml) if xml.exists() else {}
    predicted = {oid: transform_box(box, alignment) for oid, box in raw.items()}
    gt_objects = _read(gt_dir / "gt_objects.json").get("objects") or []
    plan = _read(run_dir / "scene" / "plan.json")
    plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
    assignment = assign_predictions_to_gt(gt_objects, predicted, plan_map,
                                          version=assignment_version)
    placement = evaluate_placement(gt_objects, assignment["merged"])
    # coverage: closed delivered mesh areas
    gt_areas = {}
    for row in gt_objects:
        lo, hi = np.asarray(row["bbox_min"], float), np.asarray(row["bbox_max"], float)
        size = np.maximum(hi - lo, 0.0)
        gt_areas[str(row["id"])] = float(
            2.0 * (size[0] * size[1] + size[0] * size[2] + size[1] * size[2]))
    closure = scene_closure_from_run(run_dir)
    mesh_rows = closure.get("meshes") or []
    mesh_area_by_obj: dict[str, float] = {}
    passing_area = 0.0
    for mesh in mesh_rows:
        path = str(mesh.get("path") or "")
        parts = Path(path).parts
        oid = parts[parts.index("objects") + 1] if "objects" in parts else ""
        area = float(mesh.get("area") or 0.0)
        if mesh.get("closed"):
            passing_area += area
            mesh_area_by_obj[oid] = mesh_area_by_obj.get(oid, 0.0) + area
    numerator = 0.0
    denominator = float(sum(gt_areas.values()))
    per_gt = []
    for gid, gt_area in gt_areas.items():
        comps = [str(c) for c in (assignment["assignments"].get(gid) or [])]
        delivered = float(sum(mesh_area_by_obj.get(c, 0.0) for c in comps))
        covered = min(delivered, gt_area) if comps else 0.0
        numerator += covered
        per_gt.append({"gt_id": gid, "gt_area": gt_area,
                       "delivered_area": delivered, "covered": covered,
                       "components": comps})
    deliv_area_total = float(sum(mesh_area_by_obj.values()))
    missing_gt_area = float(sum(gt_areas[gid] for gid in gt_areas
                                if not (assignment["assignments"].get(gid))))
    delivered_weighted = (100.0 * passing_area / (deliv_area_total + missing_gt_area)
                          if (deliv_area_total + missing_gt_area) > 0 else None)
    return {
        "scene_id": scene,
        "alignment": {k: alignment.get(k) for k in
                      ("method", "scale", "rms_m", "fallback")},
        "assignment_version": assignment_version,
        "matched_objects": placement.get("matched_objects"),
        "gt_objects": len(gt_objects),
        "obj_at_25": placement.get("obj_at_25"),
        "pair_at_10cm": placement.get("pair_at_10cm"),
        "ocd_cm": placement.get("ocd_cm"),
        "closed_primary_percent": closure.get("closed_percent"),
        "closed_coverage_fixed_denominator_percent": (
            100.0 * numerator / denominator if denominator > 0 else None),
        "closed_coverage_delivered_weighted_percent": delivered_weighted,
        "fixed_denominator_num": numerator,
        "fixed_denominator_gt_area": denominator,
        "per_gt": per_gt,
    }


def aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    def mean(key):
        vals = [r.get(key) for r in rows if r.get(key) is not None]
        return float(statistics.mean(vals)) if vals else None
    return {
        "n_scenes": len(rows),
        "obj_at_25": mean("obj_at_25"),
        "pair_at_10cm": mean("pair_at_10cm"),
        "ocd_cm": mean("ocd_cm"),
        "closed_primary_percent": mean("closed_primary_percent"),
        "closed_coverage_fixed_denominator_percent": mean(
            "closed_coverage_fixed_denominator_percent"),
        "closed_coverage_delivered_weighted_percent": mean(
            "closed_coverage_delivered_weighted_percent"),
        "matched_objects_total": int(sum(r.get("matched_objects") or 0 for r in rows)),
        "gt_objects_total": int(sum(r.get("gt_objects") or 0 for r in rows)),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", default="p3,p4")
    parser.add_argument("--base", default="/mnt/E/pixel2sim")
    parser.add_argument("--out", default="/mnt/E/pixel2sim/runs_p10/p0/baseline_dual_instrument.json")
    args = parser.parse_args(argv)
    base = Path(args.base)
    out: dict[str, Any] = {
        "stage": "phase10_p0_baseline_dual_instrument",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "runs": {},
    }
    cache_dir = base / "runs_p10" / "p0" / "alignment_cache"
    instruments = [("new_primary", "umeyama", "semantic_v2"),
                   ("new_plane", "plane_anchored", "semantic_v2"),
                   ("old_legacy", "umeyama", "v1_legacy"),
                   ("plane_legacy", "plane_anchored", "v1_legacy")]
    for run_name in [r.strip() for r in args.runs.split(",") if r.strip()]:
        run_root = base / "runs_p9" / run_name
        entry: dict[str, Any] = {"run_root": str(run_root), "instruments": {}}
        for label, amethod, aversion in instruments:
            rows = []
            for scene in SCENES:
                try:
                    res = evaluate_scene(
                        scene, run_dir=run_root / scene,
                        p2_dir=base / "runs_p8" / "p2" / scene,
                        gt_dir=base / "scenes_p8" / "_gt" / scene,
                        alignment_method=amethod, assignment_version=aversion,
                        cache_dir=cache_dir)
                except Exception as exc:
                    res = {"scene_id": scene, "error": f"{type(exc).__name__}: {exc}"}
                rows.append(res)
            entry["instruments"][label] = {
                "alignment_method": amethod,
                "assignment_version": aversion,
                "aggregate": aggregate(rows),
                "scenes": rows,
            }
            print(f"[baseline] {run_name} {label}: {entry['instruments'][label]['aggregate']}",
                  flush=True)
        # carry stored clean DINOv3 values for p4
        dinov3_vals = []
        for scene in SCENES:
            stored = _read(run_root / scene / "evaluation" / "metrics_p4_clean.json")
            val = (stored.get("scene_dinov3") or {}).get("value")
            if val is not None:
                dinov3_vals.append(float(val))
        if dinov3_vals:
            entry["scene_dinov3_clean_stored"] = {
                "mean": float(statistics.mean(dinov3_vals)),
                "n_scenes": len(dinov3_vals),
                "source": "evaluation/metrics_p4_clean.json (instrument-independent)",
            }
        out["runs"][run_name] = entry
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2, ensure_ascii=False,
                                   default=float) + "\n", encoding="utf-8")
    print(f"[baseline] WROTE {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
