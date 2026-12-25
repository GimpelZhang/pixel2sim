#!/usr/bin/env python3
"""Phase 14 P2: four-arm texture evaluation + photometric calibration (F2).

Arms (start from the Phase 12 full appearance run ``runs_p12/p3/full``):
  * ``baseline``        - Phase 12 full arm;
  * ``prior_only``      - prior-library category colour + low-frequency texture;
  * ``highfreq_only``   - high-frequency procedural checker with fitted colour;
  * ``combo``           - prior v2 contrast/grid + high-frequency checker;
  * ``combo_calibrated``- combo + per-scene photometric calibration
                          (``p2s.appearance.photometric_calib``: exposure/
                          ambient fit + fitted texture colour update).

Evaluation per scene (clean, GT-free at runtime): Scene DINOv3, synthetic
material delta-E / lighting boundary, fixed-denominator coverage with GT
composite demand, clean-render audit four-check.  The three photometric
constraints are read from the SAME delivered arm.  Writes
``runs_p14/p2/texture_prior_summary.json``.

    tools/run.sh python tools/phase14/texture_v2_eval.py --stage all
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
SRC_ROOT = Path("/mnt/E/pixel2sim/runs_p12/p3/full")
OUT_ROOT = Path("/mnt/E/pixel2sim/runs_p14/p2")
P2_ROOT = Path("/mnt/E/pixel2sim/runs_p8/p2")
GT_ROOT = Path("/mnt/E/pixel2sim/scenes_p8/_gt")
SCENE_ROOT = Path("/mnt/E/pixel2sim/scenes_p8")
ARM_FLAGS = {
    "baseline": None,
    "prior_only": {"use_prior_color": True, "highfreq": False, "prior": True},
    "highfreq_only": {"use_prior_color": False, "highfreq": True, "prior": False},
    "combo": {"use_prior_color": False, "highfreq": True, "prior": True},
    "combo_calibrated": {"use_prior_color": False, "highfreq": True, "prior": True,
                         "calibrated": True, "iterations": 5},
    # CP1 bounded calibration-strength sweep (p2s_design ruling 2026-12-27):
    # deterministic iteration-count frontier, zero model calls.
    "sweep_it1": {"use_prior_color": False, "highfreq": True, "prior": True,
                  "calibrated": True, "iterations": 1},
    "sweep_it2": {"use_prior_color": False, "highfreq": True, "prior": True,
                  "calibrated": True, "iterations": 2},
    "sweep_it3": {"use_prior_color": False, "highfreq": True, "prior": True,
                  "calibrated": True, "iterations": 3},
}
BASE_EVAL_ARMS = ("baseline", "prior_only", "highfreq_only", "combo",
                  "combo_calibrated")
EVAL_ARMS = BASE_EVAL_ARMS + ("sweep_it1", "sweep_it2", "sweep_it3")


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


def build_arm(arm: str, *, library: dict[str, Any], scenes: list[str],
              photometric_iterations: int = 5) -> dict[str, Any]:
    from p2s.dsl.textures_v2 import apply_textures_v2
    from p2s.appearance.photometric_calib import calibrate_scene

    arm_root = OUT_ROOT / arm
    flags = ARM_FLAGS[arm]
    report: dict[str, Any] = {"arm": arm, "flags": flags, "scenes": {}}
    for scene in scenes:
        src = SRC_ROOT / scene
        dst = arm_root / scene
        _copy_run(src, dst)
        tex_report = None
        if flags is not None and not flags.get("calibrated"):
            tex_report = apply_textures_v2(
                dst / "scene" / "scene.xml",
                appearance_params_path=dst / "appearance_params.json",
                prior_library=(library if flags["prior"] else None),
                highfreq=bool(flags["highfreq"]),
                use_prior_color=bool(flags["use_prior_color"]),
                strength=1.0)
        elif flags is not None and flags.get("calibrated"):
            base = OUT_ROOT / "combo" / scene
            if base.exists():
                _copy_run(base, dst)
            tex_report = apply_textures_v2(
                dst / "scene" / "scene.xml",
                appearance_params_path=dst / "appearance_params.json",
                prior_library=(library if flags["prior"] else None),
                highfreq=bool(flags["highfreq"]),
                use_prior_color=bool(flags["use_prior_color"]),
                strength=1.0)
            calib = calibrate_scene(
                dst, P2_ROOT / scene / "runtime_input" / "cameras.json",
                SCENE_ROOT / scene / "rgb",
                iterations=int(flags.get("iterations",
                                         photometric_iterations)))
            report["scenes"][scene] = {
                "n_textures": (tex_report or {}).get("n_textures", 0),
                "prior_ids_used": (tex_report or {}).get("prior_ids_used", []),
                "photometric_calibration": {
                    "initial_metrics": calib.get("initial_metrics"),
                    "final_metrics": calib.get("final_metrics"),
                    "cumulative_lighting_gain": calib.get(
                        "cumulative_lighting_gain"),
                },
            }
            print(f"[p2-build] {arm} {scene}: textures="
                  f"{(tex_report or {}).get('n_textures', 0)} "
                  f"calib={calib.get('final_metrics')}", flush=True)
            continue
        report["scenes"][scene] = {
            "n_textures": (tex_report or {}).get("n_textures", 0),
            "prior_ids_used": (tex_report or {}).get("prior_ids_used", []),
        }
        print(f"[p2-build] {arm} {scene}: textures="
              f"{(tex_report or {}).get('n_textures', 0)}", flush=True)
    _write(arm_root / "p2_build_report.json", report)
    return report


def eval_arm(arm: str, *, scenes: list[str], composites: dict[str, Any]
             ) -> dict[str, Any]:
    from p2s.metrics.scene_dinov3 import evaluate_scene_dinov3
    from tools.phase8.sim2real_boundary_synth import evaluate_scene as boundary_eval
    from tools.phase9.clean_render_audit import audit_run
    from tools.phase12.parts_textures_eval import _coverage

    arm_root = OUT_ROOT / arm
    rows = []
    for scene in scenes:
        run_dir = arm_root / scene
        p2_dir = P2_ROOT / scene
        gt_dir = GT_ROOT / scene
        est_cam = p2_dir / "runtime_input" / "cameras.json"
        row: dict[str, Any] = {"scene_id": scene}
        try:
            dino = evaluate_scene_dinov3(
                SCENE_ROOT / scene, run_dir, cameras_path=est_cam,
                out_dir=run_dir / "evaluation" / "rgb16")
            row["scene_dinov3"] = dino.get("scene_dinov3")
        except Exception as exc:
            row["scene_dinov3"] = None
            row["dinov3_error"] = f"{type(exc).__name__}: {exc}"
        try:
            b = boundary_eval(scene, run_dir, scene_root=SCENE_ROOT,
                              p2_root=P2_ROOT)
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
        print(f"[p2-eval] {arm} {scene}: dino={row.get('scene_dinov3')} "
              f"dE={(row.get('material') or {}).get('delta_e_median')} "
              f"light={(row.get('lighting') or {}).get('passed')} "
              f"cov={row.get('closed_coverage_fixed_denominator_percent')} "
              f"audit={audit.get('passed')}", flush=True)

    dino_vals = [r["scene_dinov3"] for r in rows if r.get("scene_dinov3") is not None]
    de_vals = [((r.get("material") or {}).get("delta_e_median")) for r in rows
               if (r.get("material") or {}).get("delta_e_median") is not None]
    lighting_all = bool(rows) and all(
        bool((r.get("lighting") or {}).get("passed")) for r in rows)
    audits = [r["clean_render_audit"] for r in rows]
    assertions = {}
    for key in ("no_image_file_assets", "no_observation_hashes",
                "procedural_param_source_recorded",
                "generation_input_whitelist", "param_hash_provenance"):
        assertions[key] = bool(audits) and all(
            (a.get("texture_source_assertions") or {}).get(key) is True
            for a in audits)
    four_check = bool(audits) and all(
        (a.get("texture_source_assertions") or {}).get("four_check_passed") is True
        for a in audits)
    summary = {
        "stage": f"phase14_p2_eval_{arm}",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "arm": arm,
        "flags": ARM_FLAGS[arm],
        "run_root": str(arm_root),
        "scene_dinov3": float(statistics.mean(dino_vals)) if dino_vals else None,
        "scene_dinov3_valid_scenes": len(dino_vals),
        "material_delta_e_synth": (float(statistics.median(de_vals))
                                   if de_vals else None),
        "lighting_boundary_all_scenes_passed": lighting_all,
        "lighting_scenes_passed": sum(
            1 for r in rows if (r.get("lighting") or {}).get("passed")),
        "closed_coverage_fixed_denominator_percent": _mean(
            rows, "closed_coverage_fixed_denominator_percent"),
        "closed_coverage_without_parts_percent": _mean(
            rows, "closed_coverage_without_parts_percent"),
        "parts_contribution_percent": _mean(rows, "parts_contribution_percent"),
        "parts_scenes_with_rsi": sum(1 for r in rows
                                     if int(r.get("n_objects_with_parts") or 0) > 0),
        "n_parts_total": int(sum(int(r.get("n_parts") or 0) for r in rows)),
        "clean_render_audit": {
            "geometry_clean": all(a.get("geometry_clean") is True for a in audits),
            "texture_clean": all(a.get("texture_clean") is True for a in audits),
            "texture_source_assertions": assertions,
            "four_check_passed": four_check,
            "passed_all": all(a.get("passed") is True for a in audits),
            "pass_scenes": sum(1 for a in audits if a.get("passed") is True),
            "required_pass_scenes": len(rows),
        },
        "scenes": rows,
        "model_calls": 0,
    }
    _write(arm_root / "p2_arm_eval.json", summary)
    return summary


def _mean(rows, key):
    vals = [r.get(key) for r in rows if r.get(key) is not None]
    return float(statistics.mean(vals)) if vals else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", default="all",
                        choices=["build", "eval", "all", "summary"])
    parser.add_argument("--scenes", default=",".join(SCENES))
    parser.add_argument("--arms", default=",".join(BASE_EVAL_ARMS))
    parser.add_argument("--photometric-iterations", type=int, default=5)
    args = parser.parse_args(argv)
    scenes = [s.strip() for s in args.scenes.split(",") if s.strip()]
    arms = [a.strip() for a in args.arms.split(",") if a.strip()]
    composites = _read(Path("/mnt/E/pixel2sim/runs_p14/p0/gt_composites_frozen.json"))
    library = _read(OUT_ROOT / "texture_prior_library.json")
    if args.stage in ("build", "all"):
        for arm in arms:
            build_arm(arm, library=library, scenes=scenes,
                      photometric_iterations=args.photometric_iterations)
    if args.stage in ("eval", "all"):
        for arm in arms:
            eval_arm(arm, scenes=scenes, composites=composites)
    # assemble summary from saved per-arm eval JSONs
    arm_eval = {}
    for arm in EVAL_ARMS:
        d = _read(OUT_ROOT / arm / "p2_arm_eval.json")
        if d:
            arm_eval[arm] = {k: v for k, v in d.items() if k != "scenes"}
    # CP1 bounded calibration-strength frontier record (if swept)
    sweep_rows = []
    for arm in EVAL_ARMS:
        if arm not in arm_eval or arm in ("baseline",):
            continue
        ev = arm_eval[arm]
        sweep_rows.append({
            "arm": arm,
            "iterations": (ARM_FLAGS.get(arm) or {}).get("iterations", 0)
            if (ARM_FLAGS.get(arm) or {}).get("calibrated") else 0,
            "scene_dinov3": ev.get("scene_dinov3"),
            "material_delta_e_synth": ev.get("material_delta_e_synth"),
            "lighting_scenes_passed": ev.get("lighting_scenes_passed"),
            "lighting_boundary_all_scenes_passed": ev.get(
                "lighting_boundary_all_scenes_passed"),
            "all_three_constraints_same_arm": bool(
                ev.get("scene_dinov3") is not None
                and ev["scene_dinov3"] >= 0.65
                and ev.get("material_delta_e_synth") is not None
                and ev["material_delta_e_synth"] <= 20.0
                and ev.get("lighting_boundary_all_scenes_passed") is True),
        })
    def _constraints_satisfied(ev: dict[str, Any]) -> int:
        return sum([
            bool(ev.get("scene_dinov3") is not None
                 and ev["scene_dinov3"] >= 0.65),
            bool(ev.get("material_delta_e_synth") is not None
                 and ev["material_delta_e_synth"] <= 20.0),
            bool(ev.get("lighting_boundary_all_scenes_passed") is True),
        ])

    same_arm_satisfying = []
    frontier_scores = []
    for arm, ev in arm_eval.items():
        if (ev.get("scene_dinov3") is not None
                and ev["scene_dinov3"] >= 0.65
                and ev.get("material_delta_e_synth") is not None
                and ev["material_delta_e_synth"] <= 20.0
                and ev.get("lighting_boundary_all_scenes_passed") is True):
            same_arm_satisfying.append((float(ev["scene_dinov3"]), arm))
        frontier_scores.append((
            _constraints_satisfied(ev),
            float(ev.get("scene_dinov3") or 0.0),
            arm,
        ))
    same_arm_satisfying.sort(reverse=True)
    if same_arm_satisfying:
        delivered_arm = same_arm_satisfying[0][1]
    else:
        # Deterministic frontier delivery rule (CP1-P2 bounded sweep ruling):
        # when no arm satisfies all three constraints, deliver the arm with the
        # most satisfied constraints, tie-broken by highest DINOv3 (then name).
        frontier_scores.sort(reverse=True)
        delivered_arm = frontier_scores[0][2] if frontier_scores else "combo"
    delivered = arm_eval.get(delivered_arm) or {}
    baseline = arm_eval.get("baseline") or {}

    def _delta(a, b, key):
        va, vb = (a or {}).get(key), (b or {}).get(key)
        if va is None or vb is None:
            return None
        return float(va) - float(vb)

    def _brief(ev):
        return {k: (ev or {}).get(k) for k in (
            "scene_dinov3", "material_delta_e_synth",
            "lighting_boundary_all_scenes_passed", "lighting_scenes_passed",
            "closed_coverage_fixed_denominator_percent", "clean_render_audit")}

    attribution = {
        "baseline": _brief(baseline),
        "prior_only": _brief(arm_eval.get("prior_only")),
        "highfreq_only": _brief(arm_eval.get("highfreq_only")),
        "combo": _brief(arm_eval.get("combo")),
        "combo_calibrated": _brief(arm_eval.get("combo_calibrated")),
        "delivered_arm_recorded": delivered_arm,
        "frontier_selection_rule": (
            "no all-three intersection: deliver arm with most satisfied "
            "constraints, tie-broken by highest DINOv3 (deterministic)"),
        "deltas_vs_baseline": {
            arm: {"scene_dinov3": _delta(ev, baseline, "scene_dinov3"),
                  "material_delta_e_synth": _delta(ev, baseline,
                                                   "material_delta_e_synth"),
                  "lighting_scenes_passed": (
                      (ev.get("lighting_scenes_passed") or 0)
                      - (baseline.get("lighting_scenes_passed") or 0))}
            for arm, ev in arm_eval.items() if arm != "baseline"},
        "arms": arm_eval,
    }
    lib_summary = _read(OUT_ROOT / "texture_prior_library_summary.json")
    usage = {}
    if delivered_arm != "baseline":
        for scene in scenes:
            params = _read(OUT_ROOT / delivered_arm / scene /
                           "appearance_params.json")
            usage[scene] = params.get("texture_prior_provenance") or {}
    use_proof = bool(usage) and all(
        (u.get("delivery_arm_usage_proof") or {}).get(
            "all_records_have_prior_id") is True for u in usage.values())
    prior_library = {
        "categories_count": lib_summary.get("categories_count"),
        "categories": lib_summary.get("categories") or {},
        "schema_recorded": bool(lib_summary.get("schema_recorded")),
        "fit_quality_correction_recorded": bool(
            lib_summary.get("fit_quality_correction_recorded")),
        "fit_quality_correction": lib_summary.get("fit_quality_correction"),
        "usage_proof_recorded": use_proof,
        "usage_proof": {"delivered_arm": delivered_arm, "scenes": usage},
        "provider": lib_summary.get("provider"),
        "license": lib_summary.get("license"),
        "holdout_threshold_max": lib_summary.get("holdout_threshold_max"),
        "passed_library": lib_summary.get("passed"),
    }
    audit = delivered.get("clean_render_audit") or {}
    total_scenes = len(scenes)
    summary = {
        "stage": "phase14_p2_texture_prior",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "delivered_arm": delivered_arm,
        "same_arm_rule_satisfied": bool(
            delivered and all(delivered.get(k) is not None for k in (
                "scene_dinov3", "material_delta_e_synth",
                "lighting_boundary_all_scenes_passed"))),
        "all_three_constraints_passed_same_arm": bool(same_arm_satisfying),
        "scene_dinov3": delivered.get("scene_dinov3"),
        "material_delta_e_synth": delivered.get("material_delta_e_synth"),
        "lighting_boundary_all_scenes_passed": bool(
            delivered.get("lighting_boundary_all_scenes_passed")),
        "lighting_scenes_passed": delivered.get("lighting_scenes_passed"),
        "lighting_total_scenes": total_scenes,
        "closed_coverage_fixed_denominator_percent": delivered.get(
            "closed_coverage_fixed_denominator_percent"),
        "texture_prior_library": prior_library,
        "clean_render_audit": audit,
        "rsi_parts_non_regression": {
            "parts_scenes_with_rsi": delivered.get("parts_scenes_with_rsi"),
            "coverage_percent": delivered.get(
                "closed_coverage_fixed_denominator_percent"),
            "baseline_coverage_percent": 47.82526895931419,
        },
        "attribution": attribution,
        "photometric_calibration": {
            "delivered_arm_calibrated": bool(
                (ARM_FLAGS.get(delivered_arm) or {}).get("calibrated")),
            "report_root": str(OUT_ROOT / delivered_arm),
            "method": ("per-scene exposure/ambient scalar light gain + per-geom "
                       "fitted texture colour update"),
            "model_calls": 0,
        },
        "calibration_strength_sweep": {
            "authority": "CP1-P2 p2s_design ruling 2026-12-27: one bounded "
                         "deterministic sweep, zero model calls; STOP if no "
                         "intersection point on the frontier",
            "arms": sweep_rows,
            "intersection_arm": (same_arm_satisfying[0][1]
                                 if same_arm_satisfying else None),
            "frontier_intersection_found": bool(same_arm_satisfying),
        },
        "model_calls": 0,
    }
    _write(OUT_ROOT / "texture_prior_summary.json", summary)
    print(f"WROTE {OUT_ROOT / 'texture_prior_summary.json'} "
          f"delivered={delivered_arm} "
          f"same_arm_all3={bool(same_arm_satisfying)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
