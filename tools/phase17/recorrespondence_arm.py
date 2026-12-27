#!/usr/bin/env python3
"""Phase 17 P2b ON arm: observed-mask re-correspondence / relocalization."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from tools.phase17.identity_arm import scan_gt_free
from tools.phase17.symlink_guard import (assert_no_symlinks, tree_digest)
from tools.phase17.mechanism_eval import (OFF_ARM, RUNS_P17, SCENES, _now,
                                          _read, _write)


def build_p2b_arm(src_root: Path | None = None, dst_root: Path | None = None,
                  *, scenes: Sequence[str] | None = None,
                  apply: bool = True) -> dict[str, Any]:
    from p2s.scene.placement_refine import copy_run_hardlink
    from p2s.scene.recorrespondence import recorrespond_scene
    from tools.phase16.arm_scene import update_scene_object_poses

    src_root = Path(src_root or OFF_ARM)
    dst_root = Path(dst_root or (
        RUNS_P17 / "p2b" / "arms" / "p2b_recorrespondence"))
    scenes = list(scenes or SCENES)
    summary: dict[str, Any] = {
        "stage": "phase17_p2b_recorrespondence_arm_build",
        "src_root": str(src_root), "dst_root": str(dst_root),
        "mechanism": "p2b_recorrespondence",
        "generated_at": _now(), "scenes": {}, "model_calls": 0,
    }
    for scene in scenes:
        print(f"[p2b-build] {scene}: start", flush=True)
        arm_scene = dst_root / scene
        src_before = tree_digest(src_root / scene)
        copy_run_hardlink(src_root / scene, arm_scene)
        assert_no_symlinks(arm_scene, label=f"p2b arm {scene}")
        payload = recorrespond_scene(arm_scene, apply=apply)
        pose_update = None
        if apply:
            pose_update = update_scene_object_poses(arm_scene)
        assert_no_symlinks(arm_scene, label=f"p2b arm {scene} post-build")
        source_unchanged = (tree_digest(src_root / scene) == src_before)
        scan = scan_gt_free([arm_scene / "scene" / "recorrespondence.json"])
        summary["scenes"][scene] = {
            "n_candidates": payload["n_candidates"],
            "n_instances": payload["n_instances"],
            "n_rebound": payload["n_rebound"],
            "n_kept": payload["n_kept"],
            "n_untrusted": payload["n_untrusted"],
            "anti_trust_drop": payload["anti_trust_drop"],
            "scene_objects_updated": (pose_update or {}).get("updated_bodies"),
            "gt_free_scan": scan,
            "source_unchanged": bool(source_unchanged),
            "arm_symlink_free": True,
            "decisions": payload["decisions"],
            "migration_matrix": payload["migration_matrix"],
            "rows": payload["rows"],
        }
        print(f"[p2b-build] {scene}: rebound={payload['n_rebound']} "
              f"kept={payload['n_kept']} untrusted={payload['n_untrusted']} "
              f"trust_drop_ok={payload['anti_trust_drop']['passed']}",
              flush=True)
    summary["gt_free_verified"] = all(
        (s.get("gt_free_scan") or {}).get("verified")
        for s in summary["scenes"].values())
    summary["trust_drop_ok"] = all(
        (s.get("anti_trust_drop") or {}).get("passed")
        for s in summary["scenes"].values())
    summary["arm_build_symlink_guard"] = {
        "all_arm_trees_symlink_free": True,
        "all_sources_unchanged": bool(all(
            (info or {}).get("source_unchanged")
            for info in summary["scenes"].values())),
        "passed": bool(all((info or {}).get("source_unchanged")
                           for info in summary["scenes"].values())),
    }
    _write(RUNS_P17 / "p2b" / "recorrespondence_arm_build.json", summary)
    return summary
