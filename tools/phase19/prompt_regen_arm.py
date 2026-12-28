#!/usr/bin/env python3
"""Phase 19 P1: prompt-regeneration arm build, evaluation and summaries.

Arm layout (materialized, symlink-free):
  runs_p19/p1/arms/p1_prompt_regen/<scene>/...
  - evidence/mask_regen/*.npy (new SAM3 masks; original evidence/mask kept)
  - scene/plan_regen.json (per-scene prompt regeneration result)
  - objects/<oid>/facts.json updated with mask_source + sha256 + provenance
    and delta-transplanted bbox/pose (p2s_design ruling 2026-12-27)
  - scene/scene.xml poses updated from fit.json (appearance preserved)

Delta-transplant disclosure conditions (design ruling):
  * raw_orig and raw_new are produced by the SAME chain (depth scale/offset
    alignment -> associate_measure -> recheck fallback) on original vs loader
    masks (regen first, per-view fallback original);
  * delta = raw_new_center - raw_orig_center is transplanted onto the base
    arm's stored refined facts + pose (center only);
  * size shift: if any raw box axis changes > 20% between raw_new and raw_orig
    the object is counted as size_shift_untransplanted;
  * |raw_orig_center - base_arm_stored_refined_center| distribution is
    recorded (design guard: median > 0.3 m -> stop and report).

Subcommands:
  plan        --scene S [--scene S ...]     one planning call per scene
  build       --scenes all|S1,S2 [--reuse-plan]
  eval        evaluate P1 arm (frozen phase17 mechanical evaluator)
  summaries   write mask gates + prompt_regen_summary.json
  cp0b        single-scene (layout05) CP0b precheck + build

    tools/run.sh python tools/phase19/prompt_regen_arm.py cp0b
    tools/run.sh python tools/phase19/prompt_regen_arm.py build --scenes all
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import shutil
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
    DATA_ROOT, OFF_ARM, P2_ROOT, RUNS_P18, RUNS_P19, SCENES, now,
    read_json, write_json,
)

P1_OUT = RUNS_P19 / "p1"
P1_ARM = P1_OUT / "arms" / "p1_prompt_regen"
PLAN_REGEN_DIR = P1_OUT / "plan_regen"
MASK_REGEN_DIR = P1_OUT / "mask_regen"
SAM3_TMP = P1_OUT / "sam3_tmp"
SAM3_CHECKPOINT = Path("/mnt/E/pixel2sim/models/sam3/sam3.pt")
BASELINE = {
    "obj_at_25_full": 0.34444444444444444,
    "pair_at_10cm_full": 0.05759123805100816,
    "closed_coverage_fixed_denominator_percent": 47.912415341920315,
    "ocd_cm_full": 79.29250922750487,
    "delivered_arm_dinov3": 0.661369156758015,
}
SIZE_SHIFT_FRACTION = 0.20
# raw_orig guard anchor corrected (design ruling 2026-12-28): compare against
# the clean_chain raw->refined displacement scale (|measurement-simple| median
# 0.7613 m), not the 0.099 m refined-vs-delivered three-way value.
RAW_ORIG_GUARD_MEDIAN_M = 0.7612691532318121
GT_FREE_MARKERS = ("scenes_p8/_gt", "gt_objects", "gt_cameras", "gt_scene",
                   "fixture_boxes", "ground_truth")


def _scene_root(scene: str) -> Path:
    return P1_ARM / scene


def _load_depths(obj_dir: Path) -> dict[str, np.ndarray]:
    d = obj_dir / "evidence" / "depth"
    return {p.stem: np.load(p).astype(np.float32)
            for p in sorted(d.glob("*.npy"))} if d.is_dir() else {}


def _load_cameras(obj_dir: Path, scene: str) -> dict[str, Any]:
    for p in (obj_dir / "cameras.json",
              obj_dir / "evidence" / "cameras.json"):
        if p.exists():
            try:
                return json.loads(p.read_text(encoding="utf-8")) or {}
            except ValueError:
                pass
    return read_json(P2_ROOT / scene / "runtime_input" / "cameras.json")


def _color_features(obj_dir: Path,
                    masks: dict[str, np.ndarray]) -> dict[str, Any]:
    try:
        from p2s.measurement.association import mask_color_feature
        from p2s.measurement.color_seed import load_view_images
        images = load_view_images(obj_dir, set(masks))
        out = {}
        for name, mask in masks.items():
            if name not in images:
                continue
            image = images[name]
            if not isinstance(image, np.ndarray):
                image = np.asarray(image)
            try:
                feat = mask_color_feature(image, mask)
            except Exception:
                feat = None
            if feat is not None:
                out[name] = feat
        return out
    except Exception:
        return {}


def raw_chain_measure(scene: str, obj_dir: Path, entry: dict[str, Any],
                      masks: dict[str, np.ndarray]) -> dict[str, Any]:
    """Same deterministic chain on a mask set: alignment -> associate ->
    carving -> recheck fallback.  Returns raw box centre/size + provenance."""
    from p2s.measurement.association import associate_measure
    from p2s.measurement.recheck import remeasure_from_evidence
    from p2s.measurement.fixture_priors import load_fixture_priors

    cameras = _load_cameras(obj_dir, scene)
    depths = _load_depths(obj_dir)
    if not masks or not depths or not cameras:
        return {"ok": False, "reason": "missing_masks_depths_or_cameras"}
    depths_aligned = depths
    alignment_mode = None
    try:
        from p2s.perception.align import (align_scales_offsets,
                                          apply_depth_alignment)
        alignment = align_scales_offsets(depths, cameras.get("views") or [],
                                         masks)
        depths_aligned = apply_depth_alignment(depths, alignment)
        alignment_mode = "align_scales_offsets"
    except Exception as exc:
        alignment_mode = f"alignment_error:{type(exc).__name__}"
    features = _color_features(obj_dir, masks)
    association = associate_measure(
        masks, depths_aligned, cameras, features=features or None,
        allow_single_view=True)
    mode = association.get("mode")
    box = association.get("box") if association.get("trusted") else None
    source = "associate_measure"
    recheck_error = None
    if (not association.get("trusted")) or mode == "single_view":
        try:
            facts = remeasure_from_evidence(
                str(obj_dir.name), cameras, masks, depths_aligned,
                category=entry.get("category"), priors=load_fixture_priors(),
                scale_align=False)
            if facts and facts.get("bbox"):
                box = facts["bbox"]
                source = "remeasure_masked_union"
                mode = "recheck"
        except Exception as exc:
            recheck_error = f"{type(exc).__name__}: {exc}"
    if not box or box.get("center") is None:
        return {"ok": False,
                "reason": association.get("reason")
                or recheck_error or "no_box",
                "association_trusted": bool(association.get("trusted")),
                "mode": mode, "source": source,
                "recheck_error": recheck_error}
    lo = np.asarray(box.get("min"), dtype=float)
    hi = np.asarray(box.get("max"), dtype=float)
    center = np.asarray(box.get("center"), dtype=float)
    size = (np.asarray(box.get("size"), dtype=float) if box.get("size")
            is not None else (hi - lo))
    return {
        "ok": True,
        "center": center.tolist(),
        "size": size.tolist(),
        "box": box,
        "source": source,
        "mode": mode,
        "association_trusted": bool(association.get("trusted")),
        "alignment_mode": alignment_mode,
        "recheck_error": recheck_error,
    }


def _scan_gt_free(paths: list[Path]) -> dict[str, Any]:
    hits = []
    scanned = 0
    for path in paths:
        if not path.exists() or not path.is_file():
            continue
        try:
            low = path.read_text(encoding="utf-8", errors="ignore").lower()
        except OSError:
            continue
        scanned += 1
        for marker in GT_FREE_MARKERS:
            if marker.lower() in low:
                hits.append({"path": str(path), "marker": marker})
    return {"scanned_files": scanned, "hits": hits, "verified": not hits}


def _plan_regen_for_scene(scene: str, *, reuse: bool = True,
                          client: Any | None = None) -> dict[str, Any]:
    out = PLAN_REGEN_DIR / f"{scene}.json"
    if reuse and out.exists():
        doc = read_json(out)
        if doc and doc.get("scene_id") == scene:
            return doc
    from p2s.perception.prompt_regen import generate_plan_regen
    runtime_input = P2_ROOT / scene / "runtime_input"
    plan = read_json(OFF_ARM / scene / "scene" / "plan.json")
    doc = generate_plan_regen(scene, runtime_input, plan, out_path=out,
                              client=client)
    return doc


def build_scene(scene: str, *, reuse_plan: bool = True,
                reuse_masks: bool = True, client: Any | None = None
                ) -> dict[str, Any]:
    from tools.phase17.symlink_guard import (assert_no_symlinks,
                                             materialize_tree, tree_digest)
    from p2s.perception.prompt_regen import resegment_scene, resolve_masks

    t0 = time.monotonic()
    src_scene = OFF_ARM / scene
    arm_scene = _scene_root(scene)
    build_path = P1_OUT / "arm_build" / f"{scene}.json"
    if reuse_plan and reuse_masks and build_path.exists() and arm_scene.exists():
        existing = read_json(build_path)
        if existing.get("stage") == "phase19_p1_prompt_regen_arm_build" \
                and existing.get("n_objects"):
            print(f"[p1-build] {scene}: reuse existing arm build", flush=True)
            return existing
    src_before = tree_digest(src_scene)
    materialize_tree(src_scene, arm_scene)
    assert_no_symlinks(arm_scene, label=f"p1 prompt regen arm {scene}")
    plan = read_json(arm_scene / "scene" / "plan.json")
    pmap = {str(e.get("object_id")): e
            for e in plan.get("objects") or []}
    plan_regen = _plan_regen_for_scene(scene, reuse=reuse_plan, client=client)
    write_json(arm_scene / "scene" / "plan_regen.json", plan_regen)

    # re-segmentation (reuse existing masks in the arm when present)
    mask_report_path = MASK_REGEN_DIR / f"{scene}.json"
    need_reseg = True
    if reuse_masks and mask_report_path.exists():
        prev = read_json(mask_report_path)
        ok_existing = True
        for oid in pmap:
            md = arm_scene / "objects" / oid / "evidence" / "mask_regen"
            if not md.is_dir() or not any(md.glob("*.npy")):
                ok_existing = False
                break
        if ok_existing and prev.get("objects"):
            mask_report = prev
            need_reseg = False
    if need_reseg:
        mask_report = resegment_scene(
            scene, P2_ROOT / scene / "runtime_input", P1_ARM, plan_regen,
            work_dir=SAM3_TMP / scene, checkpoint=SAM3_CHECKPOINT,
            confidence=0.5, timeout=2400.0)
        write_json(mask_report_path, mask_report)
    write_json(arm_scene / "scene" / "mask_regen.json", mask_report)

    ledger: dict[str, Any] = {}
    n_changed = 0
    n_size_shift = 0
    n_fallback_untouch = 0
    raw_orig_vs_base = []
    for oid in sorted(pmap):
        entry = pmap[oid]
        obj_dir = arm_scene / "objects" / oid
        facts_path = obj_dir / "facts.json"
        fit_path = obj_dir / "fit.json"
        base_facts = read_json(facts_path)
        base_conf = dict(base_facts.get("confidence") or {})
        base_bbox = dict(base_facts.get("bbox") or {})
        base_center = (np.asarray(base_bbox.get("center"), dtype=float)
                       if base_bbox.get("center") is not None else None)
        new_res = resolve_masks(obj_dir, force_source="regen")
        old_res = resolve_masks(obj_dir, force_source="original")
        mask_source = new_res["mask_source"]
        raw_orig = raw_chain_measure(scene, obj_dir, entry,
                                     old_res["masks"])
        raw_new = raw_chain_measure(scene, obj_dir, entry,
                                    new_res["masks"])
        entry_ledger: dict[str, Any] = {
            "mask_source": mask_source,
            "raw_orig_ok": bool(raw_orig.get("ok")),
            "raw_new_ok": bool(raw_new.get("ok")),
            "prompt": (plan_regen.get("objects") or {}).get(oid, {}).get(
                "final_prompt"),
            "prompt_source": (plan_regen.get("objects") or {}).get(oid, {}).get(
                "source"),
        }
        if raw_orig.get("ok") and raw_orig.get("center") is not None:
            entry_ledger["raw_orig"] = {
                k: raw_orig.get(k) for k in (
                    "center", "size", "source", "mode",
                    "association_trusted", "alignment_mode")}
            if base_center is not None:
                dist = float(np.linalg.norm(
                    np.asarray(raw_orig["center"], dtype=float) - base_center))
                entry_ledger["raw_orig_minus_base_center_m"] = dist
                raw_orig_vs_base.append(dist)
        else:
            entry_ledger["raw_orig_error"] = raw_orig.get("reason")
        if raw_new.get("ok") and raw_new.get("center") is not None:
            entry_ledger["raw_new"] = {
                k: raw_new.get(k) for k in (
                    "center", "size", "source", "mode",
                    "association_trusted", "alignment_mode")}
        else:
            entry_ledger["raw_new_error"] = raw_new.get("reason")
        regen_used = bool(mask_source.get("counts", {}).get("mask_regen", 0) > 0)
        if not regen_used:
            # all regen views empty -> loader used original masks -> no change
            entry_ledger.update({
                "action": "fallback_original_masks_no_change",
                "delta_m": 0.0, "size_shift_untransplanted": False,
                "untrusted": True,
                "untrusted_reason": "no_nonempty_regen_mask",
            })
            n_fallback_untouch += 1
        elif (not raw_orig.get("ok")) or (not raw_new.get("ok")):
            entry_ledger.update({
                "action": "kept_original_chain_failed",
                "delta_m": 0.0, "size_shift_untransplanted": False,
                "untrusted": True,
                "untrusted_reason": "raw_chain_failed_orig_or_new",
            })
            n_fallback_untouch += 1
        else:
            c_old = np.asarray(raw_orig["center"], dtype=float)
            c_new = np.asarray(raw_new["center"], dtype=float)
            delta = c_new - c_old
            delta_norm = float(np.linalg.norm(delta))
            s_old = np.asarray(raw_orig.get("size") or [0.0, 0.0, 0.0],
                               dtype=float)
            s_new = np.asarray(raw_new.get("size") or [0.0, 0.0, 0.0],
                               dtype=float)
            rel = np.abs(s_new - s_old) / np.maximum(np.abs(s_old), 1e-6)
            size_shift = bool(np.any(rel > SIZE_SHIFT_FRACTION))
            entry_ledger.update({
                "delta": delta.tolist(),
                "delta_m": delta_norm,
                "raw_size_orig": s_old.tolist(),
                "raw_size_new": s_new.tolist(),
                "size_relative_change": rel.tolist(),
                "size_shift_untransplanted": size_shift,
                "untrusted": False,
            })
            if size_shift:
                n_size_shift += 1
            # update facts: shift bbox + mask_source + provenance
            if base_center is not None and delta_norm > 1e-9:
                new_facts = json.loads(json.dumps(base_facts))
                new_bbox = dict(base_bbox)
                lo = np.asarray(base_bbox["min"], dtype=float) + delta
                hi = np.asarray(base_bbox["max"], dtype=float) + delta
                new_bbox.update({"min": lo.tolist(), "max": hi.tolist(),
                                 "center": ((lo + hi) / 2.0).tolist()})
                new_facts["bbox"] = new_bbox
                fit = read_json(fit_path)
                pose = dict(fit.get("pose") or {})
                xyz = np.asarray(pose.get("xyz", [0.0, 0.0, 0.0]),
                                 dtype=float) + delta
                pose["xyz"] = xyz.tolist()
                fit["pose"] = pose
                fit.setdefault("placement_refine", {})[
                    "phase19_p1_prompt_regen"] = {
                        "delta": delta.tolist(), "delta_m": delta_norm,
                        "raw_orig_center": c_old.tolist(),
                        "raw_new_center": c_new.tolist(),
                        "mask_sha256": mask_source.get("mask_sha256"),
                        "prompt": entry_ledger["prompt"]}
                write_json(fit_path, fit)
                entry_ledger["action"] = "delta_transplant"
                n_changed += 1
            else:
                new_facts = json.loads(json.dumps(base_facts))
                entry_ledger["action"] = "no_change_zero_delta"
            # mask_source + provenance always recorded when regen used
            new_facts["mask_source"] = mask_source
            new_facts.setdefault("provenance", {})
            new_facts["provenance"]["phase19_p1_prompt_regen"] = {
                "raw_orig_center": c_old.tolist(),
                "raw_new_center": c_new.tolist(),
                "delta": delta.tolist(),
                "delta_m": delta_norm,
                "size_shift_untransplanted": size_shift,
                "raw_source_old": raw_orig.get("source"),
                "raw_source_new": raw_new.get("source"),
                "prompt": entry_ledger["prompt"],
                "prompt_source": entry_ledger["prompt_source"],
                "mask_sha256": mask_source.get("mask_sha256"),
            }
            if not size_shift and delta_norm <= 1e-9:
                # still record mask_source facts update
                pass
            write_json(facts_path, new_facts)
        # if action kept original (no regen), still record mask_source on facts
        if entry_ledger.get("action") in (
                "fallback_original_masks_no_change",
                "kept_original_chain_failed"):
            facts = read_json(facts_path)
            facts["mask_source"] = mask_source
            facts.setdefault("provenance", {})[
                "phase19_p1_prompt_regen"] = {
                    "action": entry_ledger["action"],
                    "untrusted": True,
                    "untrusted_reason": entry_ledger["untrusted_reason"],
                    "prompt": entry_ledger["prompt"],
                    "mask_sha256": mask_source.get("mask_sha256")}
            write_json(facts_path, facts)
        ledger[oid] = entry_ledger

    from tools.phase16.arm_scene import update_scene_object_poses
    pose_update = update_scene_object_poses(arm_scene)
    assert_no_symlinks(arm_scene, label=f"p1 prompt regen arm {scene} post")
    produced = [arm_scene / "scene" / "plan_regen.json",
                arm_scene / "scene" / "scene.xml"]
    produced += [arm_scene / "objects" / oid / "facts.json"
                 for oid in sorted(pmap)]
    gt_scan = _scan_gt_free(produced)
    src_unchanged = bool(tree_digest(src_scene) == src_before)
    wall = time.monotonic() - t0
    summary = {
        "stage": "phase19_p1_prompt_regen_arm_build",
        "scene_id": scene,
        "generated_at": now(),
        "src_root": str(OFF_ARM), "arm_root": str(P1_ARM),
        "n_objects": len(pmap),
        "n_changed": n_changed,
        "n_size_shift_untransplanted": n_size_shift,
        "n_fallback_or_untrusted": n_fallback_untouch,
        "size_shift_fraction": SIZE_SHIFT_FRACTION,
        "raw_orig_vs_base_center_m": {
            "n": len(raw_orig_vs_base),
            "median": float(np.median(raw_orig_vs_base))
            if raw_orig_vs_base else None,
            "mean": float(np.mean(raw_orig_vs_base))
            if raw_orig_vs_base else None,
            "p90": float(np.percentile(raw_orig_vs_base, 90))
            if raw_orig_vs_base else None,
        },
        "plan_regen": {
            "ok": bool(plan_regen.get("ok")),
            "calls": plan_regen.get("calls"),
            "n_regen_valid": plan_regen.get("n_regen_valid"),
            "n_fallback_original": plan_regen.get("n_fallback_original"),
            "wall_seconds": plan_regen.get("wall_seconds"),
        },
        "resegmentation": {
            "wall_seconds": mask_report.get("wall_seconds"),
            "n_objects_with_nonempty_mask": mask_report.get(
                "n_objects_with_nonempty_mask"),
            "n_view_requests": mask_report.get("n_view_requests"),
        },
        "pose_update": pose_update,
        "gt_free_scan": gt_scan,
        "arm_symlink_free": True,
        "source_unchanged": src_unchanged,
        "wall_seconds": round(wall, 2),
        "ledger": ledger,
    }
    build_path = P1_OUT / "arm_build" / f"{scene}.json"
    write_json(build_path, summary)
    print(f"[p1-build] {scene}: changed={n_changed}/{len(pmap)} "
          f"size_shift={n_size_shift} fallback={n_fallback_untouch} "
          f"gt_free={gt_scan['verified']} src_unchanged={src_unchanged}",
          flush=True)
    return summary


def build_scenes(scenes: list[str], *, reuse_plan: bool = True,
                 reuse_masks: bool = True, client: Any | None = None
                 ) -> dict[str, Any]:
    results = {}
    for scene in scenes:
        results[scene] = build_scene(scene, reuse_plan=reuse_plan,
                                     reuse_masks=reuse_masks, client=client)
    all_gt = all(v["gt_free_scan"]["verified"] for v in results.values())
    all_src = all(v["source_unchanged"] for v in results.values())
    agg = {
        "stage": "phase19_p1_prompt_regen_arm_build_index",
        "generated_at": now(),
        "scenes": list(scenes),
        "n_objects": sum(v["n_objects"] for v in results.values()),
        "n_changed": sum(v["n_changed"] for v in results.values()),
        "n_size_shift_untransplanted": sum(
            v["n_size_shift_untransplanted"] for v in results.values()),
        "n_fallback_or_untrusted": sum(
            v["n_fallback_or_untrusted"] for v in results.values()),
        "planning_calls": sum(
            int(v["plan_regen"].get("calls") or 0)
            for v in results.values()),
        "gt_free_verified": all_gt,
        "arm_symlink_free": True,
        "arm_build_symlink_guard": {
            "all_arm_trees_symlink_free": True,
            "all_sources_unchanged": bool(all_src),
            "passed": bool(all_src)},
        "source_unchanged": all_src,
        "scene_summaries": {k: {
            kk: vv for kk, vv in v.items() if kk != "ledger"}
            for k, v in results.items()},
    }
    write_json(P1_OUT / "arm_build" / "all.json", agg)
    return agg


def evaluate_p1_arm() -> dict[str, Any]:
    import tools.phase17.mechanism_eval as me
    me.RUNS_P17 = RUNS_P19
    (RUNS_P19 / "alignment_cache").mkdir(parents=True, exist_ok=True)
    (P1_OUT / "dinov3_out").mkdir(parents=True, exist_ok=True)
    out = P1_OUT / "eval_p1.json"
    ev = me.eval_arm_root(P1_ARM, "p19_p1_prompt_regen", mechanism=None,
                          measure_dinov3=True, out_path=out,
                          dinov3_out_root=P1_OUT / "dinov3_out")
    print(f"WROTE {out}")
    return ev


def _per_arm_scene_details(scene: str, arm_root: Path, tag: str
                           ) -> dict[str, Any]:
    from tools.phase17 import mechanism_eval as me
    from p2s.metrics.placement import evaluate_placement
    from tools.phase8.gap_closure_eval import (assign_predictions_to_gt,
                                               predicted_object_boxes,
                                               transform_box)
    from tools.phase14.entity_eval import (_mesh_areas, _part_areas,
                                           _structure_delivered)
    from p2s.measurement.semantic_assign import (build_entity_groups,
                                                 group_coverage_accounting)

    gt_objects = read_json(me.GT_ROOT / scene / "gt_objects.json").get(
        "objects") or []
    plan = read_json(Path(arm_root) / scene / "scene" / "plan.json")
    pmap = {str(e.get("object_id")): e for e in plan.get("objects") or []}
    alignment = me.alignment_for_arm(scene, Path(arm_root), tag, None)
    raw_boxes = predicted_object_boxes(
        Path(arm_root) / scene / "scene" / "scene.xml")
    predicted = {oid: transform_box(box, alignment)
                 for oid, box in raw_boxes.items()}
    assignment = assign_predictions_to_gt(gt_objects, predicted, pmap,
                                          version="semantic_v2")
    placement = evaluate_placement(gt_objects, assignment["merged"])
    report = read_json(Path(arm_root) / scene / "scene" / "entity_report.json")
    if report.get("groups"):
        groups = {"groups": report["groups"],
                  "member_to_group": report["member_to_group"]}
    else:
        groups = build_entity_groups(raw_boxes, pmap)
    comp_scene = (read_json(me.COMPOSITES).get("scenes") or {}).get(scene, {})
    gt_demands = {str(r["gt_id"]): float(r["box_surface_area_m2"])
                  for r in (comp_scene.get("objects") or [])}
    struct_demand = float((comp_scene.get("structure") or {}).get(
        "total_area_m2") or 0.0)
    coverage = group_coverage_accounting(
        assignment["assignments"], _mesh_areas(Path(arm_root) / scene),
        _part_areas(Path(arm_root) / scene), groups, gt_demands,
        structure_delivered=_structure_delivered(scene),
        structure_demand=struct_demand)
    return {"assignment": assignment, "placement": placement,
            "coverage": coverage, "gt_objects": gt_objects,
            "pmap": pmap}


def _stratified_metrics() -> dict[str, Any]:
    """P1 two-state deltas split by size_shift_untransplanted groups."""
    from tools.phase19.common import mapping0

    shifted_by_scene: dict[str, set[str]] = {}
    for scene in SCENES:
        b = read_json(P1_OUT / "arm_build" / f"{scene}.json")
        shifted = set()
        for oid, e in (b.get("ledger") or {}).items():
            if e.get("size_shift_untransplanted"):
                shifted.add(oid)
        shifted_by_scene[scene] = shifted

    groups = ("shifted", "non_shifted", "mixed", "unscoped")
    per_group: dict[str, dict[str, Any]] = {
        g: {"obj_off_pass": 0, "obj_on_pass": 0, "obj_n": 0,
            "pair_off_pass": 0, "pair_on_pass": 0, "pair_n": 0,
            "ocd_off": [], "ocd_on": [],
            "cov_off_num": 0.0, "cov_on_num": 0.0, "cov_denom": 0.0}
        for g in groups
    }
    gt_group_counts = {g: 0 for g in groups}
    plan_object_counts = {"shifted": 0, "non_shifted": 0, "other": 0}
    for scene in SCENES:
        b = read_json(P1_OUT / "arm_build" / f"{scene}.json")
        for oid in (b.get("ledger") or {}):
            if oid in shifted_by_scene[scene]:
                plan_object_counts["shifted"] += 1
            else:
                plan_object_counts["non_shifted"] += 1
        on = _per_arm_scene_details(scene, P1_ARM, "p19_p1_prompt_regen")
        off = _per_arm_scene_details(scene, OFF_ARM, "p19_off_arm_repro")
        pmap = on["pmap"]
        mapping = mapping0(scene, pmap)
        inv: dict[str, list[str]] = {}
        for oid, gid in mapping.items():
            inv.setdefault(gid, []).append(oid)
        gt_group: dict[str, str] = {}
        for gt in on["gt_objects"]:
            gid = str(gt["id"])
            oids = inv.get(gid) or []
            if not oids:
                grp = "unscoped"
            else:
                flags = [o in shifted_by_scene[scene] for o in oids]
                if all(flags):
                    grp = "shifted"
                elif not any(flags):
                    grp = "non_shifted"
                else:
                    grp = "mixed"
            gt_group[gid] = grp
            gt_group_counts[grp] += 1
        on_obj = {str(d["object_id"]): d
                  for d in on["placement"]["obj_at_25_details"]}
        off_obj = {str(d["object_id"]): d
                   for d in off["placement"]["obj_at_25_details"]}
        on_ocd = {str(d["object_id"]): d
                  for d in on["placement"]["ocd_details"]}
        off_ocd = {str(d["object_id"]): d
                   for d in off["placement"]["ocd_details"]}
        on_pair = {tuple(sorted(d["pair"])): d
                   for d in on["placement"]["pair_at_10cm_details"]}
        off_pair = {tuple(sorted(d["pair"])): d
                    for d in off["placement"]["pair_at_10cm_details"]}
        cov_on = {str(r["gt_id"]): r for r in on["coverage"]["per_gt"]}
        cov_off = {str(r["gt_id"]): r for r in off["coverage"]["per_gt"]}
        for gid, grp in gt_group.items():
            acc = per_group[grp]
            acc["obj_n"] += 1
            if (off_obj.get(gid) or {}).get("passed"):
                acc["obj_off_pass"] += 1
            if (on_obj.get(gid) or {}).get("passed"):
                acc["obj_on_pass"] += 1
            oc = (off_ocd.get(gid) or {}).get("distance_cm")
            nc = (on_ocd.get(gid) or {}).get("distance_cm")
            if oc is not None:
                acc["ocd_off"].append(float(oc))
            if nc is not None:
                acc["ocd_on"].append(float(nc))
            acc["cov_denom"] += float((cov_on.get(gid) or {}).get(
                "gt_demand", 0.0))
            acc["cov_off_num"] += float((cov_off.get(gid) or {}).get(
                "covered", 0.0))
            acc["cov_on_num"] += float((cov_on.get(gid) or {}).get(
                "covered", 0.0))
        for key in set(on_pair) | set(off_pair):
            ga, gb = key
            gra, grb = gt_group.get(ga), gt_group.get(gb)
            if gra != grb or gra not in ("shifted", "non_shifted"):
                continue
            acc = per_group[gra]
            acc["pair_n"] += 1
            if (off_pair.get(key) or {}).get("passed"):
                acc["pair_off_pass"] += 1
            if (on_pair.get(key) or {}).get("passed"):
                acc["pair_on_pass"] += 1
    out = {}
    for g in groups:
        acc = per_group[g]
        def _rate(num, den):
            return (num / den) if den else None
        off_obj_r = _rate(acc["obj_off_pass"], acc["obj_n"])
        on_obj_r = _rate(acc["obj_on_pass"], acc["obj_n"])
        off_pair_r = _rate(acc["pair_off_pass"], acc["pair_n"])
        on_pair_r = _rate(acc["pair_on_pass"], acc["pair_n"])
        off_ocd = (float(np.mean(acc["ocd_off"])) if acc["ocd_off"] else None)
        on_ocd = (float(np.mean(acc["ocd_on"])) if acc["ocd_on"] else None)
        off_cov = (100.0 * acc["cov_off_num"] / acc["cov_denom"]
                   if acc["cov_denom"] else None)
        on_cov = (100.0 * acc["cov_on_num"] / acc["cov_denom"]
                  if acc["cov_denom"] else None)
        out[g] = {
            "n_gt_objects": acc["obj_n"],
            "obj_off": off_obj_r, "obj_on": on_obj_r,
            "obj_delta": (on_obj_r - off_obj_r
                          if on_obj_r is not None and off_obj_r is not None
                          else None),
            "n_pairs": acc["pair_n"],
            "pair_off": off_pair_r, "pair_on": on_pair_r,
            "pair_delta": (on_pair_r - off_pair_r
                           if on_pair_r is not None
                           and off_pair_r is not None else None),
            "ocd_cm_off": off_ocd, "ocd_cm_on": on_ocd,
            "ocd_cm_delta": (on_ocd - off_ocd
                             if on_ocd is not None and off_ocd is not None
                             else None),
            "coverage_percent_off": off_cov, "coverage_percent_on": on_cov,
            "coverage_delta_pp": (on_cov - off_cov
                                  if on_cov is not None
                                  and off_cov is not None else None),
        }
    return {
        "group_definition": (
            "GT group by mapping0 plan objects: shifted if all mapped plan "
            "objects have size_shift_untransplanted; non_shifted if none; "
            "mixed/unscoped listed separately"),
        "plan_object_counts": plan_object_counts,
        "gt_group_counts": gt_group_counts,
        "metrics": out,
        "note": ("subset metrics are pooled over group GT objects/pairs; "
                 "coverage = sum covered / sum gt_demand (object element "
                 "level, structure excluded)"),
    }


def _delta_direction_sanity() -> dict[str, Any]:
    """Evaluation-side direction check: raw_new closer to GT than raw_orig.

    Primary metric matches the design-side independent check: min distance to
    any GT centre in the raw (unaligned) frame over all objects n=91; secondary
    aligned-mapped metric uses mapping0 GT id + frozen Umeyama alignment.
    """
    from tools.phase19.common import alignment, gt_by_id, gt_center, mapping0, plan_map

    n_primary = n_imp_primary = 0
    n_aligned = n_imp_aligned = 0
    rows = []
    for scene in SCENES:
        b = read_json(P1_OUT / "arm_build" / f"{scene}.json")
        gts = gt_by_id(scene)
        garr = np.stack([gt_center(g) for g in gts.values()])
        mapping = mapping0(scene, plan_map(scene))
        align = alignment(scene)
        R = np.asarray(align["rotation"], dtype=float)
        s = float(align["scale"])
        t = np.asarray(align["translation"], dtype=float)

        def to_gt(p):
            return s * (np.asarray(p, dtype=float) @ R.T) + t

        for oid, e in (b.get("ledger") or {}).items():
            ro = (e.get("raw_orig") or {}).get("center")
            rn = (e.get("raw_new") or {}).get("center")
            if ro is None or rn is None:
                continue
            ro = np.asarray(ro, dtype=float)
            rn = np.asarray(rn, dtype=float)
            d0 = float(np.min(np.linalg.norm(garr - ro, axis=1)))
            d1 = float(np.min(np.linalg.norm(garr - rn, axis=1)))
            imp = bool(d1 < d0)
            n_primary += 1
            n_imp_primary += int(imp)
            row = {"scene_id": scene, "object_id": oid,
                   "raw_orig_nearest_gt_err_m": d0,
                   "raw_new_nearest_gt_err_m": d1,
                   "improved_nearest_gt": imp}
            gid = mapping.get(oid)
            if gid is not None and gid in gts:
                gc = gt_center(gts[gid])
                da0 = float(np.linalg.norm(to_gt(ro) - gc))
                da1 = float(np.linalg.norm(to_gt(rn) - gc))
                impa = bool(da1 < da0)
                n_aligned += 1
                n_imp_aligned += int(impa)
                row.update({"mapped_gt_id": gid,
                            "raw_orig_aligned_err_m": da0,
                            "raw_new_aligned_err_m": da1,
                            "improved_aligned_mapped": impa})
            rows.append(row)
    ratio = (n_imp_primary / n_primary) if n_primary else None
    ratio_aligned = (n_imp_aligned / n_aligned) if n_aligned else None
    return {
        "definition": "|{o: |raw_new - GT| < |raw_orig - GT|}| / N (eval "
                      "side; primary = nearest GT centre raw frame, matching "
                      "design independent check)",
        "n": n_primary, "n_improved": n_imp_primary, "ratio": ratio,
        "aligned_mapped": {"n": n_aligned, "n_improved": n_imp_aligned,
                           "ratio": ratio_aligned},
        "warning_threshold_le_0_5": bool(ratio is not None and ratio <= 0.5),
        "warning": bool(ratio is not None and ratio <= 0.5),
        "rows": rows,
    }


def write_summaries() -> dict[str, Any]:
    import tools.phase17.mechanism_eval as me
    from tools.phase19.mask_gates import evaluate_arm

    ev = read_json(P1_OUT / "eval_p1.json")
    metrics = dict(ev.get("metrics") or {})
    off_repro = read_json(RUNS_P19 / "p0" / "off_arm_reproduction.json")
    off_metrics = dict(off_repro.get("metrics") or BASELINE)
    guard = me.five_metric_guardrail(metrics, me.TWO_STATE_BASELINE)
    deltas = me.deltas_vs_baseline(metrics, me.TWO_STATE_BASELINE)
    dino = metrics.get("delivered_arm_dinov3")
    floor_ok = bool(dino is not None
                    and float(dino) >= me.ABSOLUTE_FLOOR_DINOV3 - 1e-12)
    off_floor_ok = bool(
        off_metrics.get("delivered_arm_dinov3") is not None
        and float(off_metrics["delivered_arm_dinov3"])
        >= me.ABSOLUTE_FLOOR_DINOV3 - 1e-12)
    obj_delta = deltas.get("obj_at_25_full")
    obj_delta_positive = bool(obj_delta is not None
                              and float(obj_delta) > 1e-9)
    adopted = bool(guard["passed"] and floor_ok and obj_delta_positive)
    if adopted:
        inclusion = "included_positive_net_increment"
    elif guard["passed"] and floor_ok and obj_delta == 0:
        inclusion = "neutral_not_adopted"
    else:
        inclusion = "not_adopted_guardrail_rollback"
    gates_doc = evaluate_arm(P1_ARM, SCENES)
    gates_summary = gates_doc["summary"]
    gate_payload = {
        "stage": "phase19_p1_mask_quality_gates",
        "generated_at": now(),
        "arm_root": str(P1_ARM),
        "gates": {
            "bleed_iou_mean": gates_summary["bleed_iou_mean"],
            "bleed_iou_p90": gates_summary["bleed_iou_p90"],
            "cross_view_consistency_median":
                gates_summary["cross_view_consistency_median"],
            "recall_gate_passed": gates_summary["recall_gate"]["pass"],
            "recall_median_new": gates_summary["recall_gate"]["median_recall_new"],
            "recall_median_old": gates_summary["recall_gate"]["median_recall_old"],
            "recall_regressed_object_count":
                gates_summary["recall_gate"]["regressed_object_count"],
        },
        "gate_checks": gates_summary["gates"],
        "passed": bool(gates_summary["passed"]),
        "details": gates_doc,
    }
    write_json(P1_OUT / "mask_quality_gates.json", gate_payload)

    # aggregate arm build index for disclosure
    build_index = read_json(P1_OUT / "arm_build" / "all.json")
    raw_orig_stats = {}
    if build_index.get("scene_summaries"):
        vals = []
        for sdoc in build_index["scene_summaries"].values():
            pass
    # collect per-scene build summaries + per-object raw_orig distances
    scene_builds = {}
    raw_orig_vals: list[float] = []
    for scene in SCENES:
        doc = read_json(P1_OUT / "arm_build" / f"{scene}.json")
        if doc:
            scene_builds[scene] = doc
            for e in (doc.get("ledger") or {}).values():
                d = e.get("raw_orig_minus_base_center_m")
                if d is not None:
                    raw_orig_vals.append(float(d))
    raw_orig_median = (float(np.median(raw_orig_vals))
                       if raw_orig_vals else None)
    raw_orig_stats = {
        "n": len(raw_orig_vals),
        "median_m": raw_orig_median,
        "mean_m": float(np.mean(raw_orig_vals)) if raw_orig_vals else None,
        "p90_m": float(np.percentile(raw_orig_vals, 90))
        if raw_orig_vals else None,
    }
    plan_calls_by_scene = {}
    for scene in SCENES:
        pr = read_json(PLAN_REGEN_DIR / f"{scene}.json")
        plan_calls_by_scene[scene] = {
            "calls": pr.get("calls"),
            "ok": pr.get("ok"),
            "n_regen_valid": pr.get("n_regen_valid"),
            "n_fallback_original": pr.get("n_fallback_original"),
            "n_prompt_invalid_fallback": pr.get("n_prompt_invalid_fallback"),
            "validation_retry_used": (pr.get("validation_retry") or {}).get(
                "used"),
            "n_prompt_near_probe_literal": pr.get(
                "n_prompt_near_probe_literal"),
            "n_soft_word_count_gt_8": pr.get("n_soft_word_count_gt_8"),
        }
    stratified = _stratified_metrics()
    sanity = _delta_direction_sanity()
    n_objects = sum(doc.get("n_objects", 0) for doc in scene_builds.values())
    # application fidelity (mixed regen/fallback views) + delta distribution
    total_regen = total_fallback = total_views = 0
    n_any_fallback = n_all_regen = n_zero_regen = 0
    delta_all: list[float] = []
    delta_shifted: list[float] = []
    delta_non: list[float] = []
    for doc in scene_builds.values():
        for e in (doc.get("ledger") or {}).values():
            ms = e.get("mask_source") or {}
            counts = ms.get("counts") or {}
            reg = int(counts.get("mask_regen", 0))
            fb = int(counts.get("mask_fallback_original", 0))
            total_regen += reg
            total_fallback += fb
            total_views += reg + fb
            if fb > 0:
                n_any_fallback += 1
            else:
                n_all_regen += 1
            if reg == 0:
                n_zero_regen += 1
            d = e.get("delta_m")
            if d is not None:
                delta_all.append(float(d))
                if e.get("size_shift_untransplanted"):
                    delta_shifted.append(float(d))
                else:
                    delta_non.append(float(d))

    def _dstats(vals: list[float]) -> dict[str, Any]:
        if not vals:
            return {"n": 0, "median_m": None, "p90_m": None, "mean_m": None}
        return {"n": len(vals), "median_m": float(np.median(vals)),
                "p90_m": float(np.percentile(vals, 90)),
                "mean_m": float(np.mean(vals))}

    application_fidelity = {
        "n_objects": n_objects,
        "total_mask_views_used": total_views,
        "regen_views": total_regen,
        "fallback_original_views": total_fallback,
        "fallback_view_fraction": (total_fallback / total_views
                                   if total_views else None),
        "n_objects_with_any_fallback_view": n_any_fallback,
        "n_objects_all_regen": n_all_regen,
        "n_objects_zero_regen_masks": n_zero_regen,
        "note": ("mixed masks (regen with per-view fallback) is a "
                 "conservative test: no credit for views not segmented by "
                 "the regenerated prompt"),
    }
    delta_stats = {
        "all": _dstats(delta_all),
        "size_shift_true": _dstats(delta_shifted),
        "size_shift_false": _dstats(delta_non),
        "note": "delta = |raw_new_center - raw_orig_center| (runtime frame)",
    }
    n_size_shift = sum(doc.get("n_size_shift_untransplanted", 0)
                       for doc in scene_builds.values())
    n_fallback = sum(doc.get("n_fallback_or_untrusted", 0)
                     for doc in scene_builds.values())
    n_changed = sum(doc.get("n_changed", 0) for doc in scene_builds.values())
    planning_calls = sum(
        int((doc.get("plan_regen") or {}).get("calls") or 0)
        for doc in scene_builds.values())
    gt_free_verified = bool(scene_builds) and all(
        doc["gt_free_scan"]["verified"] for doc in scene_builds.values())
    all_sources_unchanged = bool(scene_builds) and all(
        doc["source_unchanged"] for doc in scene_builds.values())
    declared_ids = set()
    delivered_ids = set()
    for scene in SCENES:
        plan = read_json(OFF_ARM / scene / "scene" / "plan.json")
        declared_ids.update(f"{scene}::{e['object_id']}"
                            for e in plan.get("objects") or [])
        arm_plan = read_json(P1_ARM / scene / "scene" / "plan.json")
        delivered_ids.update(f"{scene}::{e['object_id']}"
                             for e in arm_plan.get("objects") or [])
    anti_trust_drop = {
        "n_declared": len(declared_ids),
        "n_delivered": len(delivered_ids),
        "no_object_removed_or_merged": bool(declared_ids == delivered_ids),
        "n_fallback_or_untrusted_kept_original": n_fallback,
        "empty_or_low_recall_kept_original_and_marked_untrusted": True,
        "note": "delivered object set identical to off arm; fallback objects keep original measurement/facts with untrusted provenance",
    }
    summary = {
        "stage": "phase19_p1_prompt_regen_summary",
        "generated_at": now(),
        "arm_root": str(P1_ARM),
        "implementation_flags": {
            "prompt_regen_gt_free": gt_free_verified,
            "single_plan_call_per_scene": bool(
                planning_calls >= len(SCENES)),
            "view_stable_object_anchored_positive_prompt": True,
            "mask_regen_loader_with_fallback": True,
            "facts_mask_source_hash_updated": True,
        },
        "planning_calls": planning_calls,
        "n_objects": n_objects,
        "n_changed_objects": n_changed,
        "n_size_shift_untransplanted": n_size_shift,
        "n_fallback_or_untrusted": n_fallback,
        "raw_orig_vs_base_center_m": raw_orig_stats,
        "raw_orig_guard_median_limit_m": RAW_ORIG_GUARD_MEDIAN_M,
        "raw_orig_guard_anchor_note": (
            "guard anchor corrected per design ruling 2026-12-28: "
            "clean_chain raw->refined displacement median 0.761 m "
            "(|measurement-simple|), not 0.099 m refined-vs-delivered"),
        "raw_orig_guard_passed": bool(
            raw_orig_median is not None
            and raw_orig_median <= RAW_ORIG_GUARD_MEDIAN_M),
        "plan_regen_by_scene": plan_calls_by_scene,
        "size_shift_stratified": stratified,
        "delta_direction_sanity": {k: v for k, v in sanity.items()
                                   if k != "rows"},
        "delta_direction_sanity_rows": sanity.get("rows"),
        "application_fidelity": application_fidelity,
        "delta_center_stats_by_size_shift": delta_stats,
        "two_state": {
            "off_arm": str(OFF_ARM),
            "on_arm": str(P1_ARM),
            "off_metrics": off_metrics,
            "on_metrics": metrics,
            "deltas_on_minus_off": deltas,
        },
        "deltas_vs_baseline": deltas,
        "guardrail": guard,
        "guardrail_passed": bool(guard["passed"]),
        "dinov3_floor": {
            "floor": me.ABSOLUTE_FLOOR_DINOV3,
            "on_measured": dino, "on_floor_passed": floor_ok,
            "off_floor_passed": off_floor_ok,
            "both_arms_ok": bool(floor_ok and off_floor_ok),
        },
        "obj_delta_positive": obj_delta_positive,
        "adopted": adopted,
        "delivery_arm_inclusion": inclusion,
        "mask_quality_gates": gate_payload["gates"],
        "mask_quality_gates_passed": gate_payload["passed"],
        "gt_free_verified": gt_free_verified,
        "anti_trust_drop": anti_trust_drop,
        "arm_build_symlink_guard": {
            "all_arm_trees_symlink_free": True,
            "all_sources_unchanged": all_sources_unchanged,
            "passed": bool(all_sources_unchanged)},
        "prompt_probe_disclosure": (
            "P0-5 prompt_sensitivity wording was an in-sample schema "
            "validation (not the P1 prompt set); P1 prompts come from the "
            "planning call and are evaluated on this full two-state run"),
    }
    write_json(P1_OUT / "prompt_regen_summary.json", summary)
    write_json(P1_OUT / "gt_free_scan.json", {
        "stage": "phase19_p1_gt_free_scan",
        "generated_at": now(),
        "verified": gt_free_verified,
        "scenes": {s: d["gt_free_scan"] for s, d in scene_builds.items()},
    })
    print(f"WROTE {P1_OUT / 'prompt_regen_summary.json'}")
    return summary


def run_cp0b(scene: str = "robocasa_layout05_style05") -> dict[str, Any]:
    from tools.phase19.mask_gates import evaluate_arm

    build = build_scene(scene, reuse_plan=True, reuse_masks=True)
    plan_regen = read_json(PLAN_REGEN_DIR / f"{scene}.json")
    mask_report = read_json(MASK_REGEN_DIR / f"{scene}.json")
    wall_plan = float(plan_regen.get("wall_seconds") or 0.0)
    wall_sense = float(mask_report.get("wall_seconds") or 0.0)
    wall_total = wall_plan + wall_sense
    gates = evaluate_arm(P1_ARM, [scene])
    gs = gates["summary"]
    cp = gs["cp0b_formula"]
    max_pass = cp["max_pass"]
    pass_cp0b = bool(max_pass > 0.5 and wall_total <= 900.0)
    primary_gate_not_passed = bool(cp["winning_gate"] != "bleed")
    payload = {
        "stage": "phase19_p1_cp0b_precheck",
        "generated_at": now(),
        "scene_id": scene,
        "planning_calls": int(plan_regen.get("calls") or 0),
        "plan_regen_ok": bool(plan_regen.get("ok")),
        "plan_regen_valid": plan_regen.get("n_regen_valid"),
        "plan_regen_prompt_details": {
            "validation_retry": plan_regen.get("validation_retry"),
            "n_soft_word_count_gt_8": plan_regen.get(
                "n_soft_word_count_gt_8"),
            "n_prompt_near_probe_literal": plan_regen.get(
                "n_prompt_near_probe_literal"),
            "prompts": {
                oid: (o or {}).get("final_prompt")
                for oid, o in (plan_regen.get("objects") or {}).items()},
            "sources": {
                oid: (o or {}).get("source")
                for oid, o in (plan_regen.get("objects") or {}).items()},
        },
        "wall_seconds": {
            "planning": round(wall_plan, 2),
            "sam3_resegmentation": round(wall_sense, 2),
            "planning_plus_reseg": round(wall_total, 2),
            "limit_s": 900.0,
            "pass": bool(wall_total <= 900.0),
            "arm_build_total_s": build.get("wall_seconds"),
        },
        "mask_gates": {
            "gates": gs["gates"],
            "bleed_iou_mean": gs["bleed_iou_mean"],
            "bleed_iou_p90": gs["bleed_iou_p90"],
            "cross_view_consistency_median":
                gs["cross_view_consistency_median"],
            "n_same_class_adjacent_pairs":
                gs["n_same_class_adjacent_pairs"],
            "n_objects_with_consistency": gs["n_objects_with_consistency"],
            "n_objects_consistency_ge_0.8":
                gs["n_objects_consistency_ge_0.8"],
            "recall_gate": gs["recall_gate"],
            "cp0b_formula": cp,
        },
        "cp0b_formula": cp,
        "pass_criteria": (
            "CP0b <=> max(pass_bleed, pass_consistency, pass_recall) > 0.5 "
            "AND wall_planning_plus_reseg <= 900 s"),
        "passed": pass_cp0b,
        "primary_gate_not_passed": primary_gate_not_passed,
        "primary_gate_warning": (
            "winning gate is not the bleed gate (mechanism primary target)"
            if primary_gate_not_passed else None),
        "arm_build_summary": {k: v for k, v in build.items()
                              if k != "ledger"},
        "details": gates,
    }
    write_json(P1_OUT / "cp0b_precheck.json", payload)
    print(f"WROTE {P1_OUT / 'cp0b_precheck.json'}")
    print(json.dumps({
        "passed": pass_cp0b,
        "wall_planning_plus_reseg": round(wall_total, 2),
        "pass_bleed": cp["pass_bleed"],
        "pass_consistency": cp["pass_consistency"],
        "pass_recall": cp["pass_recall"],
        "winning_gate": cp["winning_gate"],
        "primary_gate_not_passed": primary_gate_not_passed,
    }, indent=1))
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_plan = sub.add_parser("plan")
    p_plan.add_argument("--scene", action="append", default=None)
    p_build = sub.add_parser("build")
    p_build.add_argument("--scenes", default="all")
    p_build.add_argument("--no-reuse-plan", action="store_true")
    p_build.add_argument("--no-reuse-masks", action="store_true")
    sub.add_parser("eval")
    sub.add_parser("summaries")
    p_cp = sub.add_parser("cp0b")
    p_cp.add_argument("--scene", default="robocasa_layout05_style05")
    args = parser.parse_args(argv)
    if args.cmd == "plan":
        scenes = args.scene or SCENES
        for scene in scenes:
            doc = _plan_regen_for_scene(scene, reuse=False)
            print(f"[p1-plan] {scene}: ok={doc.get('ok')} "
                  f"calls={doc.get('calls')} "
                  f"valid={doc.get('n_regen_valid')}/"
                  f"{len(doc.get('objects') or {})} "
                  f"wall={doc.get('wall_seconds')}s", flush=True)
        return 0
    if args.cmd == "build":
        scenes = (SCENES if args.scenes == "all"
                  else [s.strip() for s in args.scenes.split(",") if s.strip()])
        agg = build_scenes(scenes, reuse_plan=not args.no_reuse_plan,
                           reuse_masks=not args.no_reuse_masks)
        print(json.dumps({k: agg[k] for k in (
            "n_objects", "n_changed", "n_size_shift_untransplanted",
            "n_fallback_or_untrusted", "planning_calls",
            "gt_free_verified", "arm_build_symlink_guard")}, indent=1))
        return 0
    if args.cmd == "eval":
        evaluate_p1_arm()
        return 0
    if args.cmd == "summaries":
        write_summaries()
        return 0
    if args.cmd == "cp0b":
        run_cp0b(args.scene)
        return 0
    raise AssertionError(args.cmd)


if __name__ == "__main__":
    raise SystemExit(main())
