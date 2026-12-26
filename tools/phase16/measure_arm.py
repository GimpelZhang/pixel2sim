#!/usr/bin/env python3
"""Phase 16 P4 ON arm: measurement modes (horizontal top + repeated kind)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Sequence

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from tools.phase16.mechanism_eval import (P16_BASE_ARM, RUNS_P16, SCENES,
                                          _now, _read, _write)

HORIZONTAL_TOP_KEYWORDS = (
    "counter", "island", "cabinet", "table", "sink", "cooktop", "stovetop",
    "range", "oven", "refrigerator", "dishwasher", "microwave", "desk",
    "dresser", "shelf", "bench",
)
MAX_HORIZONTAL_TOP_SHIFT_M = 0.5


def _select_horizontal_top(entry: dict[str, Any], object_dir: Path,
                           result: dict[str, Any]) -> bool:
    if int(result.get("n_views") or 0) < 1:
        return False
    text = f"{entry.get('category') or ''} {entry.get('object_id') or ''}".lower()
    return any(keyword in text for keyword in HORIZONTAL_TOP_KEYWORDS)


def build_p4_arm(src_root: Path | None = None, dst_root: Path | None = None,
                 *, scenes: Sequence[str] | None = None,
                 apply: bool = True) -> dict[str, Any]:
    from p2s.measurement.measure_modes import (
        apply_horizontal_top_to_object, inventory_repeated_kind,
        measure_horizontal_top, normalize_plan_modes,
        validate_measure_mode_declaration)
    from p2s.scene.placement_refine import copy_run_hardlink
    from tools.phase16.arm_scene import update_scene_object_poses

    src_root = Path(src_root or P16_BASE_ARM)
    dst_root = Path(dst_root or (
        RUNS_P16 / "p4" / "arms" / "p4_measurement_modes"))
    scenes = list(scenes or SCENES)
    summary: dict[str, Any] = {
        "stage": "phase16_p4_measurement_modes_arm_build",
        "src_root": str(src_root), "dst_root": str(dst_root),
        "mechanism": "p4_measurement_modes",
        "measure_mode_enum": ["object", "horizontal_top", "repeated_kind"],
        "generated_at": _now(), "scenes": {}, "model_calls": 0,
    }
    for scene in scenes:
        print(f"[p4-build] {scene}: start", flush=True)
        arm_scene = dst_root / scene
        copy_run_hardlink(src_root / scene, arm_scene)
        plan_path = arm_scene / "scene" / "plan.json"
        plan = _read(plan_path)
        mode_report = normalize_plan_modes(plan)
        # Repeated-kind inventory across the plan's copies (all views/facts).
        copies = []
        for entry in plan.get("objects") or []:
            oid = str(entry.get("object_id"))
            facts = _read(arm_scene / "objects" / oid / "facts.json")
            if (facts.get("bbox") or {}).get("center") is None:
                continue
            conf = facts.get("confidence") or {}
            copies.append({
                "object_id": oid,
                "category": entry.get("category") or entry.get("object_id"),
                "bbox": facts["bbox"],
                "yaw_rad": conf.get("yaw_rad"),
                "views": facts.get("views") or [],
            })
        inventory = inventory_repeated_kind(copies)
        row_kinds = {str(r.get("kind")) for r in inventory.get("rows") or []}
        # Deterministic applicable set: validate each declaration and apply
        # horizontal_top where the masks support a top footprint.
        decisions: dict[str, Any] = {}
        applied_top = []
        applied_repeated = []
        for entry in plan.get("objects") or []:
            oid = str(entry.get("object_id"))
            object_dir = arm_scene / "objects" / oid
            if oid in (inventory.get("_object_ids") or []):
                pass
            # objects that belong to a repeated row
            in_row = any(oid in (row.get("object_ids") or [])
                         for row in inventory.get("rows") or [])
            if in_row:
                entry["measure_mode"] = "repeated_kind"
            elif (entry.get("measure_mode") or "object") == "object" \
                    and object_dir.is_dir():
                # Deterministic applicable-object selection: an object whose
                # evidence supports a horizontal top and whose category is a
                # flat-top class is measured with horizontal_top.
                probe = measure_horizontal_top(object_dir)
                if probe is not None and _select_horizontal_top(
                        entry, object_dir, probe):
                    entry["measure_mode"] = "horizontal_top"
                    entry["measure_mode_selected_by"] = (
                        "phase16_deterministic_applicable_set")
            validation = validate_measure_mode_declaration(
                entry, object_dir=object_dir if object_dir.is_dir() else None,
                repeated_inventory=inventory)
            if validation.get("downgraded") and entry.get("measure_mode") == "horizontal_top":
                entry["measure_mode"] = validation["validated"]
                entry["measure_mode_downgrade_reason"] = validation["reason"]
            entry["measure_mode_validation"] = validation
            mode = entry.get("measure_mode") or "object"
            decision: dict[str, Any] = {"mode": mode,
                                        "declared": validation.get("declared")}
            if in_row:
                # Inferred/measured yaw is applied only when the copy lacks a
                # measured yaw; model copies without an evidence yaw get the
                # row-facing yaw marked inferred.
                for row in inventory.get("rows") or []:
                    ids = row.get("object_ids") or []
                    if oid not in ids:
                        continue
                    idx = ids.index(oid)
                    yaw = float((row.get("yaws") or [0.0] * len(ids))[idx])
                    source = (row.get("yaw_sources") or [""] * len(ids))[idx]
                    decision.update({"kind": row.get("kind"),
                                     "count": row.get("count"),
                                     "spacing_m": row.get("spacing_m"),
                                     "facing_deg": row.get("facing_deg"),
                                     "yaw_rad": yaw, "yaw_source": source})
                    if source == "inferred" and object_dir.is_dir():
                        fit_path = object_dir / "fit.json"
                        fit = _read(fit_path)
                        pose = dict(fit.get("pose") or {})
                        rpy = list(pose.get("rpy") or [0.0, 0.0, 0.0])
                        rpy[2] = yaw
                        pose["rpy"] = rpy
                        fit["pose"] = pose
                        fit["measure_mode"] = "repeated_kind"
                        if apply:
                            _write(fit_path, fit)
                        applied_repeated.append(oid)
                    decision["applied_yaw"] = (source == "inferred"
                                               and object_dir.is_dir())
            elif mode == "horizontal_top" and object_dir.is_dir():
                measured = measure_horizontal_top(object_dir)
                if measured is None or not _select_horizontal_top(
                        entry, object_dir, measured):
                    entry["measure_mode"] = "object"
                    entry["measure_mode_downgrade_reason"] = (
                        "horizontal_top_not_applicable")
                    decision.update({"mode": "object",
                                     "downgraded": True})
                else:
                    old_center = (_read(object_dir / "facts.json").get(
                        "bbox") or {}).get("center")
                    delta = (np.asarray(measured["bbox"]["center"], float)
                             - np.asarray(old_center, float)
                             if old_center is not None else np.zeros(3))
                    if float(np.linalg.norm(delta)) > MAX_HORIZONTAL_TOP_SHIFT_M:
                        entry["measure_mode"] = "object"
                        entry["measure_mode_downgrade_reason"] = (
                            "horizontal_top_shift_exceeds_bound")
                        decision.update({"mode": "object",
                                         "downgraded": True})
                    else:
                        res = apply_horizontal_top_to_object(object_dir,
                                                             apply=apply)
                        decision.update({"adopted": res.get("adopted"),
                                         "delta": res.get("delta"),
                                         "views_used": res.get("views_used")})
                        if res.get("adopted"):
                            applied_top.append(oid)
            decisions[oid] = decision
        if apply:
            _write(plan_path, plan)
            pose_update = update_scene_object_poses(arm_scene)
        print(f"[p4-build] {scene}: horizontal_top={len(applied_top)} "
              f"repeated_yaw={len(applied_repeated)}", flush=True)
        summary["scenes"][scene] = {
            "mode_normalization": mode_report,
            "repeated_kind_rows": inventory.get("rows") or [],
            "applied_horizontal_top": applied_top,
            "applied_repeated_kind_yaw": applied_repeated,
            "decisions": decisions,
            "scene_objects_updated": (locals().get("pose_update") or {}).get(
                "updated_bodies") if apply else None,
        }
    _write(RUNS_P16 / "p4" / "measurement_modes_arm_build.json", summary)
    return summary
