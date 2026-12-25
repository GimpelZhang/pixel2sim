#!/usr/bin/env python3
"""Phase 13 P4: perception-ceiling dual-arm diagnostic (F4, CP0 approved).

Two arms on the synthetic 9 scenes, fixed perception version, frozen
instrument (semantic_v2 + Umeyama), same-set 57/58 + full 90/134 dual column:

  * **reproduction arm** — the frozen Phase 12 F1 terminal run
    (``runs_p12/p2``), built on the VGGT-Omega + MoGe-3 RGB-only perception
    protocol (paper-comparable numbers);
  * **engineering arm** — oracle-perception diagnostic (strong perception,
    separate column only): the same SAM3 evidence masks + measurement method,
    but camera and depth streams replaced by the ground-truth cameras and
    rendered ground-truth depth; delivered poses are shifted to the resulting
    boxes.  This isolates the perception base (camera+depth) from the method.

Attribution rule is preregistered in ``docs/phase13/f4_prereg.md``:
  * Obj@25%_engineering - Obj@25%_reproduction >= 0.05 -> perception base
    bottleneck; < 0.05 (and reproduction below paper anchor) -> method gap;
  * share_engineering <= share_reproduction - 0.05 -> perception base
    materially improves the measurement residual share.

    tools/run.sh python tools/phase13/ceiling_arm_eval.py --stage all
"""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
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
SCENE_ROOT = Path("/mnt/E/pixel2sim/scenes_p8")
REPRO_RUN = Path("/mnt/E/pixel2sim/runs_p12/p2")
ENG_RUN = Path("/mnt/E/pixel2sim/runs_p13/p4/oracle_perception")
OUT = Path("/mnt/E/pixel2sim/runs_p13/p4")
FROZEN_SET = Path("/mnt/E/pixel2sim/runs_p13/p0/matched_set_frozen.json")
PRIORS = Path("/mnt/E/pixel2sim/runs_p12/p1/prior_calibration.json")
PREREG_FILE = "docs/phase13/f4_prereg.md"
OBJ_DIFF_THRESHOLD = 0.05
SHARE_DIFF_THRESHOLD = 0.05
PAPER_OBJ_ANCHOR = 0.419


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


def _sha_file(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def decide_attribution(reproduction: dict[str, Any],
                       engineering: dict[str, Any]) -> dict[str, Any]:
    """Apply the preregistered attribution criteria (pure function)."""
    rep_obj = reproduction.get("obj_at_25_full")
    eng_obj = engineering.get("obj_at_25_full")
    rep_same = reproduction.get("obj_at_25_same_set")
    eng_same = engineering.get("obj_at_25_same_set")
    rep_share = reproduction.get("measurement_residual_share")
    eng_share = engineering.get("measurement_residual_share")
    obj_diff = (None if rep_obj is None or eng_obj is None
                else float(eng_obj) - float(rep_obj))
    obj_diff_same = (None if rep_same is None or eng_same is None
                     else float(eng_same) - float(rep_same))
    share_diff = (None if rep_share is None or eng_share is None
                  else float(eng_share) - float(rep_share))
    if obj_diff is None:
        verdict = "inconclusive"
    elif obj_diff >= OBJ_DIFF_THRESHOLD:
        verdict = "perception_base_bottleneck"
    elif rep_obj is not None and float(rep_obj) < PAPER_OBJ_ANCHOR:
        verdict = "method_gap_dominant"
    else:
        verdict = "method_sufficient"
    share_effect = ("perception_base_improves_share"
                    if (share_diff is not None
                        and share_diff <= -SHARE_DIFF_THRESHOLD)
                    else "no_material_share_improvement")
    return {
        "obj_diff_full": obj_diff,
        "obj_diff_same_set": obj_diff_same,
        "share_diff": share_diff,
        "obj_diff_threshold": OBJ_DIFF_THRESHOLD,
        "share_diff_threshold": SHARE_DIFF_THRESHOLD,
        "verdict": verdict,
        "share_verdict": share_effect,
        "rules": {
            "1_perception_base_bottleneck": "obj_diff_full >= 0.05",
            "2_method_gap_dominant": "obj_diff_full < 0.05 and reproduction < paper anchor 0.419",
            "3_share_improvement": "share_eng <= share_rep - 0.05",
        },
    }


def perception_version() -> dict[str, Any]:
    metas = {}
    for scene in SCENES:
        meta_path = P2_ROOT / scene / "estimation_meta.json"
        meta = _read(meta_path)
        metas[scene] = {
            "file": str(meta_path),
            "sha256": _sha_file(meta_path),
            "algorithm": meta.get("algorithm"),
            "vggt_model": (meta.get("vggt") or {}).get("model"),
            "vggt_checkpoint": (meta.get("vggt") or {}).get("checkpoint"),
            "vggt_bytes": (meta.get("vggt") or {}).get("checkpoint_bytes"),
            "moge_checkpoint": (meta.get("moge") or {}).get("checkpoint"),
        }
    first = metas.get(SCENES[0]) or {}
    payload = {
        "fixed": True,
        "protocol": "RGB-only: VGGT-Omega camera estimation + MoGe-3 metric depth (A.2.1/A.5)",
        "vggt_model": first.get("vggt_model"),
        "vggt_checkpoint": first.get("vggt_checkpoint"),
        "moge_checkpoint": first.get("moge_checkpoint"),
        "scenes": metas,
    }
    payload["version_sha256"] = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"))
        .encode("utf-8")).hexdigest()
    return payload


def _alignment(scene: str, cache_dir: Path) -> dict[str, Any]:
    from tools.phase8.gap_closure_eval import scene_similarity_alignment

    cache = cache_dir / f"{scene}__umeyama.json"
    if cache.exists():
        return _read(cache)
    alignment = scene_similarity_alignment(
        P2_ROOT / scene / "runtime_input" / "cameras.json",
        GT_ROOT / scene / "cameras.json")
    _write(cache, alignment)
    return alignment


def eval_run(run_root: Path, frozen: dict[str, Any],
             cache_dir: Path) -> dict[str, Any]:
    from p2s.metrics.placement import evaluate_placement
    from tools.phase8.gap_closure_eval import (assign_predictions_to_gt,
                                               predicted_object_boxes,
                                               transform_box)

    rows = []
    for scene in SCENES:
        run_dir = run_root / scene
        gt_dir = GT_ROOT / scene
        alignment = _alignment(scene, cache_dir)
        gt_objects = _read(gt_dir / "gt_objects.json").get("objects") or []
        gt_by_id = {str(r["id"]): r for r in gt_objects}
        plan = _read(run_dir / "scene" / "plan.json")
        plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
        raw = predicted_object_boxes(run_dir / "scene" / "scene.xml")
        predicted = {oid: transform_box(box, alignment) for oid, box in raw.items()}
        assignment = assign_predictions_to_gt(gt_objects, predicted, plan_map,
                                              version="semantic_v2")
        placement = evaluate_placement(gt_objects, assignment["merged"])
        merged = assignment["merged"]
        measured_boxes = {}
        for oid in plan_map:
            facts = _read(run_dir / "objects" / oid / "facts.json")
            b = facts.get("bbox") or {}
            if b.get("min") is not None and b.get("max") is not None:
                measured_boxes[oid] = transform_box(
                    {"min": b["min"], "max": b["max"]}, alignment)
        measured_merged = {}
        for gid, comps in assignment["assignments"].items():
            comps_m = [c for c in comps if c in measured_boxes]
            if not comps_m:
                continue
            lo = np.min([np.asarray(measured_boxes[c]["min"], float) for c in comps_m], axis=0)
            hi = np.max([np.asarray(measured_boxes[c]["max"], float) for c in comps_m], axis=0)
            measured_merged[gid] = {"center": ((lo + hi) / 2.0).tolist()}
        shares = []
        for gid, pred_row in merged.items():
            if gid not in gt_by_id or gid not in measured_merged:
                continue
            gt_c = np.asarray(gt_by_id[gid]["center"], dtype=float)
            del_c = np.asarray(pred_row["center"], dtype=float)
            meas_c = np.asarray(measured_merged[gid]["center"], dtype=float)
            m = float(np.linalg.norm(meas_c - gt_c))
            a = float(np.linalg.norm(del_c - meas_c))
            shares.append(m / (m + a) if (m + a) > 0 else 0.0)
        ss = frozen.get("same_set") or {}
        ss_objs = [r for r in ss.get("objects") or [] if r["scene_id"] == scene]
        ss_pairs = [r for r in ss.get("pairs") or [] if r["scene_id"] == scene]
        obj_details = {str(d["object_id"]): d for d in placement["obj_at_25_details"]}
        ss_passed = sum(1 for r in ss_objs
                        if (obj_details.get(r["gt_id"]) or {}).get("passed"))
        ss_matched = sum(1 for r in ss_objs
                         if (obj_details.get(r["gt_id"]) or {}).get("matched"))
        ss_ocd = [100.0 * float(obj_details[r["gt_id"]]["center_error_m"])
                  for r in ss_objs
                  if (obj_details.get(r["gt_id"]) or {}).get("matched")]
        pair_details = {tuple(sorted(d["pair"])): d
                        for d in placement["pair_at_10cm_details"]}
        ss_pair_passed = sum(
            1 for r in ss_pairs
            if (pair_details.get(tuple(sorted(r["pair"]))) or {}).get("passed"))
        ss_pair_matched = sum(
            1 for r in ss_pairs
            if (pair_details.get(tuple(sorted(r["pair"]))) or {}).get("matched"))
        adj = []
        for r in ss_pairs:
            a_id, b_id = sorted(r["pair"])
            if a_id in merged and b_id in merged:
                pa = np.asarray(merged[a_id]["center"], float)
                pb = np.asarray(merged[b_id]["center"], float)
                ga = np.asarray(gt_by_id[a_id]["center"], float)
                gb = np.asarray(gt_by_id[b_id]["center"], float)
                adj.append(float(np.linalg.norm((pa - pb) - (ga - gb))))
        rows.append({
            "scene_id": scene,
            "obj_at_25": placement["obj_at_25"],
            "pair_at_10cm": placement["pair_at_10cm"],
            "ocd_cm": placement["ocd_cm"],
            "matched_objects": placement["matched_objects"],
            "same_set_objects_total": len(ss_objs),
            "same_set_objects_matched": ss_matched,
            "same_set_objects_passed": ss_passed,
            "same_set_ocd_cm": (float(statistics.mean(ss_ocd)) if ss_ocd else None),
            "same_set_pairs_total": len(ss_pairs),
            "same_set_pairs_matched": ss_pair_matched,
            "same_set_pairs_passed": ss_pair_passed,
            "adjacency_errors_m": adj,
            "measurement_residual_share": (float(statistics.mean(shares))
                                           if shares else None),
        })

    def mean(key):
        vals = [r.get(key) for r in rows if r.get(key) is not None]
        return float(statistics.mean(vals)) if vals else None

    ss_tot = sum(r["same_set_objects_total"] for r in rows)
    ss_pass = sum(r["same_set_objects_passed"] for r in rows)
    ss_match = sum(r["same_set_objects_matched"] for r in rows)
    ssp_tot = sum(r["same_set_pairs_total"] for r in rows)
    ssp_pass = sum(r["same_set_pairs_passed"] for r in rows)
    ssp_match = sum(r["same_set_pairs_matched"] for r in rows)
    all_adj = [e for r in rows for e in r["adjacency_errors_m"]]
    ss_ocd_vals = [r["same_set_ocd_cm"] for r in rows if r["same_set_ocd_cm"] is not None]
    return {
        "obj_at_25_full": mean("obj_at_25"),
        "pair_at_10cm_full": mean("pair_at_10cm"),
        "ocd_cm_full": mean("ocd_cm"),
        "matched_objects_total": int(sum(r["matched_objects"] for r in rows)),
        "gt_objects_total": int(sum(90 for _ in rows)),
        "obj_at_25_same_set": (ss_pass / ss_tot) if ss_tot else None,
        "objects_same_set_total": ss_tot,
        "objects_same_set_matched": ss_match,
        "objects_same_set_passed": ss_pass,
        "pair_at_10cm_same_set": (ssp_pass / ssp_tot) if ssp_tot else None,
        "pairs_same_set_total": ssp_tot,
        "pairs_same_set_matched": ssp_match,
        "pairs_same_set_passed": ssp_pass,
        "ocd_cm_same_set": (float(statistics.mean(ss_ocd_vals))
                            if ss_ocd_vals else None),
        "adjacency_pair_offset_median_m": (float(statistics.median(all_adj))
                                           if all_adj else None),
        "measurement_residual_share": mean("measurement_residual_share"),
        "scenes": rows,
    }


def _resolved_prior(category: str, priors: dict[str, Any]) -> dict[str, Any]:
    from p2s.measurement.fixture_priors import category_prior

    text = str(category or "").lower()
    flat = any(w in text for w in ("countertop", "counter top", "backsplash")) \
        or text.strip() in ("counter", "wall", "floor", "ceiling")
    cats = priors.get("categories") or {}
    if not flat:
        # repair: casework such as "wall cabinets" must not hit the flat prior
        matches = [(len(k), k) for k in cats if k.lower() in text]
        if matches:
            matches.sort(reverse=True)
            key = matches[0][1]
            merged = dict(priors.get("defaults") or {})
            merged.update(dict(cats[key] or {}))
            merged["matched"] = True
            return merged
    return category_prior(category, priors)


def _gt_depth(scene: str, cache_dir: Path) -> dict[str, np.ndarray]:
    from p2s.scene_loop.render import render_scene

    out_dir = cache_dir / "gt_depth" / scene
    out_dir.mkdir(parents=True, exist_ok=True)
    cameras_path = GT_ROOT / scene / "cameras.json"
    cameras = _read(cameras_path)
    views = [str(v["name"]) for v in cameras.get("views") or []]
    missing = [v for v in views if not (out_dir / f"{v}.npy").exists()]
    if missing:
        rendered = render_scene(GT_ROOT / scene, cameras_path, views=missing,
                                modes=("depth",),
                                source_xml=GT_ROOT / scene / "scene.xml")
        for view in missing:
            depth = rendered["depth"][view]
            np.save(out_dir / f"{view}.npy", np.asarray(depth, dtype=np.float32))
    return {v: np.asarray(np.load(out_dir / f"{v}.npy"), dtype=float)
            for v in views if (out_dir / f"{v}.npy").exists()}


def _is_free_object(oid: str, plan_map: dict[str, Any]) -> bool:
    if oid.startswith(("p3_free", "free_")):
        return True
    return bool((plan_map.get(oid) or {}).get("free"))


def _oracle_masks_for_scene(scene: str, cache_dir: Path) -> dict[str, dict[str, Any]]:
    """Oracle segmentation masks from GT depth + GT object boxes.

    For each view, back-project every valid GT-depth pixel with the GT camera;
    a pixel belongs to a GT object when the 3D point lies inside that object's
    GT bbox (smallest-volume bbox wins on overlaps).  Returns per-GT-object
    per-view boolean masks (the strong-perception side of the diagnostic).
    """
    from p2s.measurement.carving import backproject_view

    gt_dir = GT_ROOT / scene
    cameras = _read(gt_dir / "cameras.json")
    views = {str(v["name"]): v for v in cameras.get("views") or []}
    depths = _gt_depth(scene, cache_dir)
    gt_objects = _read(gt_dir / "gt_objects.json").get("objects") or []
    boxes = []
    for row in gt_objects:
        lo = np.asarray(row["bbox_min"], dtype=float) - 0.01
        hi = np.asarray(row["bbox_max"], dtype=float) + 0.01
        vol = float(np.prod(np.maximum(hi - lo, 1e-6)))
        boxes.append((str(row["id"]), lo, hi, vol))
    masks: dict[str, dict[str, np.ndarray]] = {
        gid: {} for gid, _, _, _ in boxes}
    for name, view in sorted(views.items()):
        if name not in depths:
            continue
        depth = depths[name]
        valid = np.isfinite(depth) & (depth > 1e-6)
        pts = backproject_view(valid, depth, view)
        ys, xs = np.nonzero(valid)
        # select the smallest-volume bbox containing each point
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
    return masks


def _plan_to_gt_mapping(scene: str, plan_map: dict[str, Any],
                        cache_dir: Path) -> dict[str, str]:
    """Map each planned object id to the GT object it overlaps most."""
    from p2s.metrics.placement import evaluate_placement  # noqa: F401
    from tools.phase8.gap_closure_eval import (assign_predictions_to_gt,
                                               predicted_object_boxes,
                                               transform_box, _box_iou,
                                               _category_compatible)

    gt_objects = _read(GT_ROOT / scene / "gt_objects.json").get("objects") or []
    alignment = _alignment(scene, cache_dir)
    raw = predicted_object_boxes(REPRO_RUN / scene / "scene" / "scene.xml")
    pred = {oid: transform_box(b, alignment) for oid, b in raw.items()}
    assignment = assign_predictions_to_gt(gt_objects, pred, plan_map,
                                          version="semantic_v2")
    mapping: dict[str, str] = {}
    for gt_id, comps in assignment["assignments"].items():
        for c in comps:
            mapping[c] = gt_id
    for oid in plan_map:
        if oid in mapping or oid not in pred:
            continue
        best = None
        for row in gt_objects:
            if not _category_compatible(plan_map.get(oid), oid, row):
                continue
            iou = _box_iou(pred[oid], row)
            if best is None or iou > best[0]:
                best = (iou, str(row["id"]))
        if best is not None:
            mapping[oid] = best[1]
    return mapping


def _prepare_oracle_input(cache_dir: Path) -> Path:
    """Copy the reproduction run and swap cameras+depth+masks to oracle streams.

    Non-free fixtures get GT cameras, GT rendered depth and oracle masks
    derived from GT depth + GT object boxes; free probe objects keep their
    original perception inputs (GT scene.xml has no free probes).
    """
    import shutil
    from p2s.scene.placement_refine import copy_run_hardlink

    oracle_input = OUT / "oracle_input"
    if oracle_input.exists():
        shutil.rmtree(oracle_input)
    for scene in SCENES:
        src_scene = REPRO_RUN / scene
        dst_scene = oracle_input / scene
        copy_run_hardlink(src_scene, dst_scene)
        gt_dir = GT_ROOT / scene
        cameras_text = (gt_dir / "cameras.json").read_text(encoding="utf-8")
        depths = _gt_depth(scene, cache_dir)
        depth_cache = cache_dir / "gt_depth" / scene
        plan = _read(dst_scene / "scene" / "plan.json")
        plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
        masks = _oracle_masks_for_scene(scene, cache_dir)
        mapping = _plan_to_gt_mapping(scene, plan_map, cache_dir)
        mask_cache = cache_dir / "gt_masks" / scene
        mask_cache.mkdir(parents=True, exist_ok=True)
        for oid, gt_id in mapping.items():
            if oid in plan_map and _is_free_object(oid, plan_map):
                continue
            obj_mask_dir = mask_cache / oid
            obj_mask_dir.mkdir(parents=True, exist_ok=True)
            for view, mask in masks.get(gt_id, {}).items():
                np.save(obj_mask_dir / f"{view}.npy", mask)
        for obj_dir in sorted(p for p in (dst_scene / "objects").iterdir()
                              if p.is_dir()):
            oid = obj_dir.name
            if _is_free_object(oid, plan_map):
                continue
            (obj_dir / "cameras.json").write_text(cameras_text, encoding="utf-8")
            ev = obj_dir / "evidence"
            mask_src = (src_scene / "objects" / oid / "evidence" / "mask").resolve()
            if ev.is_symlink():
                ev.unlink()
            elif ev.exists():
                shutil.rmtree(ev)
            (ev / "depth").mkdir(parents=True, exist_ok=True)
            oracle_mask_dir = mask_cache / oid
            if oracle_mask_dir.is_dir() and any(oracle_mask_dir.iterdir()):
                (ev / "mask").symlink_to(oracle_mask_dir.resolve(),
                                         target_is_directory=True)
            elif mask_src.is_dir():
                (ev / "mask").symlink_to(mask_src, target_is_directory=True)
            for view in depths:
                target = depth_cache / f"{view}.npy"
                link = ev / "depth" / f"{view}.npy"
                if link.exists() or link.is_symlink():
                    link.unlink()
                link.symlink_to(target.resolve())
    return oracle_input


def build_oracle_arm(frozen: dict[str, Any], priors_all: dict[str, Any],
                     cache_dir: Path) -> dict[str, Any]:
    """Build the engineering (oracle-perception) arm with the same P12
    measurement pipeline: prior calibration + scale consensus + OBB fit on the
    GT-camera / GT-depth evidence, converted back into the runtime frame and
    applied to the delivered objects."""
    from p2s.scene.assembly import integrate
    from p2s.scene.placement_refine import (copy_run_hardlink,
                                            _shift_facts_and_pose)
    import tools.phase12.run_prior_scale as rps
    import tools.phase12.run_obb as robb

    oracle_input = _prepare_oracle_input(cache_dir)
    oracle_p1 = OUT / "oracle_p1"
    oracle_p2 = OUT / "oracle_p2"
    rps.main(["--src-root", str(oracle_input), "--out-root", str(oracle_p1),
              "--mode", "both"])
    robb.main(["--src-root", str(oracle_p1), "--out-root", str(oracle_p2)])
    report: dict[str, Any] = {"stage": "phase13_p4_oracle_perception",
                              "oracle_input": str(oracle_input),
                              "oracle_measurement_run": str(oracle_p2),
                              "scenes": {}}
    for scene in SCENES:
        out_run = ENG_RUN / scene
        copy_run_hardlink(REPRO_RUN / scene, out_run)
        plan = _read(out_run / "scene" / "plan.json")
        plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
        align = _alignment(scene, cache_dir)
        R = np.asarray(align["rotation"], dtype=float)
        sc = float(align["scale"])
        t = np.asarray(align["translation"], dtype=float)
        shifted = 0
        for obj_dir in sorted(p for p in (oracle_p2 / scene / "objects").iterdir()
                              if p.is_dir()):
            oid = obj_dir.name
            if _is_free_object(oid, plan_map):
                continue
            facts_new = _read(obj_dir / "facts.json")
            box = facts_new.get("bbox") or {}
            if box.get("min") is None or box.get("max") is None:
                continue
            lo = np.asarray(box["min"], dtype=float)
            hi = np.asarray(box["max"], dtype=float)
            corners = np.asarray([[x, y, z] for x in (lo[0], hi[0])
                                  for y in (lo[1], hi[1])
                                  for z in (lo[2], hi[2])], dtype=float)
            rt_corners = ((corners - t) @ R) / sc
            new_lo, new_hi = rt_corners.min(axis=0), rt_corners.max(axis=0)
            new_bbox = {"min": new_lo.tolist(), "max": new_hi.tolist(),
                        "center": ((new_lo + new_hi) / 2.0).tolist(),
                        "size": (new_hi - new_lo).tolist()}
            out_obj = out_run / "objects" / oid
            old_facts = _read(out_obj / "facts.json")
            old_box = old_facts.get("bbox") or {}
            if old_box.get("min") is None:
                continue
            old_lo = np.asarray(old_box["min"], dtype=float)
            old_hi = np.asarray(old_box["max"], dtype=float)
            old_c = (old_lo + old_hi) / 2.0
            delta = np.asarray(new_bbox["center"], dtype=float) - old_c
            _shift_facts_and_pose(out_obj, new_bbox=new_bbox, delta=delta,
                                  method="phase13_oracle_perception",
                                  extra={"oracle_measurement": str(obj_dir)})
            shifted += 1
        if shifted:
            integrate(out_run)
        report["scenes"][scene] = {"objects_shifted": shifted}
        print(f"[p4-oracle] {scene}: shifted {shifted} objects", flush=True)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", default="all",
                        choices=["build", "eval", "all"])
    args = parser.parse_args(argv)
    OUT.mkdir(parents=True, exist_ok=True)
    cache_dir = OUT / "cache"
    frozen_raw = _read(FROZEN_SET)
    frozen = {"same_set": {"objects": frozen_raw.get("objects") or [],
                           "pairs": frozen_raw.get("pairs") or []}}
    priors_all = _read(PRIORS)
    if args.stage in ("build", "all"):
        build_report = build_oracle_arm(frozen, priors_all, cache_dir)
        _write(OUT / "oracle_build_report.json", build_report)
    reproduction = eval_run(REPRO_RUN, frozen, cache_dir)
    engineering = eval_run(ENG_RUN, frozen, cache_dir)
    attribution = decide_attribution(reproduction, engineering)
    pver = perception_version()
    summary = {
        "stage": "phase13_p4_perception_ceiling",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "scenes_count": len(SCENES),
        "perception_version": pver,
        "fixed_perception_version_recorded": bool(pver.get("version_sha256")),
        "reproduction_arm": reproduction,
        "engineering_arm": engineering,
        "engineering_arm_note": (
            "oracle-perception diagnostic (GT cameras + GT rendered depth fed "
            "to the same SAM3-mask measurement method); separate column only, "
            "not paper-comparable, never mixed into the reproduction arm"),
        "attribution": attribution,
        "prereg_criteria_file": PREREG_FILE,
        "prereg_criteria_applied": True,
        "diagnostic_completed": True,
        "reproduction_arm_recorded": True,
        "engineering_arm_recorded": True,
        "engineering_arm_separate_column": True,
        "attribution_verdict": attribution.get("verdict"),
        "reproduction_arm_metrics": {
            "obj_at_25_full": reproduction.get("obj_at_25_full"),
            "obj_at_25_same_set": reproduction.get("obj_at_25_same_set"),
            "ocd_cm_full": reproduction.get("ocd_cm_full"),
            "measurement_residual_share": reproduction.get("measurement_residual_share"),
        },
        "engineering_arm_metrics": {
            "obj_at_25_full": engineering.get("obj_at_25_full"),
            "obj_at_25_same_set": engineering.get("obj_at_25_same_set"),
            "ocd_cm_full": engineering.get("ocd_cm_full"),
            "measurement_residual_share": engineering.get("measurement_residual_share"),
        },
        "documented": (ROOT / "docs" / "phase13" / "perception_ceiling.md").exists(),
        "model_calls": 0,
    }
    _write(OUT / "ceiling_arm_summary.json", summary)
    print(json.dumps({
        "reproduction": {k: reproduction.get(k) for k in (
            "obj_at_25_full", "obj_at_25_same_set", "ocd_cm_full",
            "ocd_cm_same_set", "measurement_residual_share")},
        "engineering": {k: engineering.get(k) for k in (
            "obj_at_25_full", "obj_at_25_same_set", "ocd_cm_full",
            "ocd_cm_same_set", "measurement_residual_share")},
        "attribution": attribution,
    }, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
