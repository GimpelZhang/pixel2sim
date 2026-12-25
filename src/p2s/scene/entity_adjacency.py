"""Phase 14 P1: entity-level adjacency model.

Deterministic, GT-free, zero model calls.  Refines delivered entity poses with
runtime structural evidence only (upright frame from the estimated cameras,
category priors / public kitchen standards, declared dependencies):

* **floor alignment** — floor-standing fixture entities (cabinets, counters,
  islands, appliances) are aligned to the common floor level (upright-frame
  median of their bottom coordinates), bounded by ``max_floor_shift_m``;
* **wall-cabinet standard mounting** — wall-cabinet entities (``wall
  cabinets`` / ``upper_wall_cabinets`` / ``wall cabinets``) are mounted at the
  public standard wall-cabinet centre height above the floor when their
  measured vertical placement is below wall height or their measurement was
  clipped (standard height prior);
* **countertop attachment** — counter-mounted small entities (sink, cooktop,
  microwave, coffee machine, ...) rest on the top surface of the nearest
  horizontally containing counter/island entity (declared dependency or
  containment), bounded by ``max_counter_shift_m``;
* **run front alignment** — same-family cabinet/counter entities that sit side
  by side are aligned along their shared run line (equal depth coordinate),
  bounded per entity by ``max_run_shift_m``.

All shifts are translations in the runtime world obtained from upright-frame
deltas (``delta_runtime = basis.T @ delta_upright``).  Every adjustment is
logged to ``<run>/<scene>/scene/entity_adjacency_report.json``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

from p2s.measurement.semantic_assign import upright_basis_from_cameras

FLOOR_WORDS = ("cabinet", "counter", "island", "refrigerator", "fridge",
               "dishwasher", "oven", "range", "stove", "cooktop")
WALL_WORDS = ("wall cabinet", "wall cabinets", "upper_wall", "upper cabinet",
              "upper cabinets", "wall_cabinet")
COUNTERTOP_WORDS = ("sink", "microwave", "cooktop", "stovetop", "coffee",
                    "toaster", "faucet", "kettle", "dish rack")
COUNTER_SUPPORT_WORDS = ("counter", "island", "tabletop", "desk", "cabinet")

DEFAULT_STANDARD_WALL_CENTER_M = 1.80
DEFAULT_MAX_FLOOR_SHIFT_M = 0.25
DEFAULT_MAX_WALL_SHIFT_M = 1.80
DEFAULT_MAX_COUNTER_SHIFT_M = 0.30
DEFAULT_MAX_RUN_SHIFT_M = 0.12


def category_family(category: str | None) -> str:
    """Classify a plan category into a placement family (prior-driven)."""
    text = str(category or "").strip().lower()
    if not text:
        return "other"
    if any(w in text for w in WALL_WORDS):
        return "wall_cabinet"
    if any(w in text for w in COUNTERTOP_WORDS):
        return "countertop_item"
    if any(w in text for w in FLOOR_WORDS):
        return "floor_fixture"
    return "other"


def upright_fields(box: Mapping[str, Any], basis: np.ndarray) -> dict[str, Any]:
    lo = np.asarray(box.get("min", box.get("bbox_min")), dtype=float)
    hi = np.asarray(box.get("max", box.get("bbox_max")), dtype=float)
    center = (lo + hi) / 2.0
    half = (hi - lo) / 2.0
    c_u = basis @ center
    h_u = np.abs(basis) @ half
    return {
        "center_u": c_u,
        "half_u": h_u,
        "bottom_u": float(c_u[2] - h_u[2]),
        "top_u": float(c_u[2] + h_u[2]),
        "center_horizontal_u": c_u[:2],
        "half_horizontal_u": h_u[:2],
    }


def plan_adjacency_adjustments(
    boxes: Mapping[str, Mapping[str, Any]],
    plan_map: Mapping[str, Mapping[str, Any]],
    facts_by_id: Mapping[str, Mapping[str, Any]],
    basis: np.ndarray,
    *,
    standard_wall_center_m: float = DEFAULT_STANDARD_WALL_CENTER_M,
    max_floor_shift_m: float = DEFAULT_MAX_FLOOR_SHIFT_M,
    max_wall_shift_m: float = DEFAULT_MAX_WALL_SHIFT_M,
    max_counter_shift_m: float = DEFAULT_MAX_COUNTER_SHIFT_M,
    max_run_shift_m: float = DEFAULT_MAX_RUN_SHIFT_M,
    min_shift_m: float = 0.01,
    rules: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Compute bounded upright-frame adjustments for all delivered entities.

    ``rules`` optionally restricts the active rule set (ablation support);
    default enables all four rules.
    """
    active = set(rules) if rules is not None else {
        "floor_align", "wall_cabinet_standard_height",
        "countertop_attachment", "run_front_align"}
    basis = np.asarray(basis, dtype=float)
    families: dict[str, str] = {}
    fields: dict[str, dict[str, Any]] = {}
    delta_u: dict[str, np.ndarray] = {}
    decisions: list[dict[str, Any]] = []

    for oid in sorted(boxes):
        entry = plan_map.get(oid) or {}
        if entry.get("free") or str(oid).startswith(("p3_free", "free_")):
            families[oid] = "free"
            continue
        category = str(entry.get("category")
                       or (facts_by_id.get(oid) or {}).get("category") or "")
        families[oid] = category_family(category)
        fields[oid] = upright_fields(boxes[oid], basis)
        fields[oid]["category"] = category
        delta_u[oid] = np.zeros(3)

    floor_fixture_ids = [oid for oid, fam in families.items()
                         if fam == "floor_fixture"]
    floor_level = None
    if floor_fixture_ids:
        bottoms = np.asarray([fields[o]["bottom_u"] for o in floor_fixture_ids])
        floor_level = float(np.median(bottoms))
    floor_ids = [oid for oid, fam in families.items()
                 if fam in ("floor_fixture", "wall_cabinet")]

    # Rule 1: floor alignment
    if floor_level is not None and "floor_align" in active:
        for oid in floor_ids:
            if families[oid] != "floor_fixture":
                continue
            delta = floor_level - fields[oid]["bottom_u"]
            capped = float(np.clip(delta, -max_floor_shift_m, max_floor_shift_m))
            if abs(capped) >= min_shift_m:
                delta_u[oid][2] += capped
                decisions.append({
                    "object_id": oid, "rule": "floor_align",
                    "delta_upright": [0.0, 0.0, capped],
                    "evidence": {"floor_level_u": floor_level,
                                 "bottom_u": fields[oid]["bottom_u"],
                                 "capped_from": float(delta)},
                })

    # Rule 2: wall-cabinet standard mounting
    if floor_level is not None and "wall_cabinet_standard_height" in active:
        for oid in floor_ids:
            if families[oid] != "wall_cabinet":
                continue
            facts = facts_by_id.get(oid) or {}
            clipped = bool(((facts.get("remeasure") or {}).get("clipped")))
            low = fields[oid]["center_u"][2] < floor_level + 1.0
            if not (clipped or low):
                continue
            desired = floor_level + float(standard_wall_center_m)
            delta = desired - float(fields[oid]["center_u"][2])
            capped = float(np.clip(delta, -max_wall_shift_m, max_wall_shift_m))
            if abs(capped) >= min_shift_m:
                delta_u[oid][2] += capped
                decisions.append({
                    "object_id": oid, "rule": "wall_cabinet_standard_height",
                    "delta_upright": [0.0, 0.0, capped],
                    "evidence": {"floor_level_u": floor_level,
                                 "center_u_z": float(fields[oid]["center_u"][2]),
                                 "standard_center_u_z": desired,
                                 "clipped_measurement": clipped},
                })

    # Rule 3: countertop attachment
    supports = [o for o in boxes if families.get(o) in
                ("floor_fixture",) and any(
                    w in str(fields[o].get("category", "")).lower()
                    for w in COUNTER_SUPPORT_WORDS)]
    for oid in sorted(boxes):
        if "countertop_attachment" not in active:
            break
        if families.get(oid) != "countertop_item":
            continue
        entry = plan_map.get(oid) or {}
        deps = [str(d) for d in (entry.get("dependencies") or [])]
        cand = [d for d in deps if d in boxes and d in supports]
        if not cand:
            ic = fields[oid]["center_horizontal_u"]
            best = None
            for s in supports:
                sc = fields[s]["center_horizontal_u"]
                sh = fields[s]["half_horizontal_u"]
                if abs(ic[0] - sc[0]) <= sh[0] + 0.15 and \
                        abs(ic[1] - sc[1]) <= sh[1] + 0.15:
                    dist = float(np.linalg.norm(ic - sc))
                    if best is None or dist < best[0]:
                        best = (dist, s)
            if best is not None:
                cand = [best[1]]
        if not cand:
            continue
        support = cand[0]
        desired_bottom = fields[support]["top_u"]
        delta = desired_bottom - fields[oid]["bottom_u"]
        capped = float(np.clip(delta, -max_counter_shift_m, max_counter_shift_m))
        if abs(capped) >= min_shift_m:
            delta_u[oid][2] += capped
            decisions.append({
                "object_id": oid, "rule": "countertop_attachment",
                "support": support,
                "delta_upright": [0.0, 0.0, capped],
                "evidence": {"support_top_u": desired_bottom,
                             "item_bottom_u": fields[oid]["bottom_u"],
                             "capped_from": float(delta)},
            })

    # Rule 4: run front alignment for side-by-side cabinet/counter entities
    cabinet_ids = [o for o in sorted(boxes)
                   if families.get(o) == "floor_fixture"
                   and any(w in str(fields[o].get("category", "")).lower()
                           for w in ("cabinet", "counter", "island"))] \
        if "run_front_align" in active else []
    used: set[str] = set()
    for ia, a in enumerate(cabinet_ids):
        if a in used:
            continue
        ca, ha = fields[a]["center_horizontal_u"], fields[a]["half_horizontal_u"]
        for b in cabinet_ids[ia + 1:]:
            if b in used:
                continue
            cb, hb = fields[b]["center_horizontal_u"], fields[b]["half_horizontal_u"]
            delta = cb - ca
            dist = float(np.linalg.norm(delta))
            if dist < 0.05 or dist > 1.6:
                continue
            # vertical overlap required
            va = (fields[a]["bottom_u"], fields[a]["top_u"])
            vb = (fields[b]["bottom_u"], fields[b]["top_u"])
            overlap_v = min(va[1], vb[1]) - max(va[0], vb[0])
            if overlap_v <= 0.05:
                continue
            # side-by-side along `delta`: separation vs sum of half extents
            direction = delta / dist
            perpendicular = np.array([-direction[1], direction[0]])
            proj_a = float(ca @ direction)
            proj_b = float(cb @ direction)
            sep_along = abs(proj_b - proj_a)
            extent_a = float(abs(direction @ ha))
            extent_b = float(abs(direction @ hb))
            # they should be adjacent (gap within 20cm) rather than stacked
            edge_gap = sep_along - (extent_a + extent_b)
            if edge_gap > 0.20 or edge_gap < -0.40:
                continue
            pa = float(ca @ perpendicular)
            pb = float(cb @ perpendicular)
            diff = pb - pa
            if abs(diff) < min_shift_m:
                continue
            move = float(np.clip(diff / 2.0, -max_run_shift_m, max_run_shift_m))
            d_vec = -move * perpendicular
            delta_u[a][:2] += d_vec
            delta_u[b][:2] += -d_vec
            decisions.append({
                "object_id": a, "rule": "run_front_align", "pair": [a, b],
                "delta_upright": [float(d_vec[0]), float(d_vec[1]), 0.0],
                "evidence": {"pair_depth_diff_m": diff,
                             "edge_gap_m": edge_gap},
            })
            decisions.append({
                "object_id": b, "rule": "run_front_align", "pair": [a, b],
                "delta_upright": [float(-d_vec[0]), float(-d_vec[1]), 0.0],
                "evidence": {"pair_depth_diff_m": diff,
                             "edge_gap_m": edge_gap},
            })
            used.add(a)
            used.add(b)
            break

    shifts: dict[str, list[float]] = {}
    for oid, du in delta_u.items():
        if float(np.linalg.norm(du)) < 1e-9:
            continue
        shifts[oid] = (basis.T @ du).tolist()
    return {
        "shifts": shifts,
        "decisions": decisions,
        "floor_level_u": floor_level,
        "n_shifted": len(shifts),
        "families": families,
    }


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def apply_adjacency_model(run_dir: str | Path, *, basis: np.ndarray,
                          cameras: Mapping[str, Any] | None = None,
                          max_floor_shift_m: float = DEFAULT_MAX_FLOOR_SHIFT_M,
                          max_wall_shift_m: float = DEFAULT_MAX_WALL_SHIFT_M,
                          max_counter_shift_m: float = DEFAULT_MAX_COUNTER_SHIFT_M,
                          max_run_shift_m: float = DEFAULT_MAX_RUN_SHIFT_M,
                          rules: Sequence[str] | None = None,
                          ) -> dict[str, Any]:
    """Apply the adjacency model to one run scene (in place) and log it."""
    from p2s.scene.assembly import integrate
    from p2s.scene.entity_merge import load_scene_boxes
    from p2s.scene.placement_refine import _shift_facts_and_pose

    run_dir = Path(run_dir)
    if cameras is None:
        cameras = _read(run_dir / "cameras.json")
    basis = np.asarray(basis, dtype=float)
    if float(np.abs(basis).sum()) == 0.0:
        basis = upright_basis_from_cameras(cameras)
    plan = _read(run_dir / "scene" / "plan.json")
    plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
    boxes = load_scene_boxes(run_dir)
    facts_by_id = {oid: _read(run_dir / "objects" / oid / "facts.json")
                   for oid in boxes}
    result = plan_adjacency_adjustments(
        boxes, plan_map, facts_by_id, basis,
        max_floor_shift_m=max_floor_shift_m,
        max_wall_shift_m=max_wall_shift_m,
        max_counter_shift_m=max_counter_shift_m,
        max_run_shift_m=max_run_shift_m,
        rules=rules)
    applied: list[dict[str, Any]] = []
    for oid, delta in sorted(result["shifts"].items()):
        obj_dir = run_dir / "objects" / oid
        if not obj_dir.is_dir() or not np.any(np.abs(delta) > 1e-9):
            continue
        extra = {
            "rule": "phase14_entity_adjacency",
            "upright_delta": [
                float(v) for v in (basis @ np.asarray(delta, dtype=float))
            ],
        }
        rec = _shift_facts_and_pose(obj_dir, new_bbox=None,
                                    delta=np.asarray(delta, dtype=float),
                                    method="phase14_entity_adjacency",
                                    extra=extra)
        applied.append({"object_id": oid, **rec})
    if applied:
        integrate(run_dir)
    report = {
        "stage": "phase14_entity_adjacency_model",
        "run_dir": str(run_dir),
        "floor_level_u": result["floor_level_u"],
        "rules": (list(rules) if rules is not None else "all"),
        "n_shifted": result["n_shifted"],
        "n_decisions": len(result["decisions"]),
        "decisions": result["decisions"],
        "shifts_runtime": result["shifts"],
        "applied": applied,
    }
    out = run_dir / "scene" / "entity_adjacency_report.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False,
                              default=float) + "\n", encoding="utf-8")
    return report
