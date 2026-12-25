"""Phase 13 P1: evidence-gated entity merge/split reasoning.

Applies the entity layer to a copied Phase 12 terminal run (``runs_p12/p2``):

* **semantic assignment** — build composite entity groups from delivered
  boxes with containment/topology evidence (``semantic_assign.build_entity_groups``)
  and record the per-scene entity map;
* **merge** — containment/dependency-attached components are grouped under
  their parent entity; when a contained component violates the horizontal
  containment relation with its parent's delivered footprint, an optional
  containment-refinement move brings it minimally back inside the parent
  footprint (evidence-gated; the arm can be switched off);
* **split** — elongated casework/run entities are evaluated against an
  evidence gate (upright longest horizontal extent >= ``min_long_extent_m`` and
  multi-component measurement evidence ``3D components >= 2`` and the box not
  flagged untrusted).  Split decisions are recorded with their proposed part
  boxes; geometry-level materialisation of a split is withheld because the
  authored mesh would have to be re-authored/re-sliced (out of P1's zero
  model-call budget) — the withheld decision is logged and the split
  counterfactual is evaluated in the attribution table;
* **coverage per entity group** — closed area booked per entity group.

Everything is deterministic, GT-free, and zero model calls.  Per-scene
decisions are written to ``<scene>/scene/entity_report.json``.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Mapping

import numpy as np

from p2s.measurement.semantic_assign import (
    build_entity_groups, group_coverage_accounting, largest_horizontal_axis,
    upright_basis_from_cameras)

SPLIT_CATEGORY_WORDS = ("cabinet", "counter", "island", "casework", "shelving",
                        "shelf", "run")
COMPONENT_RE = re.compile(r"3D components=(\d+)")
DEFAULT_MIN_LONG_EXTENT_M = 1.20
DEFAULT_MODULE_WIDTH_M = 1.00  # public standard base-cabinet module width
DEFAULT_MAX_PARTS = 4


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


def parse_n_components(facts: Mapping[str, Any]) -> int | None:
    """Read the measured multi-component evidence count from facts notes."""
    for text in list(facts.get("notes") or []) + [
            str((facts.get("confidence") or {}).get("reasons") or "")]:
        m = COMPONENT_RE.search(str(text))
        if m:
            return int(m.group(1))
    return None


def decide_split(object_id: str, box: Mapping[str, Any],
                 facts: Mapping[str, Any], category: str,
                 basis: np.ndarray, *,
                 min_long_extent_m: float = DEFAULT_MIN_LONG_EXTENT_M,
                 module_width_m: float = DEFAULT_MODULE_WIDTH_M,
                 max_parts: int = DEFAULT_MAX_PARTS) -> dict[str, Any]:
    """Evidence-gated split decision for one delivered entity.

    Evidence fields: upright longest horizontal extent, measured 3D component
    count, untrusted flag, category eligibility.  Accepted only when all
    gates pass; the proposed ``k`` uniform part boxes along the runtime axis
    are returned for logging/attribution, and ``applied`` is always ``False``
    (materialising a mesh split needs re-authoring, out of P1 budget).
    """
    lo = np.asarray(box["min"], dtype=float)
    hi = np.asarray(box["max"], dtype=float)
    size = hi - lo
    axis, long_extent = largest_horizontal_axis(size, basis)
    n_components = parse_n_components(facts)
    untrusted = bool((facts.get("confidence") or {}).get("untrusted"))
    text = str(category or "").lower()
    category_eligible = any(w in text for w in SPLIT_CATEGORY_WORDS)
    gates = {
        "extent_ok": bool(long_extent >= float(min_long_extent_m)),
        "multi_component_evidence": bool(n_components is not None
                                         and n_components >= 2),
        "not_untrusted": not untrusted,
        "category_eligible": category_eligible,
    }
    accepted = all(gates.values())
    if accepted:
        k = int(min(max_parts, max(2, round(long_extent / float(module_width_m)))))
        edges = np.linspace(lo[axis], hi[axis], k + 1)
        parts = []
        for idx in range(k):
            part_lo = lo.copy()
            part_hi = hi.copy()
            part_lo[axis] = edges[idx]
            part_hi[axis] = edges[idx + 1]
            parts.append({"min": part_lo.tolist(), "max": part_hi.tolist(),
                          "center": ((part_lo + part_hi) / 2.0).tolist(),
                          "size": (part_hi - part_lo).tolist()})
        candidate = "accept_split_proposal"
        reason = (f"long horizontal extent {long_extent:.2f} m >= "
                  f"{min_long_extent_m:.2f} m and {n_components} measured 3D "
                  f"components -> {k} part proposal")
    else:
        k = 1
        parts = []
        candidate = "reject_split"
        failed = [name for name, ok in gates.items() if not ok]
        reason = "split gates failed: " + ", ".join(failed)
    return {
        "object_id": object_id,
        "decision": "split_proposal" if accepted else "keep_single",
        "candidate": candidate,
        "accepted": bool(accepted),
        "applied": False,
        "withheld_reason": (
            "geometry split requires mesh re-authoring/re-slicing (out of P1 "
            "zero-model-call budget); proposal logged for attribution"
            if accepted else None),
        "evidence": {
            "long_horizontal_axis": int(axis),
            "long_horizontal_extent_m": float(long_extent),
            "n_components_3d": n_components,
            "untrusted": untrusted,
            "category": category,
            "gates": gates,
        },
        "n_parts": int(k),
        "parts": parts,
        "reason": reason,
    }


def decide_merge(groups: Mapping[str, Any]) -> dict[str, Any]:
    """Merge decisions from composite entity groups (containment/topology)."""
    decisions = []
    for group in groups.get("groups") or []:
        members = list(group.get("members") or [])
        if len(members) < 2:
            continue
        decisions.append({
            "entity_id": group["entity_id"],
            "root": group["root"],
            "members": members,
            "decision": "merge_group",
            "candidate": "accept_merge",
            "applied": True,
            "reasons": group.get("reasons") or [],
        })
    return {"n_merge_groups": len(decisions), "decisions": decisions}


def containment_refinement(boxes: Mapping[str, Mapping[str, Any]],
                           groups: Mapping[str, Any],
                           basis: np.ndarray,
                           *, margin_m: float = 0.05,
                           max_shift_m: float | None = None) -> dict[str, Any]:
    """Minimal horizontal shift of contained components that sit outside
    their parent's footprint (upright frame).

    Returns ``{"shifts": {object_id: delta_runtime}, "decisions": [...]}``.
    Only children (non-root smaller members) of composite groups are moved,
    and only horizontally by the minimal amount bringing the center inside
    the parent's footprint (plus margin).
    """
    shifts: dict[str, list[float]] = {}
    decisions: list[dict[str, Any]] = []
    for group in groups.get("groups") or []:
        members = list(group.get("members") or [])
        root = group["root"]
        if len(members) < 2 or root not in boxes:
            continue
        r_lo = np.asarray(boxes[root]["min"], dtype=float)
        r_hi = np.asarray(boxes[root]["max"], dtype=float)
        r_c = ((r_lo + r_hi) / 2.0) @ basis.T
        r_h = ((r_hi - r_lo) / 2.0) @ np.abs(basis).T
        for m in members:
            if m == root or m not in boxes:
                continue
            lo = np.asarray(boxes[m]["min"], dtype=float)
            hi = np.asarray(boxes[m]["max"], dtype=float)
            c = ((lo + hi) / 2.0) @ basis.T
            delta_u = np.zeros(3)
            for ax in (0, 1):
                low = r_c[ax] - r_h[ax] + margin_m
                high = r_c[ax] + r_h[ax] - margin_m
                if high < low:
                    mid = (low + high) / 2.0
                    low = high = mid
                if c[ax] < low:
                    delta_u[ax] = low - c[ax]
                elif c[ax] > high:
                    delta_u[ax] = high - c[ax]
            if float(np.linalg.norm(delta_u)) < 1e-6:
                continue
            if max_shift_m is not None and float(
                    np.linalg.norm(delta_u)) > float(max_shift_m):
                decisions.append({
                    "object_id": m, "parent": root,
                    "entity_id": group["entity_id"],
                    "delta_upright": delta_u.tolist(),
                    "distance_m": float(np.linalg.norm(delta_u)),
                    "decision": "containment_refine_skipped",
                    "reason": f"shift exceeds max_shift_m {max_shift_m}",
                })
                continue
            delta_runtime = np.asarray(basis, dtype=float).T @ delta_u
            shifts[m] = delta_runtime.tolist()
            decisions.append({
                "object_id": m, "parent": root, "entity_id": group["entity_id"],
                "delta_upright": delta_u.tolist(),
                "delta_runtime": delta_runtime.tolist(),
                "distance_m": float(np.linalg.norm(delta_runtime)),
                "decision": "containment_refine",
            })
    return {"shifts": shifts, "decisions": decisions}


def load_scene_boxes(run_dir: Path) -> dict[str, dict[str, Any]]:
    """Runtime-world visual AABB per delivered object (via MuJoCo)."""
    from tools.phase8.gap_closure_eval import predicted_object_boxes

    return predicted_object_boxes(run_dir / "scene" / "scene.xml")


def apply_entity_layer(src_root: Path, out_root: Path, scenes: list[str], *,
                       refine_containment: bool = False,
                       basis_cameras_root: Path | None = None,
                       max_shift_m: float | None = None,
                       ) -> dict[str, Any]:
    """Build the entity-layer run copy and per-scene entity reports.

    Copies each source run to ``out_root`` (hardlink helper), computes entity
    groups, merge/split decisions, optional containment refinement (re-integrates
    the scene when shifts exist), and writes
    ``<out>/<scene>/scene/entity_report.json``.  Returns a summary dict.
    """
    from p2s.scene.assembly import integrate
    from p2s.scene.placement_refine import (_shift_facts_and_pose,
                                            copy_run_hardlink)

    summary: dict[str, Any] = {"scenes": {}, "n_merge_groups_total": 0,
                               "n_split_proposals_total": 0,
                               "n_shifts_total": 0, "model_calls": 0}
    for scene in scenes:
        src_run = src_root / scene
        out_run = out_root / scene
        copy_run_hardlink(src_run, out_run)
        cams_path = (basis_cameras_root / scene / "runtime_input" / "cameras.json"
                     if basis_cameras_root else None)
        cameras = _read(cams_path) if cams_path and cams_path.exists() else {}
        if not cameras:
            cameras = _read(out_run / "cameras.json")
        basis = upright_basis_from_cameras(cameras)
        plan = _read(out_run / "scene" / "plan.json")
        plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
        boxes = load_scene_boxes(out_run)
        groups = build_entity_groups(boxes, plan_map, basis=basis)
        merges = decide_merge(groups)
        split_decisions = []
        for oid in sorted(boxes):
            facts = _read(out_run / "objects" / oid / "facts.json")
            category = str(facts.get("category")
                           or (plan_map.get(oid) or {}).get("category") or "")
            split_decisions.append(decide_split(oid, boxes[oid], facts,
                                                category, basis))
        refinement = (containment_refinement(boxes, groups, basis,
                                             max_shift_m=max_shift_m)
                      if refine_containment else {"shifts": {}, "decisions": []})
        applied_shifts: list[dict[str, Any]] = []
        if refinement["shifts"]:
            for oid, delta in sorted(refinement["shifts"].items()):
                obj_dir = out_run / "objects" / oid
                if not (obj_dir / "facts.json").exists():
                    continue
                rec = _shift_facts_and_pose(
                    obj_dir, new_bbox=None, delta=np.asarray(delta, dtype=float),
                    method="phase13_entity_containment_refine",
                    extra={"parent": next((d["parent"] for d in
                                           refinement["decisions"]
                                           if d["object_id"] == oid), None)})
                applied_shifts.append({"object_id": oid, **rec})
            integrate(out_run)
        report = {
            "stage": "phase13_p1_entity_layer",
            "scene_id": scene,
            "refine_containment": bool(refine_containment),
            "max_shift_m": max_shift_m,
            "upright_basis": np.asarray(basis).tolist(),
            "n_objects": len(boxes),
            "groups": groups["groups"],
            "member_to_group": groups["member_to_group"],
            "relations": groups["relations"],
            "merge": merges,
            "split_decisions": split_decisions,
            "containment_refinement": refinement,
            "applied_shifts": applied_shifts,
        }
        _write(out_run / "scene" / "entity_report.json", report)
        summary["scenes"][scene] = {
            "n_objects": len(boxes),
            "n_groups": groups["n_groups"],
            "n_merge_groups": merges["n_merge_groups"],
            "n_split_proposals": sum(1 for d in split_decisions if d["accepted"]),
            "n_split_withheld": sum(1 for d in split_decisions if d["accepted"]),
            "n_containment_shifts": len(applied_shifts),
        }
        summary["n_merge_groups_total"] += merges["n_merge_groups"]
        summary["n_split_proposals_total"] += sum(
            1 for d in split_decisions if d["accepted"])
        summary["n_shifts_total"] += len(applied_shifts)
    _write(out_root / "entity_layer_build.json", summary)
    return summary
