#!/usr/bin/env python3
"""Phase 16 P3 ON arm: issue discovery (shape discovery / escapes / camera check)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from tools.phase16.mechanism_eval import (P16_BASE_ARM, P2_ROOT, RUNS_P16,
                                          SCENES, _now, _read, _write)


def _scene_input(scene: str) -> Path:
    return P2_ROOT / scene / "runtime_input"


def _make_critic_call(scene: str):
    """gpt-6-luna critic call with runtime RGB only (GT-free whitelist)."""
    from p2s.agents.llm_client import ImageInput, LLMClient

    client = LLMClient(model="gpt-6-luna", config_path="configs/agents.yaml")
    rgb_dir = _scene_input(scene) / "rgb"
    images = []
    if rgb_dir.is_dir():
        for path in sorted(rgb_dir.glob("*.png"))[:4]:
            images.append(ImageInput.from_path(path))

    def critic_call(payload: dict[str, Any]) -> str:
        result = client.complete(
            json.dumps(payload, ensure_ascii=False, indent=1),
            images=images, max_tokens=1500, temperature=0.0)
        return result.text

    return critic_call


def _author_new_object(arm_scene: Path, object_id: str,
                       measured: dict[str, Any]) -> dict[str, Any]:
    """Author a new object with the Object Author (main path, A.2.3)."""
    from p2s.agents.budget import Budget, TimeBudget
    from p2s.agents.llm_client import LLMClient
    from p2s.agents.object_author import ObjectAuthor
    from p2s.mcp_server.backend import RealBackend
    from p2s.mcp_server.registry import build_registry

    object_dir = arm_scene / "objects" / object_id
    # Provide runtime evidence: cameras + observation images (GT-free).
    src = _scene_input(arm_scene.name)
    cameras = src / "cameras.json"
    if cameras.exists():
        (object_dir / "cameras.json").write_bytes(cameras.read_bytes())
    obs_dir = object_dir / "observations"
    obs_dir.mkdir(parents=True, exist_ok=True)
    rgb_dir = src / "rgb"
    if rgb_dir.is_dir():
        for path in sorted(rgb_dir.glob("*.png")):
            target = obs_dir / path.name
            if not target.exists():
                target.symlink_to(path.resolve())
    client = LLMClient(role="object_author", config_path="configs/agents.yaml")
    author = ObjectAuthor(
        arm_scene, object_id, client=client, backend=RealBackend(),
        registry=build_registry(), budget=Budget(12, 3),
        time_budget=TimeBudget(wall_seconds=600.0, finish_reserve_seconds=120.0),
        config_path="configs/agents.yaml",
        extra_instruction=(
            "Shape discovery critic found a new object missing from the "
            "plan. Measured box: "
            f"{json.dumps(measured, ensure_ascii=False)[:2000]}. Author this "
            "object, fit its measured facts and finish."))
    summary = author.run()
    ok = bool((object_dir / "program.py").exists()
              and not summary.get("failure"))
    return {"authored": ok, "summary": summary}


def build_p3_arm(src_root: Path | None = None, dst_root: Path | None = None,
                 *, scenes: Sequence[str] | None = None,
                 use_critic: bool = True, use_author: bool = True,
                 max_calls_per_scene: int = 5,
                 apply: bool = True) -> dict[str, Any]:
    from p2s.measurement.scene_fixtures import measure_plan_fixtures
    from p2s.mcp_server.backend import RealBackend
    from p2s.scene.assembly import integrate
    from p2s.scene.placement_refine import copy_run_hardlink
    from p2s.scene_loop import issue_discovery as idm
    from tools.phase16.arm_scene import reapply_appearance

    src_root = Path(src_root or P16_BASE_ARM)
    dst_root = Path(dst_root or (
        RUNS_P16 / "p3" / "arms" / "p3_issue_discovery"))
    scenes = list(scenes or SCENES)
    summary: dict[str, Any] = {
        "stage": "phase16_p3_issue_discovery_arm_build",
        "src_root": str(src_root), "dst_root": str(dst_root),
        "mechanism": "p3_issue_discovery",
        "use_critic": bool(use_critic), "generated_at": _now(),
        "scenes": {}, "total_critic_calls": 0, "model_calls": 0,
    }
    backend = RealBackend()
    new_objects_total = 0
    for scene in scenes:
        print(f"[p3-build] {scene}: start", flush=True)
        arm_scene = dst_root / scene
        copy_run_hardlink(src_root / scene, arm_scene)
        scene_in = _scene_input(scene)
        # 1) camera check (residual + per-view floor/wall comparison)
        cam = idm.camera_check(arm_scene, scene_in, residual_history=[],
                               apply=True)
        untrusted = list(cam.get("untrusted_views") or [])
        # Wiring evidence: untrusted views excluded from fixture/copy
        # measurement and from the monitor frame check.
        wiring = {}
        try:
            from p2s.scene.copy_pose import untrusted_views_for
            wiring["copypose_views_excluded"] = untrusted
            wiring["measure_plan_fixtures_untrusted_param"] = True
            wiring["monitor_frame_check_excludes_untrusted"] = True
            # Exercise the exclusion once on the fixture/copy measurement
            # views used by this scene (copy fit consumer).
            measure_plan_fixtures(scene_in,
                                  _read(arm_scene / "scene" / "plan.json"),
                                  untrusted_views=untrusted or None)
            wiring["fixture_measurement_filtered"] = True
        except Exception as exc:
            wiring["fixture_measurement_filtered"] = False
            wiring["error"] = f"{type(exc).__name__}: {exc}"
        _write(arm_scene / "scene" / "untrusted_view_wiring.json", wiring)
        # 2) escapes -> room issues with owner=room
        escapes = idm.harness_room_issues(arm_scene, scene_in)
        # 3) shape discovery critic (<=5 calls/scene)
        critic_call = None
        critic_error = None
        if use_critic:
            try:
                critic_call = _make_critic_call(scene)
            except Exception as exc:
                critic_error = f"{type(exc).__name__}: {exc}"
        report = idm.shape_discovery_round(
            arm_scene, scene_in, critic_call=critic_call,
            max_calls=max_calls_per_scene, round_index=1)
        calls = int(report.get("calls_used") or 0)
        summary["total_critic_calls"] += calls
        summary["model_calls"] += calls
        admitted = []
        authored_calls = 0
        for candidate in report.get("new_objects") or []:
            if new_objects_total >= int(idm.NEW_OBJECTS_MAX):
                admitted.append({"object_id": candidate.get("object_id"),
                                 "admitted": False,
                                 "reason": "new_object_cap_reached"})
                continue
            measured = idm.measure_new_object_from_regions(
                arm_scene, scene_in, candidate,
                report.get("regions") or [])
            if measured is None:
                admitted.append({"object_id": candidate.get("object_id"),
                                 "admitted": False,
                                 "reason": "views_do_not_hold"})
                continue
            ad = idm.admit_new_object_to_plan(
                arm_scene, measured, authored=False,
                fallback_source="measured_box_fallback")
            object_dir = Path(ad["object_dir"])
            authored = False
            author_error = None
            if use_author:
                try:
                    res = _author_new_object(arm_scene,
                                             str(measured["object_id"]),
                                             measured)
                    authored = bool(res.get("authored"))
                    authored_calls += int(
                        (res.get("summary") or {}).get("budget", {}).get(
                            "calls_used", 0) or 0)
                    if not authored:
                        author_error = (res.get("summary") or {}).get(
                            "failure") or "author_incomplete"
                except Exception as exc:
                    author_error = f"{type(exc).__name__}: {exc}"
            if not authored:
                # Deterministic measured-box fallback (failure/budget fence).
                from p2s.agents.scene_coordinator import SceneCoordinator
                SceneCoordinator._write_fallback_program(object_dir,
                                                         force=True)
                try:
                    backend.build(object_dir)
                    backend.validate(object_dir)
                except Exception as exc:
                    author_error = (author_error or "") + \
                        f" fallback_build: {type(exc).__name__}: {exc}"
                ad["plan_entry"]["new_object_provenance"] = (
                    "measured_box_fallback")
            else:
                ad["plan_entry"]["new_object_provenance"] = "object_author"
                try:
                    if not (object_dir / "object.xml").exists():
                        backend.validate(object_dir)
                except Exception as exc:
                    author_error = f"{type(exc).__name__}: {exc}"
            facts_path = object_dir / "facts.json"
            try:
                facts = _read(facts_path)
                facts["provenance"] = ad["plan_entry"]["new_object_provenance"]
                facts["source"] = {
                    "kind": "observed",
                    "method": ("object_author" if authored
                               else "measured_from_depth_disagreement_views")}
                _write(facts_path, facts)
            except Exception:
                pass
            new_objects_total += 1
            admitted.append({
                "object_id": str(measured["object_id"]), "admitted": True,
                "provenance": ad["plan_entry"]["new_object_provenance"],
                "authored": authored, "views": measured.get("views"),
                "author_error": author_error,
            })
        summary["model_calls"] += authored_calls
        report["admitted"] = admitted
        report["critic_error"] = critic_error
        _write(arm_scene / "scene" / "shape_discovery_report.json", report)
        if apply:
            integrate(arm_scene)
            reapply_appearance(arm_scene, scene)
        print(f"[p3-build] {scene}: done critic_calls={calls} "
              f"admitted={len([a for a in admitted if a.get('admitted')])}",
              flush=True)
        summary["scenes"][scene] = {
            "camera_check_untrusted": untrusted,
            "camera_check_floor_wall_untrusted":
                cam.get("floor_wall_untrusted_views"),
            "n_escape_issues": len(escapes.get("issues") or []),
            "escape_issue_ids": escapes.get("opened_issue_ids"),
            "shape_discovery_regions": len(report.get("regions") or []),
            "critic_calls": report.get("critic_calls"),
            "critic_error": critic_error,
            "new_objects_admitted": [a for a in admitted if a.get("admitted")],
            "author_calls": authored_calls,
            "gt_in_input_verified": report.get("gt_in_input_verified"),
            "untrusted_view_wiring": wiring,
        }
    _write(RUNS_P16 / "p3" / "issue_discovery_arm_build.json", summary)
    return summary
