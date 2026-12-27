#!/usr/bin/env python3
"""Phase 17 P2a ON arm: scene-twin render-compare local pose refinement."""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from tools.phase17.identity_arm import scan_gt_free
from tools.phase17.symlink_guard import (assert_no_symlinks, tree_digest)
from tools.phase17.mechanism_eval import (OFF_ARM, RUNS_P17, SCENES, _now,
                                          _read, _write)


def build_p2a_arm(src_root: Path | None = None, dst_root: Path | None = None,
                  *, scenes: Sequence[str] | None = None,
                  max_seconds: float = 30.0,
                  max_objects_per_scene: int | None = None,
                  apply: bool = True) -> dict[str, Any]:
    from p2s.scene.global_pose_local import local_pose_refine_object
    from p2s.scene.placement_refine import copy_run_hardlink
    from tools.phase16.arm_scene import update_scene_object_poses

    src_root = Path(src_root or OFF_ARM)
    dst_root = Path(dst_root or (RUNS_P17 / "p2a" / "arms" / "p2a_local_pose"))
    scenes = list(scenes or SCENES)
    summary: dict[str, Any] = {
        "stage": "phase17_p2a_local_pose_arm_build",
        "src_root": str(src_root), "dst_root": str(dst_root),
        "mechanism": "p2a_local_pose",
        "bounds": {"translation_m": 0.2, "rotation_deg": 20.0},
        "max_rounds": 3,
        "max_seconds": float(max_seconds),
        "generated_at": _now(), "scenes": {}, "model_calls": 0,
    }
    for scene in scenes:
        started = time.monotonic()
        print(f"[p2a-build] {scene}: start", flush=True)
        arm_scene = dst_root / scene
        src_before = tree_digest(src_root / scene)
        copy_run_hardlink(src_root / scene, arm_scene)
        assert_no_symlinks(arm_scene, label=f"p2a arm {scene}")
        plan = _read(arm_scene / "scene" / "plan.json")
        object_ids = [str(e.get("object_id"))
                      for e in plan.get("objects") or []]
        if max_objects_per_scene:
            object_ids = object_ids[:int(max_objects_per_scene)]
        objects: dict[str, Any] = {}
        n_accepted = 0
        n_skipped = 0
        max_delta = 0.0
        max_rot = 0.0
        for oid in object_ids:
            object_dir = arm_scene / "objects" / oid
            if not object_dir.is_dir():
                continue
            ledger = local_pose_refine_object(
                object_dir, max_rounds=3, trans_bound_m=0.2,
                rot_bound_deg=20.0, apply=apply)
            objects[oid] = ledger
            if ledger.get("accepted"):
                n_accepted += 1
                max_delta = max(max_delta, float(
                    ledger.get("translation_delta_m") or 0.0))
                max_rot = max(max_rot, float(
                    ledger.get("rotation_delta_deg") or 0.0))
            if ledger.get("skipped"):
                n_skipped += 1
            print(f"[p2a-build] {scene}/{oid}: accepted="
                  f"{ledger.get('accepted')} "
                  f"skip={ledger.get('skipped')} "
                  f"d={ledger.get('translation_delta_m')} "
                  f"r={ledger.get('rotation_delta_deg')}", flush=True)
        pose_update = None
        if apply:
            pose_update = update_scene_object_poses(arm_scene)
        assert_no_symlinks(arm_scene, label=f"p2a arm {scene} post-build")
        source_unchanged = (tree_digest(src_root / scene) == src_before)
        produced = [arm_scene / "objects" / oid / "local_pose_refine.json"
                    for oid in object_ids]
        scan = scan_gt_free(produced)
        summary["scenes"][scene] = {
            "n_objects": len(objects),
            "n_accepted": n_accepted,
            "n_skipped": n_skipped,
            "max_translation_delta_m": max_delta,
            "max_rotation_delta_deg": max_rot,
            "scene_objects_updated": (pose_update or {}).get("updated_bodies"),
            "wall_s": round(time.monotonic() - started, 2),
            "gt_free_scan": scan,
            "source_unchanged": bool(source_unchanged),
            "arm_symlink_free": True,
            "objects": objects,
        }
    summary["gt_free_verified"] = all(
        (s.get("gt_free_scan") or {}).get("verified")
        for s in summary["scenes"].values())
    summary["arm_build_symlink_guard"] = {
        "all_arm_trees_symlink_free": True,
        "all_sources_unchanged": bool(all(
            (info or {}).get("source_unchanged")
            for info in summary["scenes"].values())),
        "passed": bool(all((info or {}).get("source_unchanged")
                           for info in summary["scenes"].values())),
    }
    _write(RUNS_P17 / "p2a" / "local_pose_arm_build.json", summary)
    return summary
