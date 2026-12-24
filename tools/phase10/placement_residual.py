#!/usr/bin/env python3
"""Phase 10 P0: three-stage placement residual decomposition (F1 precondition).

For each of the 9 held-out scenes and each matched GT object, decompose the
delivered-vs-GT center error into the three stages defined by the Phase 10
plan:

  ① mapping residual    - the estimated-camera frame -> GT frame alignment
                          (Umeyama on camera centres; compared against a
                          plane-anchored alignment and an object-oracle upper
                          bound; all alignment is evaluation-side only, GT-free
                          runtime is untouched);
  ② measurement residual - measured box (facts.json bbox) vs GT box after
                          mapping correction;
  ③ assembly residual   - delivered geometry/placement (scene.xml visual AABB)
                          vs measured-box intent.

Counterfactual placement metrics are computed at each stage boundary:
  delivered (actual run) -> measured (ideal assembly) -> GT (ideal measurement)
  plus the same under the object-oracle alignment (mapping upper bound).

Outputs:
  * ``/mnt/E/pixel2sim/runs_p10/p0/placement_residual.json``
  * per-scene / per-object attribution tables and Pair@10cm breakdown.

    tools/run.sh python tools/phase10/placement_residual.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import math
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
DEFAULT_RUN_ROOT = Path("/mnt/E/pixel2sim/runs_p9/p3")
DEFAULT_SCENE_ROOT = Path("/mnt/E/pixel2sim/scenes_p8")
DEFAULT_P2_ROOT = Path("/mnt/E/pixel2sim/runs_p8/p2")
DEFAULT_OUT = Path("/mnt/E/pixel2sim/runs_p10/p0/placement_residual.json")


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


def _umeyama(src: np.ndarray, dst: np.ndarray) -> dict[str, Any]:
    from tools.phase8.eval_camera_quality import umeyama_similarity

    return umeyama_similarity(np.asarray(src, dtype=float),
                              np.asarray(dst, dtype=float))


def _transform_point(point: np.ndarray, alignment: Mapping[str, Any]) -> np.ndarray:
    R = np.asarray(alignment["rotation"], dtype=float)
    s = float(alignment["scale"])
    t = np.asarray(alignment["translation"], dtype=float)
    return s * (R @ np.asarray(point, dtype=float)) + t


def _inverse_align_points(points: np.ndarray, alignment: Mapping[str, Any]) -> np.ndarray:
    R = np.asarray(alignment["rotation"], dtype=float)
    s = float(alignment["scale"])
    t = np.asarray(alignment["translation"], dtype=float)
    return ((np.asarray(points, dtype=float) - t) @ R) / s


def _measured_boxes(run_dir: Path, alignment: Mapping[str, Any],
                    plan_map: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """facts.json bbox per planned object, transformed into the GT frame."""
    from tools.phase8.gap_closure_eval import transform_box

    out: dict[str, dict[str, Any]] = {}
    objects_dir = run_dir / "objects"
    if not objects_dir.is_dir():
        return out
    for obj_dir in sorted(p for p in objects_dir.iterdir() if p.is_dir()):
        oid = obj_dir.name
        if plan_map and oid not in plan_map:
            continue
        facts = _read(obj_dir / "facts.json")
        box = facts.get("bbox") or {}
        if box.get("min") is None or box.get("max") is None:
            continue
        out[oid] = transform_box({"min": box["min"], "max": box["max"]}, alignment)
    return out


def _merge_by_assignment(
    assignment: Mapping[str, Any],
    boxes: Mapping[str, Mapping[str, Any]],
    gt_rows: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Merge boxes per GT object using the delivered assignment mapping."""
    merged: dict[str, dict[str, Any]] = {}
    assignments = assignment.get("assignments") or {}
    for row in gt_rows:
        gid = str(row["id"])
        comps = [str(c) for c in (assignments.get(gid) or []) if str(c) in boxes]
        if not comps:
            continue
        lo = np.min([np.asarray(boxes[c]["min"], dtype=float) for c in comps], axis=0)
        hi = np.max([np.asarray(boxes[c]["max"], dtype=float) for c in comps], axis=0)
        merged[gid] = {"id": gid, "center": ((lo + hi) / 2.0).tolist(),
                       "bbox_min": lo.tolist(), "bbox_max": hi.tolist(),
                       "components": comps}
    return merged


def _metrics(gt_objects: list[dict[str, Any]],
             merged: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    from p2s.metrics.placement import evaluate_placement

    res = evaluate_placement(gt_objects, merged)
    return {
        "obj_at_25": res.get("obj_at_25"),
        "pair_at_10cm": res.get("pair_at_10cm"),
        "ocd_cm": res.get("ocd_cm"),
        "matched_objects": res.get("matched_objects"),
        "pair_details": res.get("pair_at_10cm_details"),
    }


def _oracle_alignment(measured: Mapping[str, Mapping[str, Any]],
                      gt_rows: list[dict[str, Any]],
                      assignment: Mapping[str, Any]) -> dict[str, Any] | None:
    """Object-centre similarity fit (evaluation-side upper bound of mapping)."""
    src, dst = [], []
    assignments = assignment.get("assignments") or {}
    gt_by_id = {str(r["id"]): np.asarray(r["center"], dtype=float) for r in gt_rows}
    for gid, comps in assignments.items():
        comps = [str(c) for c in comps if str(c) in measured]
        if not comps or gid not in gt_by_id:
            continue
        lo = np.min([np.asarray(measured[c]["min"]) for c in comps], axis=0)
        hi = np.max([np.asarray(measured[c]["max"]) for c in comps], axis=0)
        # measured centres are in GT frame (A applied); invert to runtime frame
        src.append(((lo + hi) / 2.0))
        dst.append(gt_by_id[gid])
    if len(src) < 3:
        return None
    src_gtframe = np.stack(src)
    dst = np.stack(dst)
    # We need runtime->GT; measured centres were already A(runtime).  Fit the
    # residual correction in the GT frame: dst ~ s2 R2 (A p) + t2 then compose.
    corr = _umeyama(src_gtframe, dst)
    return corr


def _align_with_mask(points: np.ndarray, corr: Mapping[str, Any]) -> np.ndarray:
    R = np.asarray(corr["rotation"], dtype=float)
    s = float(corr["scale"])
    t = np.asarray(corr["translation"], dtype=float)
    return s * (np.asarray(points, dtype=float) @ R.T) + t


def decompose_scene(scene: str, *, run_root: Path, scene_root: Path,
                    p2_root: Path, alignment_method: str = "umeyama",
                    assignment_version: str = "semantic_v2") -> dict[str, Any]:
    from tools.phase8.gap_closure_eval import (
        _scene_alignment, assign_predictions_to_gt, predicted_object_boxes,
        transform_box)

    run_dir = run_root / scene
    scene_dir = scene_root / scene
    p2_dir = p2_root / scene
    gt_dir = scene_root / "_gt" / scene
    plan = _read(run_dir / "scene" / "plan.json")
    plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
    gt_objects = _read(gt_dir / "gt_objects.json").get("objects") or []
    est_cameras = p2_dir / "runtime_input" / "cameras.json"
    if not est_cameras.exists():
        est_cameras = p2_dir / "estimated_cameras.json"
    gt_cameras = gt_dir / "cameras.json"
    alignment = _scene_alignment(est_cameras, gt_cameras, p2_dir, gt_dir,
                                 alignment_method)

    xml = run_dir / "scene" / "scene.xml"
    raw_delivered = predicted_object_boxes(xml) if xml.exists() else {}
    delivered = {oid: transform_box(box, alignment)
                 for oid, box in raw_delivered.items()}
    measured = _measured_boxes(run_dir, alignment, plan_map)
    assignment = assign_predictions_to_gt(gt_objects, delivered, plan_map,
                                          version=assignment_version)
    gt_rows = [dict(r) for r in gt_objects]

    delivered_merged = _merge_by_assignment(assignment, delivered, gt_rows)
    measured_merged = _merge_by_assignment(assignment, measured, gt_rows)
    m_delivered = _metrics(gt_rows, delivered_merged)
    m_measured = _metrics(gt_rows, measured_merged)
    # Perfect-measurement counterfactual: only GT objects that the measurement
    # stage actually matched (present in measured_merged) are set to their GT
    # centre; unmatched GT stays a failure (paper denominator rule).  The
    # unmatched/coverage bucket is reported separately.
    perfect_merged = {str(r["id"]): {"id": str(r["id"]),
                                     "center": list(r["center"]),
                                     "bbox_min": list(r["bbox_min"]),
                                     "bbox_max": list(r["bbox_max"]),
                                     "components": [str(r["id"])]}
                      for r in gt_rows if str(r["id"]) in measured_merged}
    m_perfect = _metrics(gt_rows, perfect_merged)

    # --- per-object decomposition (matched GT rows) ----------------------
    obj_rows = []
    for row in gt_rows:
        gid = str(row["id"])
        g = np.asarray(row["center"], dtype=float)
        d_entry = delivered_merged.get(gid)
        m_entry = measured_merged.get(gid)
        comps = [str(c) for c in (assignment.get("assignments") or {}).get(gid) or []]
        if d_entry is None or m_entry is None:
            obj_rows.append({
                "gt_id": gid, "matched": False,
                "components": comps,
                "reason": "unmatched_gt" if d_entry is None else "no_facts_box",
            })
            continue
        d = np.asarray(d_entry["center"], dtype=float)
        m = np.asarray(m_entry["center"], dtype=float)
        e_total = d - g
        e_assembly = d - m
        e_meas = m - g
        norm_total = float(np.linalg.norm(e_total))
        # Signed contribution of the assembly stage: projection of the
        # assembly residual onto the total error direction (positive = the
        # assembly stage made the error worse; negative = fit/placement moved
        # the delivered geometry away from the carved box and closer to GT).
        signed_asm = (float(np.dot(e_assembly, e_total)) / norm_total
                      if norm_total > 1e-9 else 0.0)
        beneficial = norm_total <= float(np.linalg.norm(e_meas))
        obj_rows.append({
            "gt_id": gid, "matched": True, "components": comps,
            "gt_center": g.tolist(),
            "delivered_center": d.tolist(),
            "measured_center": m.tolist(),
            "error_total_m": norm_total,
            "error_assembly_m": float(np.linalg.norm(e_assembly)),
            "error_measurement_m": float(np.linalg.norm(e_meas)),
            "signed_assembly_projection_m": signed_asm,
            "assembly_beneficial": bool(beneficial),
            "vec_total": e_total.tolist(),
            "vec_assembly": e_assembly.tolist(),
            "vec_measurement": e_meas.tolist(),
            "tolerance_m": float(max(0.25 * row.get("diagonal", 0.0), 0.10)),
            "passed": bool(norm_total
                           <= max(0.25 * float(row.get("diagonal", 0.0)), 0.10)),
        })

    matched = [r for r in obj_rows if r.get("matched")]
    n_gt = len(gt_rows)
    n_matched = len(matched)
    n_unmatched = n_gt - n_matched
    tol = sum(1.0 for r in matched if r["passed"]) / n_gt if n_gt else None

    # --- alignment-level mapping residual --------------------------------
    # camera centre residuals per view after Umeyama
    est = _read(est_cameras)
    gt = _read(gt_cameras)
    est_views = {str(v["name"]): v for v in est.get("views") or []}
    gt_views = {str(v["name"]): v for v in gt.get("views") or []}
    names = [n for n in gt_views if n in est_views]
    from tools.phase8.eval_camera_quality import _center_and_rotation

    cam_res = []
    for n in names:
        c_est, _ = _center_and_rotation(est_views[n])
        c_gt, _ = _center_and_rotation(gt_views[n])
        c_map = _transform_point(c_est, alignment)
        cam_res.append(float(np.linalg.norm(c_map - c_gt)))
    cam_rms = float(np.sqrt(np.mean(np.square(cam_res)))) if cam_res else None

    # object-oracle residual correction (upper bound of mapping misalignment)
    corr = _oracle_alignment(measured, gt_rows, assignment)
    oracle = None
    if corr is not None:
        def _apply_corr_to_merged(merged):
            out = {}
            for gid, entry in merged.items():
                c = _align_with_mask(np.asarray(entry["center"], dtype=float), corr)
                out[gid] = dict(entry, center=c.tolist())
            return out
        m_meas_oracle = _metrics(gt_rows, _apply_corr_to_merged(measured_merged))
        m_deliv_oracle = _metrics(gt_rows, _apply_corr_to_merged(delivered_merged))
        # per-object mapping vs residual-measurement under oracle correction
        map_norms, rem_norms = [], []
        for r in matched:
            m = np.asarray(r["measured_center"], dtype=float)
            m_corr = _align_with_mask(m, corr)
            map_norms.append(float(np.linalg.norm(m_corr - m)))
            rem_norms.append(float(np.linalg.norm(m_corr - np.asarray(r["gt_center"]))))
        oracle = {
            "correction_scale": float(corr["scale"]),
            "correction_translation": corr["translation"],
            "measured_oracle": {k: m_meas_oracle[k] for k in
                                ("obj_at_25", "pair_at_10cm", "ocd_cm")},
            "delivered_oracle": {k: m_deliv_oracle[k] for k in
                                 ("obj_at_25", "pair_at_10cm", "ocd_cm")},
            "object_mapping_residual_mean_m": float(np.mean(map_norms)) if map_norms else None,
            "object_residual_measurement_mean_m": float(np.mean(rem_norms)) if rem_norms else None,
        }

    # --- Pair@10cm breakdown ---------------------------------------------
    pair_rows = []
    for row in gt_rows:
        pass
    # use measured_merged for pair structure on matched GT ids
    from p2s.metrics.placement import pair_at_10cm

    gt_for_pair = [r for r in gt_rows if str(r["id"]) in measured_merged
                   and str(r["id"]) in delivered_merged]
    if len(gt_for_pair) >= 2:
        pair_detail = pair_at_10cm(gt_for_pair, delivered_merged)["details"]
        for item in pair_detail:
            a, b = item["pair"]
            ga = np.asarray(next(r["center"] for r in gt_rows if str(r["id"]) == a), dtype=float)
            gb = np.asarray(next(r["center"] for r in gt_rows if str(r["id"]) == b), dtype=float)
            da = np.asarray(delivered_merged[a]["center"], dtype=float)
            db = np.asarray(delivered_merged[b]["center"], dtype=float)
            ma = np.asarray(measured_merged[a]["center"], dtype=float)
            mb = np.asarray(measured_merged[b]["center"], dtype=float)
            gt_off = ga - gb
            del_off = da - db
            meas_off = ma - mb
            pair_rows.append({
                "pair": [a, b],
                "offset_error_total_m": float(np.linalg.norm(del_off - gt_off)),
                "offset_error_assembly_m": float(np.linalg.norm(del_off - meas_off)),
                "offset_error_measurement_m": float(np.linalg.norm(meas_off - gt_off)),
                "passed_total": bool(np.linalg.norm(del_off - gt_off) <= 0.10),
                "passed_measured": bool(np.linalg.norm(meas_off - gt_off) <= 0.10),
                "gt_offset": gt_off.tolist(),
                "assembly_offset_delta": (del_off - meas_off).tolist(),
                "measurement_offset_delta": (meas_off - gt_off).tolist(),
            })

    pair_summary = None
    if pair_rows:
        pair_summary = {
            "n_pairs": len(pair_rows),
            "passed_total": int(sum(1 for p in pair_rows if p["passed_total"])),
            "passed_measured": int(sum(1 for p in pair_rows if p["passed_measured"])),
            "mean_offset_error_total_m": float(np.mean([p["offset_error_total_m"] for p in pair_rows])),
            "mean_offset_error_assembly_m": float(np.mean([p["offset_error_assembly_m"] for p in pair_rows])),
            "mean_offset_error_measurement_m": float(np.mean([p["offset_error_measurement_m"] for p in pair_rows])),
        }

    def _share(a: float | None, b: float | None) -> float | None:
        if a is None or b is None or abs(a) < 1e-12:
            return None
        return float((a - b) / a)

    scene_out = {
        "scene_id": scene,
        "gt_objects": n_gt,
        "matched_objects": n_matched,
        "unmatched_gt": [r["gt_id"] for r in obj_rows if not r.get("matched")],
        "alignment": {
            "rms_m": alignment.get("rms_m"),
            "camera_rms_m": cam_rms,
            "scale": alignment.get("scale"),
            "translation": alignment.get("translation"),
        },
        "mean_center_error_m": {
            "total": float(np.mean([r["error_total_m"] for r in matched])) if matched else None,
            "assembly": float(np.mean([r["error_assembly_m"] for r in matched])) if matched else None,
            "measurement": float(np.mean([r["error_measurement_m"] for r in matched])) if matched else None,
        },
        "metrics": {
            "delivered": {k: m_delivered[k] for k in
                          ("obj_at_25", "pair_at_10cm", "ocd_cm", "matched_objects")},
            "measured_ideal_assembly": {k: m_measured[k] for k in
                                        ("obj_at_25", "pair_at_10cm", "ocd_cm", "matched_objects")},
            "perfect_measurement": {k: m_perfect[k] for k in
                                    ("obj_at_25", "pair_at_10cm", "ocd_cm")},
        },
        "signed_assembly": {
            "mean_signed_projection_m": float(np.mean(
                [r["signed_assembly_projection_m"] for r in matched])) if matched else None,
            "beneficial_count": int(sum(1 for r in matched if r["assembly_beneficial"])),
            "harmful_count": int(sum(1 for r in matched if not r["assembly_beneficial"])),
        },
        "matched_rate": (n_matched / n_gt) if n_gt else None,
        "attribution": {
            "assembly_obj_loss": _share(m_measured.get("obj_at_25"), m_delivered.get("obj_at_25")),
            "measurement_obj_loss": _share(m_perfect.get("obj_at_25"), m_measured.get("obj_at_25")),
            "assembly_pair_loss": _share(m_measured.get("pair_at_10cm"), m_delivered.get("pair_at_10cm")),
            "measurement_pair_loss": _share(m_perfect.get("pair_at_10cm"), m_measured.get("pair_at_10cm")),
            "assembly_ocd_share": _share(m_delivered.get("ocd_cm"), m_measured.get("ocd_cm")),
            "measurement_ocd_share": _share(m_measured.get("ocd_cm"), m_perfect.get("ocd_cm")),
            "unmatched_gt_count": n_unmatched,
        },
        "oracle_alignment": oracle,
        "pair_summary": pair_summary,
        "objects": obj_rows,
        "pairs": pair_rows,
    }
    return scene_out


def aggregate(scenes: list[dict[str, Any]]) -> dict[str, Any]:
    ok_scenes = [s for s in scenes if s.get("metrics", {}).get("delivered", {}).get("obj_at_25") is not None]

    def _mean(vals):
        vals = [v for v in vals if v is not None]
        return float(statistics.mean(vals)) if vals else None

    out = {
        "delivered": {
            "obj_at_25": _mean([s["metrics"]["delivered"]["obj_at_25"] for s in ok_scenes]),
            "pair_at_10cm": _mean([s["metrics"]["delivered"]["pair_at_10cm"] for s in ok_scenes]),
            "ocd_cm": _mean([s["metrics"]["delivered"]["ocd_cm"] for s in ok_scenes]),
        },
        "measured_ideal_assembly": {
            "obj_at_25": _mean([s["metrics"]["measured_ideal_assembly"]["obj_at_25"] for s in ok_scenes]),
            "pair_at_10cm": _mean([s["metrics"]["measured_ideal_assembly"]["pair_at_10cm"] for s in ok_scenes]),
            "ocd_cm": _mean([s["metrics"]["measured_ideal_assembly"]["ocd_cm"] for s in ok_scenes]),
        },
        "perfect_measurement": {
            "obj_at_25": _mean([s["metrics"]["perfect_measurement"]["obj_at_25"] for s in ok_scenes]),
            "pair_at_10cm": _mean([s["metrics"]["perfect_measurement"]["pair_at_10cm"] for s in ok_scenes]),
            "ocd_cm": _mean([s["metrics"]["perfect_measurement"]["ocd_cm"] for s in ok_scenes]),
        },
        "oracle_alignment_delivered": {
            "obj_at_25": _mean([(s.get("oracle_alignment") or {}).get("delivered_oracle", {}).get("obj_at_25") for s in ok_scenes]),
            "pair_at_10cm": _mean([(s.get("oracle_alignment") or {}).get("delivered_oracle", {}).get("pair_at_10cm") for s in ok_scenes]),
            "ocd_cm": _mean([(s.get("oracle_alignment") or {}).get("delivered_oracle", {}).get("ocd_cm") for s in ok_scenes]),
        },
        "oracle_alignment_measured": {
            "obj_at_25": _mean([(s.get("oracle_alignment") or {}).get("measured_oracle", {}).get("obj_at_25") for s in ok_scenes]),
            "pair_at_10cm": _mean([(s.get("oracle_alignment") or {}).get("measured_oracle", {}).get("pair_at_10cm") for s in ok_scenes]),
            "ocd_cm": _mean([(s.get("oracle_alignment") or {}).get("measured_oracle", {}).get("ocd_cm") for s in ok_scenes]),
        },
        "mean_center_error_m": {
            "total": _mean([s["mean_center_error_m"]["total"] for s in ok_scenes]),
            "assembly": _mean([s["mean_center_error_m"]["assembly"] for s in ok_scenes]),
            "measurement": _mean([s["mean_center_error_m"]["measurement"] for s in ok_scenes]),
        },
        "camera_alignment_rms_m": _mean([s["alignment"]["camera_rms_m"] for s in ok_scenes]),
        "camera_alignment_scale": _mean([s["alignment"]["scale"] for s in ok_scenes]),
        "matched_objects_total": int(sum(s["matched_objects"] for s in scenes)),
        "unmatched_gt_total": int(sum(s["objects"].__len__() for s in scenes) - sum(s["matched_objects"] for s in scenes)),
        "matched_rate": (sum(s["matched_objects"] for s in scenes)
                         / max(1, sum(len(s["objects"]) for s in scenes))),
        "signed_assembly": {
            "mean_signed_projection_m": _mean([
                (s.get("signed_assembly") or {}).get("mean_signed_projection_m")
                for s in scenes]),
            "beneficial_count": int(sum((s.get("signed_assembly") or {}).get("beneficial_count", 0) for s in scenes)),
            "harmful_count": int(sum((s.get("signed_assembly") or {}).get("harmful_count", 0) for s in scenes)),
        },
        "pair_summary": {
            key: _mean([(s.get("pair_summary") or {}).get(key) for s in scenes])
            for key in ("mean_offset_error_total_m", "mean_offset_error_assembly_m",
                        "mean_offset_error_measurement_m")
        },
    }
    # error shares from mean center errors
    err = out["mean_center_error_m"]
    if err["total"] and err["assembly"] is not None and err["measurement"] is not None:
        out["error_shares_by_mean_norm"] = {
            "assembly": err["assembly"] / (err["assembly"] + err["measurement"]),
            "measurement": err["measurement"] / (err["assembly"] + err["measurement"]),
        }
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-root", default=str(DEFAULT_RUN_ROOT))
    parser.add_argument("--scene-root", default=str(DEFAULT_SCENE_ROOT))
    parser.add_argument("--p2-root", default=str(DEFAULT_P2_ROOT))
    parser.add_argument("--scenes", default=",".join(SCENES))
    parser.add_argument("--alignment-method", default="umeyama",
                        choices=["umeyama", "plane_anchored"])
    parser.add_argument("--assignment-version", default="semantic_v2",
                        choices=["semantic_v2", "v1_legacy"])
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)
    scenes = []
    for scene in [s.strip() for s in args.scenes.split(",") if s.strip()]:
        try:
            res = decompose_scene(scene, run_root=Path(args.run_root),
                                  scene_root=Path(args.scene_root),
                                  p2_root=Path(args.p2_root),
                                  alignment_method=args.alignment_method,
                                  assignment_version=args.assignment_version)
        except Exception as exc:  # keep going; report the failure honestly
            res = {"scene_id": scene, "error": f"{type(exc).__name__}: {exc}"}
        scenes.append(res)
        print(f"[residual] {scene}: "
              f"delivered={res.get('metrics', {}).get('delivered')} "
              f"measured={res.get('metrics', {}).get('measured_ideal_assembly')} "
              f"err={res.get('error')}", flush=True)
    payload = {
        "stage": "phase10_p0_placement_residual",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "run_root": str(args.run_root),
        "scene_root": str(args.scene_root),
        "p2_root": str(args.p2_root),
        "alignment_method": args.alignment_method,
        "assignment_version": args.assignment_version,
        "decomposition": ["mapping", "measurement", "assembly"],
        "aggregate": aggregate(scenes),
        "scenes": scenes,
    }
    _write(Path(args.out), payload)
    print(f"[residual] WROTE {args.out}")
    print(json.dumps(payload["aggregate"], indent=2, default=float))
    return 0


if __name__ == "__main__":
    sys.exit(main())
