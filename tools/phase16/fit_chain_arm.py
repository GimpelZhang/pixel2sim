#!/usr/bin/env python3
"""Phase 16 P2 ON arm: fit chain completion (repair refit + overrides)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from tools.phase16.mechanism_eval import (P16_BASE_ARM, RUNS_P16, SCENES,
                                          _now, _read, _write)


def build_p2_arm(src_root: Path | None = None, dst_root: Path | None = None,
                 *, scenes: Sequence[str] | None = None,
                 max_seconds: float = 30.0,
                 max_objects_per_scene: int | None = None,
                 apply: bool = True) -> dict[str, Any]:
    from p2s.agents.fit_chain import harness_repair_round_refit
    from p2s.mcp_server.backend import RealBackend
    from p2s.scene.assembly import integrate
    from p2s.scene.fitted_facts import program_sha256, read_fitted_facts
    from p2s.scene.placement_refine import copy_run_hardlink
    from tools.phase16.arm_scene import reapply_appearance

    src_root = Path(src_root or P16_BASE_ARM)
    dst_root = Path(dst_root or (RUNS_P16 / "p2" / "arms" / "p2_fit_chain"))
    scenes = list(scenes or SCENES)
    summary: dict[str, Any] = {
        "stage": "phase16_p2_fit_chain_arm_build",
        "src_root": str(src_root), "dst_root": str(dst_root),
        "mechanism": "p2_fit_chain",
        "flags": {"per_repair_round_harness_refit": True,
                  "fitted_facts_override_next_build": True,
                  "search_range_widening": True,
                  "admission_hinge_in_cem_objective": True},
        "generated_at": _now(), "scenes": {}, "model_calls": 0,
    }
    backend = RealBackend()
    for scene in scenes:
        arm_scene = dst_root / scene
        copy_run_hardlink(src_root / scene, arm_scene)
        plan = _read(arm_scene / "scene" / "plan.json")
        object_ids = [str(e.get("object_id"))
                      for e in plan.get("objects") or []]
        if max_objects_per_scene:
            object_ids = object_ids[:int(max_objects_per_scene)]
        before_sha = {
            oid: program_sha256(arm_scene / "objects" / oid)
            for oid in object_ids}
        print(f"[p2-build] {scene}: refit {len(object_ids)} objects",
              flush=True)
        ledger = harness_repair_round_refit(
            arm_scene, plan, 1, backend=backend,
            max_seconds=max_seconds, objects=object_ids,
            enable_fitted_facts=True, enable_widening=True,
            enable_hinge=True, enable_camera=False, apply=apply)
        print(f"[p2-build] {scene}: refit done "
              f"{ledger.get('n_objects')} objects", flush=True)
        after_sha = {
            oid: program_sha256(arm_scene / "objects" / oid)
            for oid in object_ids}
        unchanged = all(before_sha.get(oid) == after_sha.get(oid)
                        for oid in object_ids)
        parity_pass = 0
        parity_reject = 0
        build_failed = 0
        fitted_written = 0
        admitted = 0
        widening_applied = 0
        for oid in object_ids:
            entry = (ledger.get("objects") or {}).get(oid) or {}
            if entry.get("fitted_facts_written"):
                fitted_written += 1
            if entry.get("admitted"):
                admitted += 1
            build = entry.get("build") or {}
            if build.get("applied") is True:
                parity_pass += 1
            elif build.get("reason") == "parity_failed":
                parity_reject += 1
            elif build.get("reason") == "build_failed":
                build_failed += 1
            fit_doc = _read(arm_scene / "objects" / oid / "fit.json")
            if (fit_doc.get("search_widening") or {}).get("applied"):
                widening_applied += 1
                # widening must be recorded in the fitted facts too
                rec = read_fitted_facts(arm_scene / "objects" / oid)
                if rec and rec.get("widening", {}).get("applied") is not True:
                    rec["widening"] = fit_doc.get("search_widening") or {
                        "applied": False, "constants": []}
                    _write(arm_scene / "objects" / oid / "fitted_facts.json",
                           rec)
        if apply:
            integrate(arm_scene)
            reapply_info = reapply_appearance(arm_scene, scene)
        summary["scenes"][scene] = {
            "n_objects": len(object_ids),
            "n_admitted": admitted,
            "program_sha256_unchanged": unchanged,
            "fitted_facts_written": fitted_written,
            "materialized_parity_pass": parity_pass,
            "materialized_parity_rejected": parity_reject,
            "build_failed": build_failed,
            "widening_applied_objects": widening_applied,
            "refit_ledger": str(arm_scene / "scene"
                                / "repair_round_refit_ledger.json"),
            "appearance_reapplied": bool(reapply_info.get("scene_xml_sha256")),
        }
    _write(RUNS_P16 / "p2" / "fit_chain_arm_build.json", summary)
    return summary
