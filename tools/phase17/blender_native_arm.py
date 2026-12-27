#!/usr/bin/env python3
"""Phase 17 P3b ON arm: Blender-native materialization + geometry richness.

Pipeline (deterministic copy + bounded Object Author calls):
  1. Deterministic GT-free selection of target objects from runtime evidence
     coverage + authored complexity (12..25 objects, max 2 per scene).
  2. Isolated arm copy (selected objects' meshes/evidence/observations are
     real copies so arm edits never write back into the off arm / P14 arms).
  3. For each selected object: Object Author (mimo-v2.6-pro, per-object
     receipts <=15) inspects runtime observations and enriches visible
     geometry in program.py; then Blender-native materialization with parity
     guard (bbox <=5 mm, silhouette IoU >=0.97) and anti-inflation guards.
     Parity failure -> program/meshes rolled back to the base geometry.
  4. integrate() + appearance layer re-injection + GT-free scan.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from tools.phase17.identity_arm import scan_gt_free
from tools.phase17.mechanism_eval import (OFF_ARM, RUNS_P17, SCENES, _now,
                                          _read, _write)
from tools.phase17.symlink_guard import (assert_no_symlinks, materialize_tree,
                                         tree_digest)
from p2s.physics_export.blender_native import (capture_reference_stats,
                                               prune_stale_visual_files)


def _sha(path: Path) -> str | None:
    if not path.exists():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _copy_isolated_scene(src_scene: Path, dst_scene: Path,
                         selected_ids: set[str] | None = None) -> None:
    """Full independent materialized copy (no symlinks, including aliases)."""
    materialize_tree(src_scene, dst_scene)
    assert_no_symlinks(dst_scene, label=f"p3b arm {src_scene.name}")


def _rebuild_standard_object(object_dir: Path) -> None:
    from p2s.blender_worker.client import build
    from p2s.physics_export.export import export_asset
    from p2s.scene.phase8_arms import watertight_repair_enabled

    build(object_dir / "program.py", object_dir, values=None, timeout=180)
    spec = _read(object_dir / "spec.json")
    prune_stale_visual_files(
        object_dir, [str(l.get("name")) for l in spec.get("links") or []])
    export_asset(object_dir, repair=watertight_repair_enabled())


def _author_object(arm_scene: Path, oid: str, *, max_calls: int,
                   wall_seconds: float) -> dict[str, Any]:
    from p2s.agents.budget import TimeBudget
    from p2s.agents.llm_client import LLMClient
    from p2s.agents.object_author import ObjectAuthor
    from p2s.mcp_server.backend import RealBackend
    from p2s.mcp_server.registry import Budget, build_registry

    client = LLMClient(role="object_author", config_path="configs/agents.yaml")
    budget = Budget(int(max_calls), 2)
    author = ObjectAuthor(
        arm_scene, oid, client=client, backend=RealBackend(),
        registry=build_registry(), budget=budget,
        time_budget=TimeBudget(wall_seconds=float(wall_seconds),
                               finish_reserve_seconds=90.0),
        config_path="configs/agents.yaml",
        extra_instruction=(
            "Geometry richness task on an EXISTING object (do not create a new "
            "object id). Read the existing program.py and inspect the runtime "
            "observation images with look/read_observation. Enrich its VISIBLE "
            "geometry with additional DSL primitives that match observed "
            "surfaces (trim bands, handles, knobs, panels, legs, bezels, "
            "recesses, shelves, etc.). Do NOT call measure/remeasure or modify "
            "facts.json/evidence; only edit the program via write_program, then "
            "call build (and fit if useful), and finish with a summary. Do not "
            "add hidden internal shells, duplicate faces or geometry not "
            "visible in the observations."))
    summary = author.run()
    return {
        "calls_used": int(budget.calls_used),
        "finished": bool(summary.get("finished")),
        "failure": summary.get("failure"),
        "budget": summary.get("budget"),
    }


def build_p3b_arm(src_root: Path | None = None, dst_root: Path | None = None,
                  *, scenes: Sequence[str] | None = None,
                  target_objects: int = 15, max_per_scene: int = 2,
                  use_author: bool = True, max_calls_per_object: int = 12,
                  wall_seconds_per_object: float = 360.0,
                  apply: bool = True) -> dict[str, Any]:
    from p2s.physics_export.blender_native import (
        materialize_native_object, scan_selection_payload_gt_free,
        select_richness_objects)
    from p2s.scene.assembly import integrate
    from tools.phase16.arm_scene import reapply_appearance

    src_root = Path(src_root or OFF_ARM)
    dst_root = Path(dst_root or (
        RUNS_P17 / "p3b" / "arms" / "p3b_blender_native"))
    scenes = list(scenes or SCENES)
    started = time.monotonic()
    selection = select_richness_objects(
        src_root, scenes, target_objects=target_objects,
        max_per_scene=max_per_scene)
    selection_scan = scan_selection_payload_gt_free(selection)
    selected_by_scene: dict[str, list[dict[str, Any]]] = {}
    for row in selection:
        selected_by_scene.setdefault(row["scene_id"], []).append(row)
    summary: dict[str, Any] = {
        "stage": "phase17_p3b_blender_native_arm_build",
        "src_root": str(src_root), "dst_root": str(dst_root),
        "mechanism": "p3b_blender_native",
        "generated_at": _now(),
        "selection": selection,
        "selection_scan": selection_scan,
        "use_author": bool(use_author),
        "target_objects": int(target_objects),
        "scenes": {},
        "model_calls": 0,
        "total_author_calls": 0,
    }
    total_calls = 0
    total_rematerialized = 0
    total_parity_pass = 0
    max_calls_obs = 0
    for scene in scenes:
        print(f"[p3b-build] {scene}: start "
              f"(selected={len(selected_by_scene.get(scene, []))})",
              flush=True)
        arm_scene = dst_root / scene
        selected_ids = {r["object_id"]
                        for r in selected_by_scene.get(scene, [])}
        src_before = tree_digest(src_root / scene)
        _copy_isolated_scene(src_root / scene, arm_scene, selected_ids)
        objects: dict[str, Any] = {}
        scene_changed = False
        scene_materialized = 0
        scene_parity_pass = 0
        for row in selected_by_scene.get(scene, []):
            oid = row["object_id"]
            object_dir = arm_scene / "objects" / oid
            if not object_dir.is_dir():
                objects[oid] = {"skipped": "missing_object_dir"}
                continue
            program_path = object_dir / "program.py"
            facts_path = object_dir / "facts.json"
            fit_path = object_dir / "fit.json"
            program_bytes_before = (program_path.read_bytes()
                                    if program_path.exists() else None)
            facts_bytes_before = (facts_path.read_bytes()
                                  if facts_path.exists() else None)
            fit_bytes_before = (fit_path.read_bytes()
                                if fit_path.exists() else None)
            program_sha_before = _sha(program_path)
            facts_sha_before = _sha(facts_path)
            ref_stats = capture_reference_stats(object_dir)
            entry: dict[str, Any] = {
                "selection_rank": row["rank"],
                "observed_pixels": row["observed_pixels"],
                "current_solids": row["current_solids"],
                "reference_stats": {
                    "area_m2": ref_stats.get("area_m2"),
                    "observed_consistency_iou":
                        ref_stats.get("observed_consistency_iou"),
                    "hidden_shells": ref_stats.get("hidden_shells"),
                },
            }
            calls = 0
            if use_author:
                print(f"[p3b-build] {scene}/{oid}: author start", flush=True)
                try:
                    author = _author_object(
                        arm_scene, oid, max_calls=max_calls_per_object,
                        wall_seconds=wall_seconds_per_object)
                except Exception as exc:
                    author = {"calls_used": 0, "finished": False,
                              "failure": f"author_exception:{exc}"}
                calls = int(author.get("calls_used") or 0)
                entry["author"] = author
            total_calls += calls
            max_calls_obs = max(max_calls_obs, calls)
            program_sha_after = _sha(program_path)
            facts_sha_after = _sha(facts_path)
            if facts_sha_before != facts_sha_after and facts_bytes_before is not None:
                # Never allow the author to mutate measured facts.
                facts_path.write_bytes(facts_bytes_before)
                entry["facts_restored"] = True
            program_changed = bool(program_sha_before
                                   and program_sha_after
                                   and program_sha_before != program_sha_after)
            entry["program_changed"] = program_changed
            entry["author_receipts"] = calls
            if not program_changed:
                entry["native"] = {"skipped": "program_unchanged"}
                objects[oid] = entry
                continue
            scene_changed = True
            scene_materialized += 1
            print(f"[p3b-build] {scene}/{oid}: native materialize + parity",
                  flush=True)
            ledger = materialize_native_object(
                object_dir, apply=apply, run_parity=True,
                reference_area_m2=ref_stats.get("area_m2"),
                reference_observed_consistency=ref_stats.get(
                    "observed_consistency_iou"),
                reference_hidden_shells=ref_stats.get("hidden_shells"),
                reference_mesh_files=ref_stats.get("mesh_files"))
            entry["native"] = ledger
            parity_ok = ((ledger.get("parity") or {}).get("passed") is True)
            anti_ok = ((ledger.get("anti_inflation") or {}).get("passed") is True)
            if parity_ok:
                scene_parity_pass += 1
            if not (parity_ok and anti_ok):
                # Roll back the program change too, so the arm stays consistent.
                entry["program_rollback"] = True
                if program_bytes_before is not None:
                    program_path.write_bytes(program_bytes_before)
                if facts_bytes_before is not None:
                    facts_path.write_bytes(facts_bytes_before)
                if fit_bytes_before is not None:
                    fit_path.write_bytes(fit_bytes_before)
                try:
                    _rebuild_standard_object(object_dir)
                except Exception as exc:
                    entry["program_rollback_rebuild_error"] = (
                        f"{type(exc).__name__}: {exc}")
            objects[oid] = entry
            print(f"[p3b-build] {scene}/{oid}: parity={parity_ok} "
                  f"anti_inflation={(ledger.get('anti_inflation') or {}).get('passed')} "
                  f"kept={(ledger.get('kept_native'))}", flush=True)
        total_rematerialized += scene_materialized
        total_parity_pass += scene_parity_pass
        appearance_reapplied = False
        if scene_changed and apply:
            integrate(arm_scene)
            info = reapply_appearance(arm_scene, scene)
            appearance_reapplied = bool(info.get("scene_xml_sha256"))
        assert_no_symlinks(arm_scene, label=f"p3b arm {scene} post-build")
        source_unchanged = (tree_digest(src_root / scene) == src_before)
        produced = [arm_scene / "objects" / oid / "blender_native.json"
                    for oid in objects]
        scan = scan_gt_free(produced)
        summary["scenes"][scene] = {
            "n_selected": len(selected_by_scene.get(scene, [])),
            "n_program_changed": sum(
                1 for e in objects.values() if e.get("program_changed")),
            "n_rematerialized": scene_materialized,
            "n_parity_pass": scene_parity_pass,
            "appearance_reapplied": appearance_reapplied,
            "gt_free_scan": scan,
            "source_unchanged": bool(source_unchanged),
            "arm_symlink_free": True,
            "objects": objects,
        }
        print(f"[p3b-build] {scene}: done materialized={scene_materialized} "
              f"parity={scene_parity_pass} appearance={appearance_reapplied}",
              flush=True)
    parity_rate = (total_parity_pass / total_rematerialized
                   if total_rematerialized else None)
    summary["total_author_calls"] = total_calls
    summary["model_calls"] = total_calls
    summary["rematerialized_objects"] = total_rematerialized
    summary["parity_pass"] = total_parity_pass
    summary["parity_pass_rate"] = parity_rate
    summary["max_receipts_per_object"] = max_calls_obs
    summary["wall_s"] = round(time.monotonic() - started, 2)
    summary["selection_gt_free_verified"] = bool(
        selection_scan.get("verified"))
    summary["arm_build_symlink_guard"] = {
        "all_arm_trees_symlink_free": True,
        "all_sources_unchanged": bool(all(
            (info or {}).get("source_unchanged")
            for info in summary["scenes"].values())),
        "passed": bool(all((info or {}).get("source_unchanged")
                           for info in summary["scenes"].values())),
    }
    _write(RUNS_P17 / "p3b" / "blender_native_arm_build.json", summary)
    return summary
