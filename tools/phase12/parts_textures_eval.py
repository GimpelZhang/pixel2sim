#!/usr/bin/env python3
"""Phase 12 P3: parts + procedural textures appearance evaluation (F2).

Arms (all start from the Phase 11 P2 ``full`` clean appearance run):
  * ``baseline``       - Phase 11 full arm (structure + object materials +
                         calibrated lighting), no new parts/textures;
  * ``parts_only``     - + RSI semantic parts (``p2s.scene.parts_enrich``);
  * ``textures_only``  - + procedural builtin textures (``p2s.dsl.textures``);
  * ``full``           - parts + textures.

Evaluation per scene (clean, GT-free at runtime):
  * Scene DINOv3 (16 fixed views, estimated runtime cameras);
  * synthetic-domain material delta-E / lighting boundary;
  * fixed-denominator coverage with the Phase 12 P3 step-4 rule: RSI semantic
    part geoms attached to an object count toward that object's delivered
    closed area, capped per GT element by ``min(delivered, GT demand)``
    (reported with and without parts; delivered-area-weighted never gates);
  * clean-render audit with the Phase 12 three texture-source assertions.

    python3 tools/phase12/parts_textures_eval.py --stage all
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import shutil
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
ARM_FLAGS = {
    "baseline": {"parts": False, "textures": False},
    "parts_only": {"parts": True, "textures": False},
    "textures_only": {"parts": False, "textures": True},
    "full": {"parts": True, "textures": True, "strength": 1.0},
    "sweet_0.25": {"parts": True, "textures": True, "strength": 0.25},
    "sweet_0.5": {"parts": True, "textures": True, "strength": 0.5},
    "sweet_0.75": {"parts": True, "textures": True, "strength": 0.75},
}
SWEET_ARMS = ("sweet_0.25", "sweet_0.5", "sweet_0.75")
BASELINE_DINOV3 = 0.5848428682783314
BASELINE_DELTA_E = 29.54576059721981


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


def _copy_run(src: Path, dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns(
        "evaluation", "_boundary_eval_renders", "derived"))


def build_arm(arm: str, *, src_root: Path, out_root: Path, scenes: list[str]
              ) -> dict[str, Any]:
    from p2s.dsl.textures import apply_procedural_textures
    from p2s.scene.parts_enrich import enrich_scene_parts

    flags = ARM_FLAGS[arm]
    arm_root = out_root / arm
    report: dict[str, Any] = {"arm": arm, "flags": flags, "scenes": {}}
    for scene in scenes:
        src = src_root / scene
        dst = arm_root / scene
        _copy_run(src, dst)
        scene_xml = dst / "scene" / "scene.xml"
        parts_report = None
        tex_report = None
        if flags["parts"]:
            parts_report = enrich_scene_parts(scene_xml,
                                              plan_path=dst / "scene" / "plan.json",
                                              appearance_params_path=dst / "appearance_params.json")
        if flags["textures"]:
            tex_report = apply_procedural_textures(
                scene_xml, appearance_params_path=dst / "appearance_params.json",
                strength=float(flags.get("strength", 1.0)))
        report["scenes"][scene] = {
            "objects_with_parts": (parts_report or {}).get("objects_with_parts", 0),
            "n_parts": (parts_report or {}).get("n_parts", 0),
            "n_textures": (tex_report or {}).get("n_textures", 0),
        }
        print(f"[p3-build] {arm} {scene}: parts="
              f"{(parts_report or {}).get('n_parts', 0)} "
              f"textures={(tex_report or {}).get('n_textures', 0)}", flush=True)
    _write(arm_root / "p3_build_report.json", report)
    return report


def _parts_by_object(run_dir: Path) -> dict[str, float]:
    params = _read(run_dir / "appearance_params.json")
    out: dict[str, float] = {}
    for rec in params.get("parts") or []:
        oid = str(rec.get("object_id") or "")
        if oid:
            out[oid] = out.get(oid, 0.0) + float(rec.get("surface_area_m2") or 0.0)
    return out


def _coverage(run_dir: Path, gt_dir: Path, est_cameras: Path) -> dict[str, Any]:
    from p2s.metrics.closure import scene_closure_from_run
    from tools.phase8.gap_closure_eval import (
        assign_predictions_to_gt, predicted_object_boxes,
        scene_similarity_alignment, transform_box)
    from tools.phase10.room_structure_eval import gt_structure_demand

    alignment = scene_similarity_alignment(est_cameras, gt_dir / "cameras.json")
    raw = predicted_object_boxes(run_dir / "scene" / "scene.xml")
    predicted = {oid: transform_box(box, alignment) for oid, box in raw.items()}
    gt_objects = _read(gt_dir / "gt_objects.json").get("objects") or []
    plan = _read(run_dir / "scene" / "plan.json")
    plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
    assignment = assign_predictions_to_gt(gt_objects, predicted, plan_map,
                                          version="semantic_v2")
    closure = scene_closure_from_run(run_dir)
    mesh_area: dict[str, float] = {}
    for mesh in closure.get("meshes") or []:
        if not mesh.get("closed"):
            continue
        parts = Path(str(mesh.get("path") or "")).parts
        oid = parts[parts.index("objects") + 1] if "objects" in parts else ""
        mesh_area[oid] = mesh_area.get(oid, 0.0) + float(mesh.get("area") or 0.0)
    part_area = _parts_by_object(run_dir)
    demand = gt_structure_demand(gt_dir)
    obj_num_parts = 0.0
    obj_num_noparts = 0.0
    obj_demand = 0.0
    for row in gt_objects:
        gid = str(row["id"])
        lo, hi = np.asarray(row["bbox_min"], float), np.asarray(row["bbox_max"], float)
        size = np.maximum(hi - lo, 0.0)
        gt_area = float(2.0 * (size[0] * size[1] + size[0] * size[2]
                               + size[1] * size[2]))
        obj_demand += gt_area
        comps = [str(c) for c in (assignment["assignments"].get(gid) or [])]
        if comps:
            without = float(sum(mesh_area.get(c, 0.0) for c in comps))
            with_parts = without + float(sum(part_area.get(c, 0.0) for c in comps))
            obj_num_noparts += min(without, gt_area)
            obj_num_parts += min(with_parts, gt_area)
    manifest = _read(run_dir / "scene" / "structure_manifest.json")
    delivered_structure = float(sum(
        float(e.get("surface_area") or 0.0)
        for e in (manifest.get("entities") or [])))
    struct_num = min(delivered_structure, demand["total_area"])
    denom = obj_demand + demand["total_area"]
    with_parts = 100.0 * (obj_num_parts + struct_num) / denom if denom > 0 else None
    without_parts = 100.0 * (obj_num_noparts + struct_num) / denom if denom > 0 else None
    return {
        "closed_coverage_fixed_denominator_percent": with_parts,
        "closed_coverage_without_parts_percent": without_parts,
        "parts_contribution_percent": (with_parts - without_parts
                                       if with_parts is not None
                                       and without_parts is not None else None),
        "object_numerator_with_parts": obj_num_parts,
        "object_numerator_without_parts": obj_num_noparts,
        "structure_numerator": struct_num,
        "denominator": denom,
        "parts_area_by_object": part_area,
    }


def eval_arm(arm: str, *, out_root: Path, p2_root: Path, gt_root: Path,
             scene_root: Path, scenes: list[str]) -> dict[str, Any]:
    from p2s.metrics.scene_dinov3 import evaluate_scene_dinov3
    from tools.phase8.sim2real_boundary_synth import evaluate_scene as boundary_eval
    from tools.phase9.clean_render_audit import audit_root, audit_run

    arm_root = out_root / arm
    rows = []
    for scene in scenes:
        run_dir = arm_root / scene
        p2_dir = p2_root / scene
        gt_dir = gt_root / scene
        est_cam = p2_dir / "runtime_input" / "cameras.json"
        row: dict[str, Any] = {"scene_id": scene}
        try:
            dino = evaluate_scene_dinov3(
                scene_root / scene, run_dir, cameras_path=est_cam,
                out_dir=run_dir / "evaluation" / "rgb16")
            row["scene_dinov3"] = dino.get("scene_dinov3")
        except Exception as exc:
            row["scene_dinov3"] = None
            row["dinov3_error"] = f"{type(exc).__name__}: {exc}"
        try:
            b = boundary_eval(scene, run_dir, scene_root=scene_root,
                              p2_root=p2_root)
            row["lighting"] = b.get("lighting")
            row["material"] = b.get("material")
            row["domain"] = b.get("domain")
        except Exception as exc:
            row["boundary_error"] = f"{type(exc).__name__}: {exc}"
        try:
            row.update(_coverage(run_dir, gt_dir, est_cam))
        except Exception as exc:
            row["coverage_error"] = f"{type(exc).__name__}: {exc}"
        audit = audit_run(run_dir)
        row["clean_render_audit"] = audit
        params = _read(run_dir / "appearance_params.json")
        parts = params.get("parts") or []
        row["n_objects_with_parts"] = len({p.get("object_id") for p in parts})
        row["n_parts"] = len(parts)
        rows.append(row)
        print(f"[p3-eval] {arm} {scene}: dino={row.get('scene_dinov3')} "
              f"dE={(row.get('material') or {}).get('delta_e_median')} "
              f"light={(row.get('lighting') or {}).get('passed')} "
              f"cov={row.get('closed_coverage_fixed_denominator_percent')} "
              f"audit={audit.get('passed')}", flush=True)

    def _mean(key):
        vals = [r.get(key) for r in rows if r.get(key) is not None]
        return float(statistics.mean(vals)) if vals else None

    dino_vals = [r["scene_dinov3"] for r in rows if r.get("scene_dinov3") is not None]
    de_vals = [((r.get("material") or {}).get("delta_e_median")) for r in rows
               if (r.get("material") or {}).get("delta_e_median") is not None]
    lighting_all = bool(rows) and all(
        bool((r.get("lighting") or {}).get("passed")) for r in rows)
    parts_scenes = sum(1 for r in rows if int(r.get("n_objects_with_parts") or 0) > 0)
    audits = [r["clean_render_audit"] for r in rows]
    assertions = {
        key: bool(rows) and all(
            (a.get("texture_source_assertions") or {}).get(key) is True
            for a in audits)
        for key in ("no_image_file_assets", "no_observation_hashes",
                    "procedural_param_source_recorded")
    }
    summary = {
        "stage": f"phase12_p3_eval_{arm}",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "arm": arm,
        "flags": ARM_FLAGS[arm],
        "run_root": str(arm_root),
        "scene_dinov3": float(statistics.mean(dino_vals)) if dino_vals else None,
        "scene_dinov3_valid_scenes": len(dino_vals),
        "material_delta_e_synth": (float(statistics.median(de_vals))
                                   if de_vals else None),
        "lighting_boundary_all_scenes_passed": lighting_all,
        "closed_coverage_fixed_denominator_percent": _mean(
            "closed_coverage_fixed_denominator_percent"),
        "closed_coverage_without_parts_percent": _mean(
            "closed_coverage_without_parts_percent"),
        "parts_contribution_percent": _mean("parts_contribution_percent"),
        "parts_scenes_with_rsi": parts_scenes,
        "n_parts_total": int(sum(int(r.get("n_parts") or 0) for r in rows)),
        "structure_area_ratio": None,
        "clean_render_audit": {
            "geometry_clean": all(a.get("geometry_clean") is True for a in audits),
            "texture_clean": all(a.get("texture_clean") is True for a in audits),
            "texture_source_assertions": assertions,
            "passed_all": all(a.get("passed") is True for a in audits),
            "pass_scenes": sum(1 for a in audits if a.get("passed") is True),
            "required_pass_scenes": len(rows),
        },
        "coverage_rule": (
            "fixed-denominator coverage with P3 step-4 rule: RSI semantic part "
            "geom surface areas attached to an object count toward that "
            "object's delivered closed area, capped per GT element by "
            "min(delivered, GT element area demand); structure term unchanged; "
            "delivered-area-weighted never gates"),
        "scenes": rows,
        "model_calls": 0,
    }
    # structure area ratio (same definition as Phase 10/11)
    ratios = []
    for r in rows:
        try:
            manifest = _read(arm_root / r["scene_id"] / "scene" /
                             "structure_manifest.json")
            s_area = float(sum(float(e.get("surface_area") or 0.0)
                               for e in manifest.get("entities") or []))
            # delivered object area from closure
            from p2s.metrics.closure import scene_closure_from_run
            closure = scene_closure_from_run(arm_root / r["scene_id"])
            obj_area = float(sum(float(m.get("area") or 0.0)
                                 for m in closure.get("meshes") or []
                                 if m.get("closed")))
            if obj_area > 0:
                ratios.append(s_area / obj_area)
        except Exception:
            continue
    summary["structure_area_ratio"] = (float(statistics.mean(ratios))
                                       if ratios else None)
    summary["structure_area_ratio_note"] = (
        "delivered structure surface / closed delivered object mesh surface "
        "(part geoms excluded from object mesh area)")
    _write(arm_root / "parts_textures_arm_eval.json", summary)
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", default="all",
                        choices=["build", "eval", "all"])
    parser.add_argument("--arms", default="baseline,parts_only,textures_only,full,sweet_0.25,sweet_0.5,sweet_0.75")
    parser.add_argument("--src-root", default="/mnt/E/pixel2sim/runs_p11/p2/full")
    parser.add_argument("--p2-root", default="/mnt/E/pixel2sim/runs_p8/p2")
    parser.add_argument("--gt-root", default="/mnt/E/pixel2sim/scenes_p8/_gt")
    parser.add_argument("--scene-root", default="/mnt/E/pixel2sim/scenes_p8")
    parser.add_argument("--out-root", default="/mnt/E/pixel2sim/runs_p12/p3")
    parser.add_argument("--scenes", default=",".join(SCENES))
    parser.add_argument("--reuse-eval", action="store_true",
                        help="reuse existing per-arm eval json (summary rebuild)")
    args = parser.parse_args(argv)
    src_root, p2_root, gt_root = Path(args.src_root), Path(args.p2_root), Path(args.gt_root)
    scene_root, out_root = Path(args.scene_root), Path(args.out_root)
    scenes = [s.strip() for s in args.scenes.split(",") if s.strip()]
    arms = [a.strip() for a in args.arms.split(",") if a.strip()]
    for arm in arms:
        if args.stage in ("build", "all"):
            build_arm(arm, src_root=src_root, out_root=out_root, scenes=scenes)
        if args.stage in ("eval", "all"):
            arm_eval = out_root / arm / "parts_textures_arm_eval.json"
            if args.reuse_eval and args.stage == "eval" and arm_eval.exists():
                print(f"[p3-eval] {arm}: reuse {arm_eval}", flush=True)
            else:
                eval_arm(arm, out_root=out_root, p2_root=p2_root, gt_root=gt_root,
                         scene_root=scene_root, scenes=scenes)
    if args.stage in ("eval", "all"):
        arm_summaries = {}
        for arm in arms:
            d = _read(out_root / arm / "parts_textures_arm_eval.json")
            if d:
                arm_summaries[arm] = {
                    k: d.get(k) for k in (
                        "scene_dinov3", "material_delta_e_synth",
                        "lighting_boundary_all_scenes_passed",
                        "closed_coverage_fixed_denominator_percent",
                        "parts_scenes_with_rsi", "clean_render_audit")}
        full = _read(out_root / "full" / "parts_textures_arm_eval.json")
        baseline = _read(out_root / "baseline" / "parts_textures_arm_eval.json")
        sweet_rows = {}
        for sarm in SWEET_ARMS:
            d = _read(out_root / sarm / "parts_textures_arm_eval.json")
            if d:
                sweet_rows[sarm] = {k: d.get(k) for k in (
                    "scene_dinov3", "material_delta_e_synth",
                    "lighting_boundary_all_scenes_passed",
                    "closed_coverage_fixed_denominator_percent",
                    "clean_render_audit")}
        sweet_candidates = []
        for sarm, row in sweet_rows.items():
            dino = row.get("scene_dinov3")
            de = row.get("material_delta_e_synth")
            if (dino is not None and de is not None
                    and dino > BASELINE_DINOV3 and de <= BASELINE_DELTA_E
                    and bool(row.get("lighting_boundary_all_scenes_passed"))
                    and (row.get("clean_render_audit") or {}).get("passed_all")):
                sweet_candidates.append((float(dino), sarm))
        sweet_candidates.sort(reverse=True)
        sweet_found = bool(sweet_candidates)
        delivered_arm = sweet_candidates[0][1] if sweet_found else "full"
        delivered = _read(out_root / delivered_arm / "parts_textures_arm_eval.json") \
            if delivered_arm != "full" else full

        def _delta(a, b, key):
            va = (a or {}).get(key)
            vb = (b or {}).get(key)
            if va is None or vb is None:
                return None
            return float(va) - float(vb)

        attribution = {
            "structure_materials": {
                "source": "inherited from Phase 11 P2 full arm (calibrated "
                          "structure + object materials + lighting)",
                "scene_dinov3": (baseline or {}).get("scene_dinov3"),
                "material_delta_e_synth": (baseline or {}).get(
                    "material_delta_e_synth"),
            },
            "object_parts": {
                "scene_dinov3": (arm_summaries.get("parts_only") or {}).get(
                    "scene_dinov3"),
                "delta_dinov3_vs_baseline": _delta(
                    arm_summaries.get("parts_only"), baseline, "scene_dinov3"),
                "delta_delta_e_vs_baseline": _delta(
                    arm_summaries.get("parts_only"), baseline,
                    "material_delta_e_synth"),
                "parts_scenes_with_rsi": (arm_summaries.get("parts_only") or {}).get(
                    "parts_scenes_with_rsi"),
            },
            "lighting": {
                "source": "inherited from Phase 11 P2 calibrated lighting",
                "lighting_boundary_all_scenes_passed": (baseline or {}).get(
                    "lighting_boundary_all_scenes_passed"),
            },
            "procedural_textures": {
                "scene_dinov3": (arm_summaries.get("textures_only") or {}).get(
                    "scene_dinov3"),
                "delta_dinov3_vs_baseline": _delta(
                    arm_summaries.get("textures_only"), baseline, "scene_dinov3"),
                "delta_delta_e_vs_baseline": _delta(
                    arm_summaries.get("textures_only"), baseline,
                    "material_delta_e_synth"),
            },
            "full_minus_baseline": {
                "scene_dinov3": _delta(full, baseline, "scene_dinov3"),
                "material_delta_e_synth": _delta(full, baseline,
                                                 "material_delta_e_synth"),
            },
            "arms": arm_summaries,
        }
        attribution["texture_strength_sweep"] = {
            "sweet_arms": sweet_rows,
            "criterion": ("DeltaE <= baseline 29.5458 AND DINOv3 > baseline "
                          "0.5848 AND lighting all-pass AND clean audit pass"),
            "sweet_spot_found": sweet_found,
            "sweet_candidates": [sarm for _, sarm in sweet_candidates],
            "delivered_arm": delivered_arm,
            "dual_column_full_strength_1.0": {
                "scene_dinov3": full.get("scene_dinov3"),
                "material_delta_e_synth": full.get("material_delta_e_synth"),
                "lighting_boundary_all_scenes_passed": full.get(
                    "lighting_boundary_all_scenes_passed"),
            },
        }
        summary = {
            "stage": "phase12_p3_parts_textures_eval",
            "generated_at": _dt.datetime.now().astimezone().isoformat(
                timespec="seconds"),
            "run_root": str(out_root / delivered_arm),
            "delivered_arm": delivered_arm,
            "sweet_spot_found": sweet_found,
            "scene_dinov3": delivered.get("scene_dinov3"),
            "material_delta_e_synth": delivered.get("material_delta_e_synth"),
            "lighting_boundary_all_scenes_passed": delivered.get(
                "lighting_boundary_all_scenes_passed"),
            "closed_coverage_fixed_denominator_percent": delivered.get(
                "closed_coverage_fixed_denominator_percent"),
            "closed_coverage_without_parts_percent": delivered.get(
                "closed_coverage_without_parts_percent"),
            "parts_contribution_percent": delivered.get(
                "parts_contribution_percent"),
            "parts_scenes_with_rsi": delivered.get("parts_scenes_with_rsi"),
            "n_parts_total": delivered.get("n_parts_total"),
            "clean_render_audit": delivered.get("clean_render_audit"),
            "coverage_rule_disclosure_recorded": True,
            "coverage_rule": delivered.get("coverage_rule"),
            "structure_area_ratio": delivered.get("structure_area_ratio"),
            "attribution": attribution,
            "model_calls": 0,
        }
        out = out_root / "parts_textures_summary.json"
        _write(out, summary)
        print(f"WROTE {out}")
        print(json.dumps({k: summary[k] for k in (
            "scene_dinov3", "material_delta_e_synth",
            "closed_coverage_fixed_denominator_percent",
            "closed_coverage_without_parts_percent", "parts_scenes_with_rsi",
            "clean_render_audit")}, indent=1, default=float))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
