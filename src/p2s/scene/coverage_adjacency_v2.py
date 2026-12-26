"""Phase 15 P3: composite coverage accounting fix + guarded adjacency retry.

Two independently switched pieces:

* **Composite coverage accounting v2** (``coverage_accounting_v2``) — the
  frozen element-level coverage formula is kept verbatim (sum over GT
  composite elements of min(passing closed delivered area matched to the
  element, GT element demand) / sum of GT element demand).  The v2 bookkeeping
  corrects two accounting issues without touching the frozen formula:

  1. parts-only objects (parts area but no closed mesh entry) are now booked
     to their entity group instead of being skipped;
  2. mesh area and parts area are tracked separately (each counted once) so a
     group cannot double-book the same part, and per-element / per-group
     bookkeeping is reconciled explicitly.

  It also discloses the report-only *pooled composite-group* coverage
  (delivered group area booked against the group's total GT demand) alongside
  the frozen element-level figure; the pooled figure never gates.

* **Guarded adjacency retry** (``apply_adjacency_guardrail_candidate``) —
  re-runs the entity adjacency model on a copied run tree; adoption is
  decided by the evaluation-side five-metric guardrail (full Obj, full Pair,
  coverage, OCD, delivered-arm DINOv3 all not worse than the P14 baseline).
  Any degradation rolls the whole mechanism back and is disclosed as
  "realized-not-adopted".
"""

from __future__ import annotations

import datetime as _dt
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

GUARDRAIL_METRICS = (
    "obj_at_25_full", "pair_at_10cm_full",
    "closed_coverage_fixed_denominator_percent", "ocd_cm_full",
    "delivered_arm_dinov3",
)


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


def coverage_accounting_v2(
    assignments: Mapping[str, Sequence[str]],
    mesh_area_by_object: Mapping[str, float],
    part_area_by_object: Mapping[str, float] | None,
    groups: Mapping[str, Any],
    gt_demands: Mapping[str, float],
    *,
    structure_delivered: float, structure_demand: float,
) -> dict[str, Any]:
    """Corrected composite accounting + diagnostics (frozen formula kept)."""
    part_areas = {str(k): float(v or 0.0)
                  for k, v in (part_area_by_object or {}).items()}
    mesh_areas = {str(k): float(v or 0.0)
                  for k, v in (mesh_area_by_object or {}).items()}
    member_to_group = dict(groups.get("member_to_group") or {})
    all_objects = sorted(set(mesh_areas) | set(part_areas))

    # Book delivered area per entity group once per object (separate channels).
    group_mesh: dict[str, float] = {}
    group_parts: dict[str, float] = {}
    group_members: dict[str, list[str]] = {}
    for oid in all_objects:
        eid = str(member_to_group.get(oid, f"entity::{oid}"))
        group_members.setdefault(eid, []).append(oid)
        group_mesh[eid] = group_mesh.get(eid, 0.0) + mesh_areas.get(oid, 0.0)
        group_parts[eid] = group_parts.get(eid, 0.0) + part_areas.get(oid, 0.0)

    element_numerator = 0.0
    element_numerator_without_parts = 0.0
    per_gt: list[dict[str, Any]] = []
    excess_over_demand = 0.0
    for gid, demand in sorted(gt_demands.items()):
        comps = [str(c) for c in (assignments.get(gid) or [])]
        mesh = float(sum(mesh_areas.get(c, 0.0) for c in comps))
        parts = float(sum(part_areas.get(c, 0.0) for c in comps))
        delivered = mesh + parts
        covered = min(delivered, float(demand)) if comps else 0.0
        covered_without = min(mesh, float(demand)) if comps else 0.0
        element_numerator += covered
        element_numerator_without_parts += covered_without
        excess_over_demand += max(0.0, delivered - float(demand))
        comp_groups = sorted({str(member_to_group.get(c, f"entity::{c}"))
                              for c in comps})
        per_gt.append({
            "gt_id": str(gid), "gt_demand": float(demand),
            "delivered_mesh_area": mesh, "delivered_parts_area": parts,
            "delivered_area": delivered, "covered": covered,
            "excess_over_demand": max(0.0, delivered - float(demand)),
            "components": comps, "entity_groups": comp_groups,
        })

    # Pooled composite-group booking: group delivered area is booked against
    # the group's total GT demand (report-only, never gates).
    group_gt: dict[str, list[str]] = {}
    for row in per_gt:
        for eid in row["entity_groups"]:
            group_gt.setdefault(eid, []).append(row["gt_id"])
    group_rows: list[dict[str, Any]] = []
    pooled_covered = 0.0
    pooled_demand = 0.0
    for eid in sorted(set(group_members) | set(group_gt)):
        gts = sorted(set(group_gt.get(eid) or []))
        demand = float(sum(float(gt_demands.get(g, 0.0)) for g in gts))
        delivered = float(group_mesh.get(eid, 0.0) + group_parts.get(eid, 0.0))
        pooled = min(delivered, demand) if gts else 0.0
        pooled_covered += pooled
        pooled_demand += demand
        group_rows.append({
            "entity_id": eid,
            "members": sorted(group_members.get(eid) or []),
            "delivered_mesh_area_m2": float(group_mesh.get(eid, 0.0)),
            "delivered_parts_area_m2": float(group_parts.get(eid, 0.0)),
            "delivered_area_m2": delivered,
            "matched_gt_elements": gts,
            "group_gt_demand_m2": demand,
            "pooled_covered_m2": pooled,
        })

    struct_num = min(float(structure_delivered), float(structure_demand))
    denom = float(sum(float(d) for d in gt_demands.values())) + float(structure_demand)
    assigned_components = {str(c) for comps in assignments.values() for c in comps}
    unbooked_mesh = float(sum(a for oid, a in mesh_areas.items()
                              if oid not in assigned_components))
    unbooked_parts = float(sum(a for oid, a in part_areas.items()
                               if oid not in assigned_components))
    return {
        "element_level": {
            "coverage_with_parts_percent": (
                100.0 * (element_numerator + struct_num) / denom if denom > 0 else None),
            "coverage_without_parts_percent": (
                100.0 * (element_numerator_without_parts + struct_num) / denom
                if denom > 0 else None),
            "object_numerator": element_numerator,
            "object_numerator_without_parts": element_numerator_without_parts,
            "structure_numerator": struct_num,
            "denominator": denom,
        },
        "composite_group_level_corrected": {
            "n_groups": len(group_rows),
            "groups": group_rows,
            "delivered_closed_area_total_m2": float(
                sum(group_mesh.values()) + sum(group_parts.values())),
            "pooled_group_coverage_percent_report_only": (
                100.0 * (pooled_covered + struct_num) / denom if denom > 0 else None),
        },
        "diagnostics": {
            "excess_over_demand_m2": float(excess_over_demand),
            "unbooked_delivered_mesh_area_m2": unbooked_mesh,
            "unbooked_delivered_parts_area_m2": unbooked_parts,
            "parts_only_objects_booked": sorted(
                oid for oid in part_areas
                if oid not in mesh_areas and part_areas[oid] > 0.0),
        },
        "per_gt": per_gt,
    }


def apply_adjacency_guardrail_candidate(
    src_root: Path, dst_root: Path, scenes: Sequence[str], p2_root: Path,
    *, rules: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Build the guarded adjacency-retry candidate arm into ``dst_root``."""
    from p2s.measurement.semantic_assign import upright_basis_from_cameras
    from p2s.scene.entity_adjacency import apply_adjacency_model
    from p2s.scene.placement_refine import copy_run_hardlink

    src_root, dst_root, p2_root = Path(src_root), Path(dst_root), Path(p2_root)
    summary: dict[str, Any] = {
        "stage": "phase15_p3_adjacency_guardrail_candidate",
        "src_root": str(src_root),
        "dst_root": str(dst_root),
        "rules": list(rules) if rules is not None else "all",
        "scenes": {},
        "n_shifted_total": 0,
        "model_calls": 0,
    }
    for scene in scenes:
        copy_run_hardlink(src_root / scene, dst_root / scene)
        cameras = _read(p2_root / scene / "runtime_input" / "cameras.json")
        basis = upright_basis_from_cameras(cameras)
        report = apply_adjacency_model(
            dst_root / scene, basis=basis, cameras=cameras, rules=rules)
        summary["scenes"][scene] = {
            "n_shifted": int(report.get("n_shifted") or 0),
            "n_decisions": int(report.get("n_decisions") or 0),
            "floor_level_u": report.get("floor_level_u"),
            "rules": report.get("rules"),
        }
        summary["n_shifted_total"] += int(report.get("n_shifted") or 0)
    summary["generated_at"] = _dt.datetime.now().astimezone().isoformat(
        timespec="seconds")
    return summary


def five_metric_guardrail(candidate: Mapping[str, Any],
                          baseline: Mapping[str, Any],
                          *, eps: float = 1e-9) -> dict[str, Any]:
    """Five-metric no-degradation guardrail (higher-is-better except OCD)."""
    checks: dict[str, Any] = {}
    for key in ("obj_at_25_full", "pair_at_10cm_full",
                "closed_coverage_fixed_denominator_percent",
                "delivered_arm_dinov3"):
        c, b = candidate.get(key), baseline.get(key)
        ok = c is not None and b is not None and float(c) >= float(b) - eps
        checks[key] = {"candidate": c, "baseline": b, "higher_is_better": True,
                       "ok": bool(ok)}
    c, b = candidate.get("ocd_cm_full"), baseline.get("ocd_cm_full")
    ok = c is not None and b is not None and float(c) <= float(b) + eps
    checks["ocd_cm_full"] = {"candidate": c, "baseline": b,
                             "higher_is_better": False, "ok": bool(ok)}
    failed = [k for k, v in checks.items() if not v["ok"]]
    return {"passed": not failed, "failed_metrics": failed, "checks": checks,
            "rule": ("all five metrics not worse than P14 baseline; any "
                     "degradation -> rollback and disclose realized-not-adopted")}
