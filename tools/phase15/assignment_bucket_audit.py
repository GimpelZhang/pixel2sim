#!/usr/bin/env python3
"""Phase 15 P0: 56-bucket wrong-assignment subdivision audit (machine-readable).

Decomposes the Phase 14 wrong-assignment main bucket (56/90 GT objects) into
the two frozen sub-buckets and writes
``runs_p15/p0/assignment_bucket_audit.json``:

* **exchange / consumed bucket (30 rows)** — the GT object has compatible
  measured predictions but they were consumed by other GT objects under the
  frozen ``semantic_v2`` evaluator.  Each row records
  ``(pred_id, gt_wanted, gt_actual, same_category, fingerprint_distinguishable)``
  plus the full consumed assignment list.
* **center-error bucket (26 rows)** — the GT object is matched/assigned but
  the merged delivered center error exceeds the E.3.3 tolerance.  Each row
  records ``(pred_id, gt_id, center_error_m, tolerance_m, repairable_subset)``
  with the design-side tiers ``<0.5 m repairable`` / ``0.5-0.6 m boundary`` /
  ``>0.6 m hard`` plus the measured center-error distribution.

Every row carries evidence links (audit source, run dir, scene.xml) and the
P14 decomposition migration linkage.  ``fingerprint_distinguishable`` is an
*evaluation-side diagnostic only*: it compares the observed appearance
statistics (RGB histogram over masked observation pixels) of the consumed
prediction with the GT-wanted region sampled from runtime RGB-D, so the
bridge table can bound P1's expected yield.  GT is read only on this
evaluation side; the runtime mechanism (P1 instance fingerprint) never sees
it.

    python3 tools/phase15/assignment_bucket_audit.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import re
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
P14_RUNS = Path("/mnt/E/pixel2sim/runs_p14")
P15_RUNS = Path("/mnt/E/pixel2sim/runs_p15")
P2_ROOT = Path("/mnt/E/pixel2sim/runs_p8/p2")
GT_ROOT = Path("/mnt/E/pixel2sim/scenes_p8/_gt")
P14_DELIVERED_RUN = P14_RUNS / "p1" / "arms" / "combination"
P14_MIGRATION_FILE = P14_RUNS / "p1" / "gt_unmatched_migration.json"
P14_BEFORE_AUDIT = P14_RUNS / "p0" / "gt_unmatched_audit_baseline.json"
P14_AFTER_AUDIT = P14_RUNS / "p1" / "gt_unmatched_audit_after.json"

REPAIRABLE_MAX_M = 0.5
HARD_MIN_M = 0.6
FINGERPRINT_HIST_BINS = 4
FINGERPRINT_DISTINGUISHABLE_MIN_DIST = 0.25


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


def _rgb_hist(pixels: np.ndarray) -> list[float] | None:
    if pixels is None or len(pixels) == 0:
        return None
    arr = np.asarray(pixels, dtype=np.float64)
    if arr.ndim == 2 and arr.shape[1] >= 3:
        arr = arr[:, :3]
    elif arr.ndim == 3 and arr.shape[2] >= 3:
        arr = arr[..., :3].reshape(-1, 3)
    else:
        return None
    bins = FINGERPRINT_HIST_BINS
    idx = np.clip((arr / 255.0 * bins).astype(int), 0, bins - 1)
    flat = (idx[:, 0] * bins + idx[:, 1]) * bins + idx[:, 2]
    hist = np.bincount(flat, minlength=bins ** 3).astype(np.float64)
    total = hist.sum()
    if total <= 0:
        return None
    return (hist / total).tolist()


def _hist_intersection(a: list[float] | None,
                       b: list[float] | None) -> float | None:
    if a is None or b is None or len(a) != len(b):
        return None
    va = np.asarray(a, dtype=float)
    vb = np.asarray(b, dtype=float)
    return float(np.minimum(va, vb).sum())


def _object_fingerprint(run_dir: Path, object_id: str, p2_dir: Path,
                        max_pixels: int = 20000) -> dict[str, Any]:
    """Observed appearance statistics of one delivered object (evaluation diag)."""
    from PIL import Image

    od = run_dir / "objects" / object_id
    mask_dir = od / "evidence" / "mask"
    rgb_dir = p2_dir / "runtime_input" / "rgb"
    pixel_chunks = []
    views_used = []
    if mask_dir.is_dir():
        for mask_path in sorted(mask_dir.glob("*.npy")):
            rgb_path = rgb_dir / f"{mask_path.stem}.png"
            if not rgb_path.exists():
                continue
            mask = np.load(mask_path)
            if mask.dtype != bool or not mask.any():
                continue
            image = np.asarray(Image.open(rgb_path).convert("RGB"))
            if image.shape[:2] != mask.shape:
                continue
            pixels = image[mask]
            if len(pixels):
                pixel_chunks.append(pixels)
                views_used.append(mask_path.stem)
    if not pixel_chunks:
        return {"available": False, "views_used": []}
    all_pixels = np.concatenate(pixel_chunks, axis=0)
    if len(all_pixels) > max_pixels:
        stride = max(1, len(all_pixels) // max_pixels)
        all_pixels = all_pixels[::stride]
    hist = _rgb_hist(all_pixels)
    arr = all_pixels.astype(np.float64)
    return {
        "available": hist is not None,
        "views_used": views_used,
        "n_pixels": int(len(all_pixels)),
        "mean_rgb": arr.mean(axis=0).tolist(),
        "hist": hist,
    }


def _gt_region_fingerprints(scene: str, max_pixels_per_gt: int = 12000
                            ) -> dict[str, dict[str, Any]]:
    """Sample observed RGB inside each GT box (evaluation-side diagnostic).

    Back-projects the runtime depth maps, maps points into the GT frame with
    the frozen Umeyama alignment and gathers the image colours of pixels that
    fall inside each GT box.  GT is read on the evaluation side only.
    """
    from PIL import Image
    from p2s.measurement.carving import _view_lookup
    from tools.phase14.entity_eval import _alignment

    p2_dir = P2_ROOT / scene
    cameras = _read(p2_dir / "runtime_input" / "cameras.json")
    if not cameras:
        return {}
    lookup = _view_lookup(cameras)
    alignment = _alignment(scene)
    R = np.asarray(alignment["rotation"], dtype=float)
    s = float(alignment["scale"])
    t = np.asarray(alignment["translation"], dtype=float)
    gt_objects = _read(GT_ROOT / scene / "gt_objects.json").get("objects") or []
    acc: dict[str, list[np.ndarray]] = {str(g["id"]): [] for g in gt_objects}
    gt_boxes = {str(g["id"]): (np.asarray(g["bbox_min"], dtype=float),
                               np.asarray(g["bbox_max"], dtype=float))
                for g in gt_objects}
    rgb_dir = p2_dir / "runtime_input" / "rgb"
    depth_dir = p2_dir / "runtime_input" / "depth"
    for view_name, view in sorted(lookup.items()):
        dpath = depth_dir / f"{view_name}.npy"
        rpath = rgb_dir / f"{view_name}.png"
        if not dpath.exists() or not rpath.exists():
            continue
        depth = np.load(dpath).astype(np.float64)
        if depth.shape[0] != 512:
            continue
        finite = np.isfinite(depth) & (depth > 0.05) & (depth < 12.0)
        if not finite.any():
            continue
        ys, xs = np.nonzero(finite)
        # stride-subsample large images for speed (deterministic)
        stride = max(1, len(xs) // 60000)
        ys, xs = ys[::stride], xs[::stride]
        z = depth[ys, xs]
        k = np.asarray(view["K"], dtype=np.float64)
        T = np.asarray(view["T_world_to_cam"], dtype=np.float64)
        cam_x = (xs + 0.5 - k[0, 2]) * z / k[0, 0]
        cam_y = (ys + 0.5 - k[1, 2]) * z / k[1, 1]
        cam = np.stack([cam_x, cam_y, z], axis=1)
        pts_rt = (cam - T[:3, 3]) @ T[:3, :3]
        pts_gt = s * (pts_rt @ R.T) + t
        image = np.asarray(Image.open(rpath).convert("RGB"))
        for gid, (lo, hi) in gt_boxes.items():
            inside = np.all((pts_gt >= lo - 0.02) & (pts_gt <= hi + 0.02),
                            axis=1)
            if not inside.any():
                continue
            idx = np.nonzero(inside)[0]
            if len(idx) > max_pixels_per_gt:
                idx = idx[:: max(1, len(idx) // max_pixels_per_gt)]
            pixels = image[ys[idx], xs[idx]]
            acc[gid].append(pixels)
    out: dict[str, dict[str, Any]] = {}
    for gid, chunks in acc.items():
        if not chunks:
            out[gid] = {"available": False, "hist": None}
            continue
        pixels = np.concatenate(chunks, axis=0)
        hist = _rgb_hist(pixels)
        out[gid] = {
            "available": hist is not None,
            "n_pixels": int(len(pixels)),
            "mean_rgb": pixels.astype(float).mean(axis=0).tolist(),
            "hist": hist,
        }
    return out


def _repairable_tier(center_error_m: float | None) -> str:
    if center_error_m is None:
        return "unknown"
    if center_error_m < REPAIRABLE_MAX_M:
        return "repairable"
    if center_error_m <= HARD_MIN_M:
        return "boundary"
    return "hard"


def _audit_rows(run_root: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """Audit ``run_root`` (or read the p14 delivered audit artifact)."""
    after = _read(P14_AFTER_AUDIT)
    if after and str(run_root.resolve()) == str(P14_DELIVERED_RUN.resolve()):
        before = _read(P14_BEFORE_AUDIT)
        return before, after
    from tools.phase14.gt_unmatched_audit import audit_run
    return _read(P14_BEFORE_AUDIT), audit_run(run_root)


def build_bucket_audit(run_root: Path = P14_DELIVERED_RUN,
                       out_path: Path | None = None) -> dict[str, Any]:
    from tools.phase14.gt_unmatched_audit import compare_audits

    before, after = _audit_rows(run_root)
    rows = after.get("rows") or []
    before_rows = {f"{r['scene_id']}::{r['gt_id']}": r
                   for r in (before.get("rows") or [])}
    p14_migration = compare_audits(before, after) if before and after else {}

    gt_region_cache: dict[str, dict[str, Any]] = {}
    object_fp_cache: dict[tuple[str, str], dict[str, Any]] = {}

    def object_fp(scene: str, oid: str) -> dict[str, Any]:
        key = (scene, oid)
        if key not in object_fp_cache:
            object_fp_cache[key] = _object_fingerprint(
                run_root / scene, oid, P2_ROOT / scene)
        return object_fp_cache[key]

    def gt_fp(scene: str, gid: str) -> dict[str, Any]:
        if scene not in gt_region_cache:
            gt_region_cache[scene] = _gt_region_fingerprints(scene)
        return gt_region_cache[scene].get(gid) or {"available": False,
                                                   "hist": None}

    from tools.phase8.gap_closure_eval import _category_compatible

    gt_cache: dict[str, dict[str, Any]] = {}
    exchange_rows: list[dict[str, Any]] = []
    center_rows: list[dict[str, Any]] = []
    for row in rows:
        status = row.get("status")
        scene = str(row.get("scene_id"))
        gid = str(row.get("gt_id"))
        if scene not in gt_cache:
            gt_cache[scene] = {
                str(g["id"]): g for g in
                (_read(GT_ROOT / scene / "gt_objects.json").get("objects") or [])}
        gt_row = gt_cache[scene].get(gid, {})
        run_dir = run_root / scene
        plan = _read(run_dir / "scene" / "plan.json")
        plan_map = {str(e.get("object_id")): e
                    for e in (plan.get("objects") or [])}
        evidence = {
            "audit_file": str(P14_AFTER_AUDIT),
            "run_dir": str(run_dir),
            "scene_xml": str(run_dir / "scene" / "scene.xml"),
            "p14_decomposition_baseline": str(P14_BEFORE_AUDIT),
            "p14_migration_matrix": str(P14_MIGRATION_FILE),
            "p14_migration_key": f"{scene}::{gid}",
        }
        before_row = before_rows.get(f"{scene}::{gid}") or {}
        migration_link = {
            "p14_baseline_status": before_row.get("status"),
            "p14_delivered_status": status,
            "p14_transition": (f"{before_row.get('status')}->{status}"
                               if before_row else None),
            "migration_matrix_file": str(P14_MIGRATION_FILE),
            "migration_transitions_recorded": bool(
                p14_migration.get("migration_matrix_recorded")),
        }
        if status == "wrong_assignment_center":
            components = [str(c) for c in (row.get("assigned_components") or [])]
            pred_id = components[0] if components else None
            err = row.get("center_error_m")
            tol = row.get("tolerance_m")
            pred_fp = object_fp(scene, pred_id) if pred_id else {"available": False}
            gt_f = gt_fp(scene, gid)
            sim = _hist_intersection(pred_fp.get("hist"), gt_f.get("hist"))
            center_rows.append({
                "bucket": "center",
                "scene_id": scene,
                "gt_id": gid,
                "category": row.get("category"),
                "free": bool(row.get("free")),
                "pred_id": pred_id,
                "pred_ids": components,
                "gt_wanted": gid,
                "center_error_m": err,
                "tolerance_m": tol,
                "repairable_subset": bool(err is not None and err < REPAIRABLE_MAX_M),
                "repairable_tier": _repairable_tier(err),
                "fingerprint_similarity_to_gt": sim,
                "evidence": evidence,
                "migration_link": migration_link,
            })
        elif status == "wrong_assignment_consumed":
            compat = [str(c) for c in (row.get("compatible_measured") or [])]
            assigned_to = row.get("compatible_assigned_to") or {}
            consumed = []
            for pid in compat:
                pentry = plan_map.get(pid)
                pcat = str((pentry or {}).get("category") or "")
                fp = object_fp(scene, pid)
                gt_f = gt_fp(scene, gid)
                sim = _hist_intersection(fp.get("hist"), gt_f.get("hist"))
                consumed.append({
                    "pred_id": pid,
                    "gt_actual": assigned_to.get(pid),
                    "plan_category": pcat,
                    "same_category": bool(_category_compatible(
                        pentry, pid, row)),
                    "category_exact_match": pcat.strip().lower() == str(
                        row.get("category") or "").strip().lower(),
                    "fingerprint_similarity": sim,
                    "fingerprint_distinguishable": bool(
                        sim is not None
                        and sim < (1.0 - FINGERPRINT_DISTINGUISHABLE_MIN_DIST)),
                })
            # Primary consumed prediction: the compatible measured prediction
            # assigned to another GT whose observation fingerprint is most
            # separable from the wanted GT region (ties: closest to GT box).
            candidates = [c for c in consumed if c.get("gt_actual")]
            primary = None
            if candidates:
                primary = sorted(candidates, key=lambda c: (
                    -(c["fingerprint_similarity"] is not None
                      and 1.0 - float(c["fingerprint_similarity"]) or 0.0),
                    str(c["pred_id"])))[0]
            exchange_rows.append({
                "bucket": "exchange",
                "scene_id": scene,
                "gt_id": gid,
                "category": row.get("category"),
                "free": bool(row.get("free")),
                "pred_id": primary.get("pred_id") if primary else None,
                "gt_wanted": gid,
                "gt_actual": primary.get("gt_actual") if primary else None,
                "same_category": bool(primary.get("same_category")) if primary else False,
                "fingerprint_distinguishable": bool(
                    primary.get("fingerprint_distinguishable")) if primary else False,
                "fingerprint_similarity": (primary.get("fingerprint_similarity")
                                           if primary else None),
                "compatible_measured": compat,
                "consumed_assignments": consumed,
                "compatible_assigned_to": assigned_to,
                "evidence": evidence,
                "migration_link": migration_link,
            })

    errors = [float(r["center_error_m"]) for r in center_rows
              if r.get("center_error_m") is not None]
    errors_sorted = sorted(errors)
    def _quantile(vals: list[float], q: float) -> float | None:
        if not vals:
            return None
        return float(np.quantile(np.asarray(vals), q))
    tier_counts = {"repairable": 0, "boundary": 0, "hard": 0, "unknown": 0}
    for r in center_rows:
        tier_counts[r["repairable_tier"]] += 1
    exchange_dist = sum(1 for r in exchange_rows
                        if r.get("fingerprint_distinguishable"))
    exchange_same_cat = sum(1 for r in exchange_rows
                            if r.get("same_category"))
    per_scene: dict[str, dict[str, int]] = {}
    for r in exchange_rows + center_rows:
        b = per_scene.setdefault(r["scene_id"], {"exchange": 0, "center": 0})
        b[r["bucket"]] += 1

    payload = {
        "stage": "phase15_p0_assignment_bucket_audit",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "source_audit": str(P14_AFTER_AUDIT),
        "run_root": str(run_root),
        "n_gt_objects": after.get("n_gt_objects"),
        "status_counts": after.get("status_counts"),
        "cause_counts": after.get("cause_counts"),
        "wrong_assignment_total": len(exchange_rows) + len(center_rows),
        "buckets": {
            "exchange_consumed": {
                "count": len(exchange_rows),
                "schema_fields": ["pred_id", "gt_wanted", "gt_actual",
                                  "same_category", "fingerprint_distinguishable"],
                "fingerprint_distinguishable_count": exchange_dist,
                "same_category_count": exchange_same_cat,
                "rows": exchange_rows,
            },
            "center_error": {
                "count": len(center_rows),
                "schema_fields": ["pred_id", "gt_id", "center_error_m",
                                  "tolerance_m", "repairable_subset"],
                "tier_counts": tier_counts,
                "center_error_distribution_m": {
                    "n": len(errors_sorted),
                    "min": errors_sorted[0] if errors_sorted else None,
                    "p25": _quantile(errors_sorted, 0.25),
                    "median": _quantile(errors_sorted, 0.5),
                    "p75": _quantile(errors_sorted, 0.75),
                    "max": errors_sorted[-1] if errors_sorted else None,
                    "mean": (float(np.mean(errors_sorted)) if errors_sorted else None),
                },
                "repairable_max_m": REPAIRABLE_MAX_M,
                "hard_min_m": HARD_MIN_M,
                "rows": center_rows,
            },
        },
        "per_scene_counts": per_scene,
        "p14_migration_link": {
            "file": str(P14_MIGRATION_FILE),
            "migration_matrix_recorded": bool(
                p14_migration.get("migration_matrix_recorded")),
            "n_before_rows": len(before_rows),
            "n_after_rows": len(after.get("rows") or []),
        },
        "diagnostic_note": (
            "Evaluation-side diagnostic only: GT is read by this audit; the "
            "P1 runtime instance fingerprint never sees GT. Fingerprint "
            "distinguishability compares normalised 4x4x4 RGB histograms of "
            "the consumed prediction's masked observations vs the GT-wanted "
            "region sampled from runtime RGB-D (intersection < 0.75 -> "
            "distinguishable)."),
    }
    if out_path is not None:
        _write(out_path, payload)
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-root", default=str(P14_DELIVERED_RUN))
    parser.add_argument("--out", default=str(P15_RUNS / "p0" / "assignment_bucket_audit.json"))
    args = parser.parse_args(argv)
    payload = build_bucket_audit(Path(args.run_root), Path(args.out))
    ex = payload["buckets"]["exchange_consumed"]
    ce = payload["buckets"]["center_error"]
    print(f"WROTE {args.out}")
    print(json.dumps({
        "wrong_assignment_total": payload["wrong_assignment_total"],
        "exchange_count": ex["count"],
        "exchange_fingerprint_distinguishable": ex["fingerprint_distinguishable_count"],
        "exchange_same_category": ex["same_category_count"],
        "center_count": ce["count"],
        "center_tiers": ce["tier_counts"],
        "center_error_distribution": ce["center_error_distribution_m"],
        "per_scene_counts": payload["per_scene_counts"],
    }, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
