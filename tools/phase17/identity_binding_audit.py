#!/usr/bin/env python3
"""Phase 17 P0: wrong-assignment root-cause three-way audit (evaluation side).

Decomposes the 55 wrong-assignment GT rows of the Phase 16 terminal baseline
(``runs_p16/p0/gt_unmatched_audit_baseline.json``; 29 exchange + 26 center)
into three pre-registered causes (``~/robot/pixel2sim_phase17_plan.md`` §8 P0):

  * ``binding_error``          — the GT object's visible mask set disagrees with
                                 the predicted instance's per-view masks
                                 (definition: views whose optimal match IoU is
                                 < 0.5 are at least half of the GT-visible
                                 views);
  * ``lift_3d_obb_error``      — binding consistent, but the predicted
                                 measurement box center (mapped to the GT frame
                                 with the frozen Umeyama alignment) differs from
                                 the GT-mask point-cloud lifted 3-D box center
                                 by > 0.1 m;
  * ``placement_error``        — binding and measurement consistent, but the
                                 delivered pose box center deviates from the
                                 measurement box center by > 0.1 m.

Fields per row (join key = ``(scene_id, gt_id)``, one-to-one with the 55
baseline rows): ``{scene_id, gt_id, bucket, cause, binding_error_views,
meas_center_delta_m, placement_delta_m}`` plus evidence fields.

GT is read on the evaluation side ONLY (never fed to any runtime artifact).
The output also records the pre-registered go/no-go rates:
  * binding_error rate < 5% -> P1 negative result / removed;
  * placement_error rate < 5% -> P2a negative result / removed.

    python3 tools/phase17/identity_binding_audit.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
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
GT_ROOT = DATA_ROOT / "scenes_p8" / "_gt"
P2_ROOT = DATA_ROOT / "runs_p8" / "p2"
GT_DEPTH_CACHE = DATA_ROOT / "runs_p13" / "p4" / "cache" / "gt_depth"
BASELINE_AUDIT = DATA_ROOT / "runs_p16" / "p0" / "gt_unmatched_audit_baseline.json"
P15_BUCKETS = DATA_ROOT / "runs_p15" / "p0" / "assignment_bucket_audit.json"
BASE_ARM = DATA_ROOT / "runs_p16" / "base_arm"
P15_FALLBACK_ARM = DATA_ROOT / "runs_p15" / "p3" / "arms" / "combination_p15"
DEFAULT_OUT = DATA_ROOT / "runs_p17" / "p0" / "identity_binding_audit.json"

BINDING_IOU_THRESHOLD = 0.5
LIFT_DELTA_THRESHOLD_M = 0.1
PLACEMENT_DELTA_THRESHOLD_M = 0.1
GO_NO_GO_RATE_THRESHOLD = 0.05
POINT_LOW_PCT = 5.0
POINT_HIGH_PCT = 95.0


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


def _gt_depths(scene: str, views: list[str]) -> dict[str, np.ndarray]:
    out: dict[str, np.ndarray] = {}
    cache = GT_DEPTH_CACHE / scene
    missing: list[str] = []
    for view in views:
        path = cache / f"{view}.npy"
        if path.exists():
            out[view] = np.asarray(np.load(path), dtype=np.float64)
        else:
            missing.append(view)
    if missing:
        from p2s.scene_loop.render import render_scene
        rendered = render_scene(GT_ROOT / scene, GT_ROOT / scene / "cameras.json",
                                views=missing, modes=("depth",),
                                source_xml=GT_ROOT / scene / "scene.xml")
        for view in missing:
            depth = np.asarray(rendered["depth"][view], dtype=np.float64)
            cache.mkdir(parents=True, exist_ok=True)
            np.save(cache / f"{view}.npy", depth.astype(np.float32))
            out[view] = depth
    return out


def _gt_masks_for_scene(scene: str) -> tuple[dict[str, dict[str, np.ndarray]],
                                             dict[str, dict[str, np.ndarray]]]:
    """GT visible masks per GT object per view from GT depth + GT boxes.

    Returns (masks[gt_id][view], points[gt_id][view]) with points the GT-frame
    3-D back-projected points of the mask pixels.
    """
    from p2s.measurement.carving import backproject_view

    cameras = _read(GT_ROOT / scene / "cameras.json")
    views = {str(v["name"]): v for v in cameras.get("views") or []}
    depths = _gt_depths(scene, list(views))
    gt_objects = _read(GT_ROOT / scene / "gt_objects.json").get("objects") or []
    boxes = []
    for row in gt_objects:
        lo = np.asarray(row["bbox_min"], dtype=float) - 0.01
        hi = np.asarray(row["bbox_max"], dtype=float) + 0.01
        vol = float(np.prod(np.maximum(hi - lo, 1e-6)))
        boxes.append((str(row["id"]), lo, hi, vol))
    masks: dict[str, dict[str, np.ndarray]] = {gid: {} for gid, _, _, _ in boxes}
    points: dict[str, dict[str, np.ndarray]] = {gid: {} for gid, _, _, _ in boxes}
    for name in sorted(views):
        if name not in depths:
            continue
        depth = depths[name]
        valid = np.isfinite(depth) & (depth > 1e-6)
        ys, xs = np.nonzero(valid)
        pts = backproject_view(valid, depth, views[name])
        best_vol = np.full(len(pts), np.inf)
        best_idx = np.full(len(pts), -1, dtype=int)
        for idx, (_gid, lo, hi, vol) in enumerate(boxes):
            inside = np.all((pts >= lo) & (pts <= hi), axis=1)
            better = inside & (vol < best_vol)
            best_vol[better] = vol
            best_idx[better] = idx
        for idx, (gid, _lo, _hi, _vol) in enumerate(boxes):
            mask = np.zeros(depth.shape, dtype=bool)
            sel = best_idx == idx
            mask[ys[sel], xs[sel]] = True
            masks[gid][name] = mask
            points[gid][name] = pts[sel]
    return masks, points


def _robust_box_center(points_list: list[np.ndarray]) -> list[float] | None:
    if not points_list:
        return None
    pts = np.concatenate([p for p in points_list if len(p)], axis=0) \
        if any(len(p) for p in points_list) else np.zeros((0, 3))
    if len(pts) == 0:
        return None
    lo = np.percentile(pts, POINT_LOW_PCT, axis=0)
    hi = np.percentile(pts, POINT_HIGH_PCT, axis=0)
    return ((lo + hi) / 2.0).tolist()


def _iou(a: np.ndarray | None, b: np.ndarray | None) -> float:
    if a is None or b is None:
        return 0.0
    if a.shape != b.shape:
        return 0.0
    inter = int(np.count_nonzero(a & b))
    union = int(np.count_nonzero(a | b))
    return float(inter / union) if union else 0.0


def _transform_point(point: list[float], alignment: dict[str, Any]) -> np.ndarray:
    R = np.asarray(alignment["rotation"], dtype=float)
    s = float(alignment["scale"])
    t = np.asarray(alignment["translation"], dtype=float)
    p = np.asarray(point, dtype=float)
    return s * (p @ R.T) + t


def _primary_pred(row: dict[str, Any], bucket_row: dict[str, Any]) -> str | None:
    if bucket_row.get("pred_id"):
        return str(bucket_row["pred_id"])
    status = str(row.get("status") or "")
    if status == "wrong_assignment_center":
        comps = row.get("assigned_components") or []
        if comps:
            return str(comps[0])
    compat = row.get("compatible_measured") or []
    return str(compat[0]) if compat else None


def _load_object_masks(arm_root: Path, scene: str, oid: str) -> dict[str, np.ndarray]:
    for root in (arm_root, P15_FALLBACK_ARM):
        mask_dir = root / scene / "objects" / oid / "evidence" / "mask"
        if mask_dir.is_dir():
            masks = {}
            for path in sorted(mask_dir.glob("*.npy")):
                try:
                    masks[path.stem] = np.asarray(np.load(path), dtype=bool)
                except (OSError, ValueError):
                    continue
            if masks:
                return masks
    return {}


def _facts_bbox(run_dir: Path, oid: str) -> dict[str, Any] | None:
    facts = _read(run_dir / "objects" / oid / "facts.json")
    bbox = facts.get("bbox") or {}
    if bbox.get("center") is None or bbox.get("min") is None:
        return None
    return bbox


def audit(arm_root: Path = BASE_ARM, out_path: Path | None = None) -> dict[str, Any]:
    baseline = _read(BASELINE_AUDIT)
    rows = [r for r in (baseline.get("rows") or [])
            if str(r.get("status") or "").startswith("wrong_assignment")]
    buckets = _read(P15_BUCKETS)
    bucket_rows: dict[str, dict[str, Any]] = {}
    for list_key in ("exchange_consumed", "center_error"):
        for row in ((buckets.get("buckets") or {}).get(list_key) or {}).get("rows") or []:
            bucket_rows[f"{row.get('scene_id')}::{row.get('gt_id')}"] = row

    from tools.phase8.gap_closure_eval import (predicted_object_boxes,
                                               scene_similarity_alignment)

    alignment_cache: dict[str, dict[str, Any]] = {}
    scene_cache: dict[str, dict[str, Any]] = {}
    out_rows: list[dict[str, Any]] = []
    cause_counts: dict[str, int] = {}
    bucket_causes: dict[str, dict[str, int]] = {}
    for row in rows:
        scene = str(row["scene_id"])
        gid = str(row["gt_id"])
        bucket = ("exchange" if row.get("status") == "wrong_assignment_consumed"
                  else "center")
        if scene not in scene_cache:
            masks, points = _gt_masks_for_scene(scene)
            alignment = scene_similarity_alignment(
                P2_ROOT / scene / "runtime_input" / "cameras.json",
                GT_ROOT / scene / "cameras.json")
            alignment_cache[scene] = alignment
            raw_boxes = predicted_object_boxes(
                arm_root / scene / "scene" / "scene.xml")
            scene_cache[scene] = {"masks": masks, "points": points,
                                  "raw_boxes": raw_boxes}
        cache = scene_cache[scene]
        alignment = alignment_cache[scene]
        gt_masks = cache["masks"].get(gid) or {}
        gt_points = cache["points"].get(gid) or {}
        brow = bucket_rows.get(f"{scene}::{gid}") or {}
        pred_id = _primary_pred(row, brow)
        pred_masks = (_load_object_masks(arm_root, scene, pred_id)
                      if pred_id else {})

        visible_views = sorted(v for v, m in gt_masks.items() if m.any())
        ious = {v: _iou(pred_masks.get(v), gt_masks.get(v))
                for v in visible_views}
        binding_error_views = sum(1 for v in visible_views
                                  if ious[v] < BINDING_IOU_THRESHOLD)
        n_visible = len(visible_views)
        binding_error = bool(n_visible > 0
                             and binding_error_views * 2 >= n_visible)

        gt_cloud_center = _robust_box_center(
            [gt_points.get(v) for v in visible_views
             if v in gt_points] if visible_views else [])
        facts = _facts_bbox(arm_root / scene, pred_id) if pred_id else None
        meas_center_delta = None
        if facts is not None and gt_cloud_center is not None:
            meas_gt = _transform_point(facts["center"], alignment)
            meas_center_delta = float(
                np.linalg.norm(meas_gt - np.asarray(gt_cloud_center, dtype=float)))
        placement_delta = None
        raw_box = ((cache["raw_boxes"] or {}).get(pred_id)
                   if pred_id else None)
        if raw_box is not None and facts is not None:
            placement_delta = float(
                np.linalg.norm(np.asarray(raw_box["center"], dtype=float)
                               - np.asarray(facts["center"], dtype=float)))

        if binding_error:
            cause = "binding_error"
        elif meas_center_delta is not None and \
                meas_center_delta > LIFT_DELTA_THRESHOLD_M:
            cause = "lift_3d_obb_error"
        elif placement_delta is not None and \
                placement_delta > PLACEMENT_DELTA_THRESHOLD_M:
            cause = "placement_error"
        else:
            cause = "other_below_threshold"

        cause_counts[cause] = cause_counts.get(cause, 0) + 1
        bucket_causes.setdefault(bucket, {})
        bucket_causes[bucket][cause] = bucket_causes[bucket].get(cause, 0) + 1
        out_rows.append({
            "scene_id": scene,
            "gt_id": gid,
            "bucket": bucket,
            "status": row.get("status"),
            "category": row.get("category"),
            "pred_id": pred_id,
            "cause": cause,
            "binding_error_views": int(binding_error_views),
            "gt_visible_views": int(n_visible),
            "binding_error": binding_error,
            "binding_iou_per_view": {v: float(ious[v]) for v in visible_views},
            "meas_center_delta_m": meas_center_delta,
            "placement_delta_m": placement_delta,
            "thresholds_m": {"lift_3d_obb": LIFT_DELTA_THRESHOLD_M,
                             "placement": PLACEMENT_DELTA_THRESHOLD_M},
            "evidence": {
                "gt_masks_source": "GT depth (runs_p13/p4/cache/gt_depth) + GT bbox",
                "pred_mask_dir": str(arm_root / scene / "objects" / str(pred_id)
                                     / "evidence" / "mask") if pred_id else None,
                "facts_bbox_center": (facts or {}).get("center"),
                "gt_cloud_center": gt_cloud_center,
                "raw_box_center": (raw_box or {}).get("center"),
                "alignment_scale": float(alignment.get("scale", 1.0)),
            },
        })
    n = len(out_rows)
    binding_count = cause_counts.get("binding_error", 0)
    placement_count = cause_counts.get("placement_error", 0)
    binding_rate = (binding_count / n) if n else 0.0
    placement_rate = (placement_count / n) if n else 0.0
    payload = {
        "stage": "phase17_p0_identity_binding_audit",
        "generated_at": _now(),
        "diagnostic_note": (
            "Evaluation-side only: GT masks/depth/boxes are read here to "
            "attribute the wrong-assignment bucket; never fed to runtime "
            "plan/facts/program/scene/appearance."),
        "run_root": str(arm_root),
        "baseline_audit": str(BASELINE_AUDIT),
        "n_rows": n,
        "n_baseline_wrong_assignment": len(rows),
        "join_key": ["scene_id", "gt_id"],
        "cause_counts": cause_counts,
        "bucket_cause_counts": bucket_causes,
        "rates": {
            "binding_error_rate": binding_rate,
            "placement_error_rate": placement_rate,
            "lift_3d_obb_error_rate": (cause_counts.get("lift_3d_obb_error", 0)
                                       / n) if n else 0.0,
            "other_rate": (cause_counts.get("other_below_threshold", 0)
                           / n) if n else 0.0,
        },
        "thresholds": {
            "binding_iou_per_view": BINDING_IOU_THRESHOLD,
            "binding_views_fraction": 0.5,
            "lift_center_delta_m": LIFT_DELTA_THRESHOLD_M,
            "placement_delta_m": PLACEMENT_DELTA_THRESHOLD_M,
            "point_box_percentiles": [POINT_LOW_PCT, POINT_HIGH_PCT],
            "go_no_go_negative_below_rate": GO_NO_GO_RATE_THRESHOLD,
        },
        "go_no_go": {
            "p1_identity_binding": {
                "binding_error_rate": binding_rate,
                "threshold_below_negative": GO_NO_GO_RATE_THRESHOLD,
                "go": bool(binding_rate >= GO_NO_GO_RATE_THRESHOLD),
                "verdict": ("go" if binding_rate >= GO_NO_GO_RATE_THRESHOLD
                            else "no_go_negative_result_p1_removed"),
            },
            "p2a_local_pose": {
                "placement_error_rate": placement_rate,
                "threshold_below_negative": GO_NO_GO_RATE_THRESHOLD,
                "go": bool(placement_rate >= GO_NO_GO_RATE_THRESHOLD),
                "verdict": ("go" if placement_rate >= GO_NO_GO_RATE_THRESHOLD
                            else "no_go_negative_result_p2a_removed"),
            },
        },
        "rows": out_rows,
    }
    out = Path(out_path) if out_path else DEFAULT_OUT
    _write(out, payload)
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arm-root", default=str(BASE_ARM))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)
    payload = audit(Path(args.arm_root), Path(args.out))
    print(f"WROTE {args.out}")
    print(json.dumps({k: payload[k] for k in (
        "n_rows", "cause_counts", "bucket_cause_counts", "rates",
        "go_no_go")}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
