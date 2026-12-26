"""Phase 15 P4: bounded joint semantic-photometric delta-E floor probe.

One-shot, deterministic, zero-model-call probe over a frozen list of at most
``MAX_SWEEP_POINTS = 12`` joint configurations (per-scene photometric
calibration parameters and texture strength on top of the Phase 14 combo
arm).  Parameter sweep caps are frozen at P0: sweep points <= 12 and per-point
GPU minutes <= 10; after the probe no further tuning is allowed.

Decision tree (pre-registered in ``configs/gate_p15.yaml::F2``):

* ``pass`` — a same-arm point satisfies ΔE <= 20 AND Scene DINOv3 >= 0.65 AND
  lighting all scenes pass; F2 would pass.
* ``floor_established`` — otherwise the ΔE floor (~24.3) is finalized and the
  fifth ceiling is solidified; F2 is unmet honest.
* ``new_paradigm`` — the probe shows the floor is breakable only with a new
  paradigm; recorded in the Phase 16 recommendation and still judged unmet.

The joint objective ranks configurations for the per-scene Pareto-selected
point: ``J = dino - 0.01 * delta_e + 0.02 * 1[lighting_passed]`` (deterministic,
higher is better).
"""

from __future__ import annotations

import json
import statistics
from pathlib import Path
from typing import Any, Mapping, Sequence

MAX_SWEEP_POINTS = 12
PER_POINT_GPU_MINUTES_MAX = 10.0
DELTA_E_PASS_MAX = 20.0
DINOV3_PASS_MIN = 0.65

# Frozen at P0 (2026-12-26).  10 parameter points + 1 per-scene Pareto
# selection point + 1 Phase 14 delivered-arm reference point = 12 points.
SWEEP_CONFIGS: list[dict[str, Any]] = [
    {"id": "joint_base_repro", "iterations": 3, "strength": 1.0,
     "geom_gain_bounds": [0.35, 2.5], "light_gain_bounds": [0.5, 3.0]},
    {"id": "joint_it4", "iterations": 4, "strength": 1.0,
     "geom_gain_bounds": [0.35, 2.5], "light_gain_bounds": [0.5, 3.0]},
    {"id": "joint_it6", "iterations": 6, "strength": 1.0,
     "geom_gain_bounds": [0.35, 2.5], "light_gain_bounds": [0.5, 3.0]},
    {"id": "joint_geom_tight_it3", "iterations": 3, "strength": 1.0,
     "geom_gain_bounds": [0.55, 1.8], "light_gain_bounds": [0.5, 3.0]},
    {"id": "joint_geom_wide_it3", "iterations": 3, "strength": 1.0,
     "geom_gain_bounds": [0.25, 3.2], "light_gain_bounds": [0.5, 3.0]},
    {"id": "joint_light_tight_it3", "iterations": 3, "strength": 1.0,
     "geom_gain_bounds": [0.35, 2.5], "light_gain_bounds": [0.7, 2.2]},
    {"id": "joint_light_wide_it3", "iterations": 3, "strength": 1.0,
     "geom_gain_bounds": [0.35, 2.5], "light_gain_bounds": [0.4, 3.2]},
    {"id": "joint_bounds_tight_it2", "iterations": 2, "strength": 1.0,
     "geom_gain_bounds": [0.55, 1.8], "light_gain_bounds": [0.7, 2.2]},
    {"id": "joint_strength07_it3", "iterations": 3, "strength": 0.7,
     "geom_gain_bounds": [0.35, 2.5], "light_gain_bounds": [0.5, 3.0]},
    {"id": "joint_strength13_it3", "iterations": 3, "strength": 1.3,
     "geom_gain_bounds": [0.35, 2.5], "light_gain_bounds": [0.5, 3.0]},
]
PARETO_POINT_ID = "joint_pareto_selected"
P14_REFERENCE_POINT_ID = "p14_sweep_it3_ref"
ALL_POINT_IDS = ([c["id"] for c in SWEEP_CONFIGS] + [PARETO_POINT_ID,
                                                     P14_REFERENCE_POINT_ID])


def joint_objective(dino: float | None, delta_e: float | None,
                    lighting_passed: bool | None) -> float:
    """Deterministic joint semantic-photometric objective (higher better)."""
    if dino is None or delta_e is None:
        return float("-inf")
    score = float(dino) - 0.01 * float(delta_e)
    if lighting_passed is True:
        score += 0.02
    return float(score)


def constraint_count(dino: float | None, delta_e: float | None,
                     lighting_passed: bool | None) -> int:
    return int(
        bool(dino is not None and float(dino) >= DINOV3_PASS_MIN)
        + bool(delta_e is not None and float(delta_e) <= DELTA_E_PASS_MAX)
        + bool(lighting_passed is True))


def passes_three_constraints(dino: float | None, delta_e: float | None,
                             lighting_passed: bool | None) -> bool:
    return constraint_count(dino, delta_e, lighting_passed) == 3


def select_per_scene_pareto(per_point_scene_metrics: Mapping[
                                str, Mapping[str, Mapping[str, Any]]]
                            ) -> dict[str, Any]:
    """Pick, per scene, the point maximising the joint objective.

    ``per_point_scene_metrics[point_id][scene]`` must carry
    ``scene_dinov3``, ``delta_e_median`` and ``lighting_passed``.
    Ties break by constraint count, then point order in ``ALL_POINT_IDS``.
    """
    point_order = {pid: idx for idx, pid in enumerate(ALL_POINT_IDS)}
    scenes: set[str] = set()
    for rows in per_point_scene_metrics.values():
        scenes.update(rows)
    selection: dict[str, str] = {}
    detail: dict[str, Any] = {}
    for scene in sorted(scenes):
        candidates = []
        for pid, rows in per_point_scene_metrics.items():
            row = rows.get(scene) or {}
            dino = row.get("scene_dinov3")
            de = row.get("delta_e_median")
            light = row.get("lighting_passed")
            if dino is None or de is None:
                continue
            candidates.append((
                joint_objective(dino, de, light),
                constraint_count(dino, de, light),
                -point_order.get(pid, 999),
                pid))
        if not candidates:
            continue
        candidates.sort(reverse=True)
        best = candidates[0]
        selection[scene] = best[3]
        detail[scene] = {"selected_point": best[3],
                         "joint_objective": best[0],
                         "constraints_satisfied": best[1]}
    return {"selection": selection, "detail": detail}


def _copy_scene(src: Path, dst: Path) -> None:
    from p2s.scene.placement_refine import copy_run_hardlink

    copy_run_hardlink(src, dst)


def build_scene_point(scene: str, config: Mapping[str, Any], *,
                      combo_root: Path, out_run_dir: Path,
                      library: Mapping[str, Any], p2_root: Path,
                      scene_root: Path) -> dict[str, Any]:
    """Build one calibrated scene for one sweep configuration."""
    from p2s.appearance.photometric_calib import calibrate_scene
    from p2s.dsl.textures_v2 import apply_textures_v2

    _copy_scene(Path(combo_root) / scene, Path(out_run_dir))
    tex_report = apply_textures_v2(
        Path(out_run_dir) / "scene" / "scene.xml",
        appearance_params_path=Path(out_run_dir) / "appearance_params.json",
        prior_library=library,
        highfreq=True,
        use_prior_color=False,
        strength=float(config.get("strength", 1.0)))
    geom_bounds = tuple(float(v) for v in config.get(
        "geom_gain_bounds", [0.35, 2.5]))
    light_bounds = tuple(float(v) for v in config.get(
        "light_gain_bounds", [0.5, 3.0]))
    calib = calibrate_scene(
        out_run_dir,
        Path(p2_root) / scene / "runtime_input" / "cameras.json",
        Path(scene_root) / scene / "rgb",
        iterations=int(config.get("iterations", 3)),
        geom_gain_bounds=geom_bounds,
        light_gain_bounds=light_bounds)
    return {
        "config_id": config.get("id"),
        "scene": scene,
        "n_textures": (tex_report or {}).get("n_textures", 0),
        "initial_metrics": calib.get("initial_metrics"),
        "final_metrics": calib.get("final_metrics"),
        "cumulative_lighting_gain": calib.get("cumulative_lighting_gain"),
    }


def assert_sweep_caps(sweep_points_total: int,
                      per_point_gpu_minutes_max: float) -> dict[str, Any]:
    violations: list[str] = []
    if int(sweep_points_total) > MAX_SWEEP_POINTS:
        violations.append(
            f"sweep points {sweep_points_total} > cap {MAX_SWEEP_POINTS}")
    if float(per_point_gpu_minutes_max) > PER_POINT_GPU_MINUTES_MAX:
        violations.append(
            f"per-point GPU minutes {per_point_gpu_minutes_max} > cap "
            f"{PER_POINT_GPU_MINUTES_MAX}")
    return {"ok": not violations, "violations": violations,
            "sweep_points_cap": MAX_SWEEP_POINTS,
            "per_point_gpu_minutes_cap": PER_POINT_GPU_MINUTES_MAX}


def aggregate_point(scene_rows: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """Aggregate per-scene probe metrics for one sweep point."""
    rows = [scene_rows[s] for s in sorted(scene_rows)]
    dino_vals = [float(r["scene_dinov3"]) for r in rows
                 if r.get("scene_dinov3") is not None]
    de_vals = [float(r["delta_e_median"]) for r in rows
               if r.get("delta_e_median") is not None]
    lighting_passed = sum(1 for r in rows if r.get("lighting_passed") is True)
    lighting_all = bool(rows) and lighting_passed == len(rows)
    dino = float(statistics.mean(dino_vals)) if dino_vals else None
    de = float(statistics.median(de_vals)) if de_vals else None
    return {
        "scene_dinov3": dino,
        "material_delta_e_synth": de,
        "lighting_scenes_passed": lighting_passed,
        "lighting_total_scenes": len(rows),
        "lighting_boundary_all_scenes_passed": lighting_all,
        "joint_objective": joint_objective(dino, de, lighting_all),
        "constraints_satisfied": constraint_count(dino, de, lighting_all),
        "all_three_constraints_passed_same_arm": passes_three_constraints(
            dino, de, lighting_all),
    }
