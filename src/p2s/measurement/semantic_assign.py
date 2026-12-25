"""Phase 13 P1: semantics/topology-aware entity grouping and coverage accounting.

Pure geometry/topology helpers (GT-free at runtime; deterministic; zero model
calls).  The module implements the entity-level semantic assignment layer of
the Phase 13 plan:

* **upright frame** — the estimated runtime camera rig defines the scene "up"
  direction (mean camera up in the runtime world); all horizontal/vertical
  reasoning (extents, footprints, containment) is done in that basis, never
  assuming runtime +z is up;
* **semantic prior key resolution** — repair the category-prior lookup so a
  category such as ``"wall cabinets"`` resolves to the casework prior and not
  to the flat-surface (counter/wall) prior;
* **composite entity grouping** — containment/topology-aware aggregation of
  delivered objects into composite entity groups (a component contained in a
  parent, or declared on a parent through the plan dependency graph, joins the
  parent's entity group);
* **coverage accounting per entity group** — delivered closed mesh/part area
  is booked per entity group; matching to GT elements still uses the frozen
  ``semantic_v2`` assignment for the element-level figure, and the entity
  group-level figure is reported alongside (dual disclosure).

All functions accept plain dicts (``{"min": [...], "max": [...], ...}``) so
they can be unit-tested without MuJoCo or model weights.
"""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

import numpy as np

# Keywords that make a category a *flat* surface (countertop / wall plane).
FLAT_CORE_WORDS = ("countertop", "counter top", "backsplash")
FLAT_EXACT = {"counter", "wall", "floor", "ceiling"}
FLAT_KEYS = ("counter", "countertop", "flat")


def upright_basis_from_cameras(cameras: Mapping[str, Any]) -> np.ndarray:
    """3x3 orthonormal basis (rows = right, forward, up) of the runtime world.

    Uses only the estimated cameras (GT-free): camera up is ``-row1`` of
    ``T_world_to_cam``; the mean up direction is the world vertical.  The
    horizontal right axis is camera 0's right vector projected onto the plane
    perpendicular to up; forward = up x right (right-handed).
    """
    views = list(cameras.get("views") or [])
    if not views:
        return np.eye(3)
    ups = []
    for view in views:
        try:
            R = np.asarray(view["T_world_to_cam"], dtype=float)[:3, :3]
        except (KeyError, TypeError, ValueError):
            continue
        ups.append(-R[1])
    if not ups:
        return np.eye(3)
    up = np.mean(np.stack(ups), axis=0)
    norm = float(np.linalg.norm(up))
    if norm < 1e-9:
        return np.eye(3)
    up = up / norm
    try:
        R0 = np.asarray(views[0]["T_world_to_cam"], dtype=float)[:3, :3]
        right = np.asarray(R0[0], dtype=float)
    except (KeyError, TypeError, ValueError):
        right = np.array([1.0, 0.0, 0.0])
    right = right - float(right @ up) * up
    if float(np.linalg.norm(right)) < 1e-6:
        right = np.array([1.0, 0.0, 0.0])
        right = right - float(right @ up) * up
        if float(np.linalg.norm(right)) < 1e-6:
            right = np.array([0.0, 1.0, 0.0])
            right = right - float(right @ up) * up
    right = right / float(np.linalg.norm(right))
    forward = np.cross(up, right)
    return np.stack([right, forward, up])


def projected_extents(size: Sequence[float], basis: np.ndarray) -> np.ndarray:
    """Axis extents of a runtime-world box in the upright basis (AABB bound)."""
    size_arr = np.asarray(size, dtype=float)
    return np.abs(np.asarray(basis, dtype=float)) @ np.maximum(size_arr, 0.0)


def _prior_defaults(priors: Mapping[str, Any]) -> dict[str, Any]:
    return dict(priors.get("defaults") or {})


def resolve_prior_category_key(category: str | None,
                               priors: Mapping[str, Any] | None
                               ) -> tuple[str | None, str]:
    """Resolve a plan category to its fixture-prior key (semantic repair).

    Returns ``(key, source)``.  A category is flat only when it is an actual
    flat surface (``countertop``/``backsplash``/``counter``/``wall``/
    ``floor``/``ceiling``) — casework such as ``"wall cabinets"`` or
    ``"upper_wall_cabinets"`` resolves to the casework prior (``cabinet``)
    instead of the flat counter/wall prior.
    """
    text = str(category or "").strip().lower()
    cats = (priors or {}).get("categories") or {}
    if not text or not cats:
        return None, "no_prior"
    is_flat = any(w in text for w in FLAT_CORE_WORDS) or text in FLAT_EXACT
    if is_flat:
        for key in FLAT_KEYS:
            if key in cats:
                return key, "flat_surface"
        return None, "no_prior"
    # Longest keyword containment match (e.g. "wall cabinets" -> cabinet).
    matches = [(len(key), key) for key in cats if key.lower() in text]
    if matches:
        matches.sort(reverse=True)
        return matches[0][1], "keyword_containment"
    first = text.split()[0]
    for key in cats:
        if key.lower().startswith(first):
            return key, "prefix"
    return None, "no_prior"


def resolved_prior(category: str | None,
                   priors: Mapping[str, Any] | None
                   ) -> dict[str, Any]:
    """Return the merged prior dict for ``category`` (with the repair)."""
    priors = priors or {}
    key, source = resolve_prior_category_key(category, priors)
    merged = _prior_defaults(priors)
    if key is not None:
        merged.update(dict((priors.get("categories") or {}).get(key) or {}))
    merged["matched"] = key is not None
    merged["matched_key"] = key
    merged["match_source"] = source
    return merged


def box_bounds(box: Mapping[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    lo = box.get("min", box.get("bbox_min"))
    hi = box.get("max", box.get("bbox_max"))
    if lo is None or hi is None:
        center = box.get("center")
        size = box.get("size")
        if center is None or size is None:
            raise ValueError("box needs min/max or center/size")
        center_a = np.asarray(center, dtype=float)
        half = np.asarray(size, dtype=float) / 2.0
        return center_a - half, center_a + half
    return np.asarray(lo, dtype=float), np.asarray(hi, dtype=float)


def box_volume(box: Mapping[str, Any]) -> float:
    lo, hi = box_bounds(box)
    return float(np.prod(np.maximum(hi - lo, 0.0)))


def box_union(boxes: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    los, his = zip(*(box_bounds(b) for b in boxes))
    lo = np.min(np.stack(los), axis=0)
    hi = np.max(np.stack(his), axis=0)
    return {"min": lo.tolist(), "max": hi.tolist(),
            "center": ((lo + hi) / 2.0).tolist(),
            "size": (hi - lo).tolist()}


def containment_fraction(outer: Mapping[str, Any],
                         inner: Mapping[str, Any]) -> float:
    """Fraction of ``inner`` box volume that lies inside ``outer``."""
    o_lo, o_hi = box_bounds(outer)
    i_lo, i_hi = box_bounds(inner)
    inter = np.maximum(np.minimum(o_hi, i_hi) - np.maximum(o_lo, i_lo), 0.0)
    vol = float(np.prod(np.maximum(i_hi - i_lo, 0.0)))
    if vol <= 1e-12:
        return 0.0
    return float(np.prod(inter) / vol)


def horizontal_containment(outer: Mapping[str, Any],
                           inner: Mapping[str, Any],
                           basis: np.ndarray | None = None,
                           margin_m: float = 0.0) -> bool:
    """True if the inner center is inside the outer footprint (upright frame)."""
    basis = np.eye(3) if basis is None else np.asarray(basis, dtype=float)
    o_lo, o_hi = box_bounds(outer)
    i_lo, i_hi = box_bounds(inner)
    oc = ((o_lo + o_hi) / 2.0) @ basis.T
    oh = ((o_hi - o_lo) / 2.0) @ np.abs(basis).T
    ic = ((i_lo + i_hi) / 2.0) @ basis.T
    return bool(abs(ic[0] - oc[0]) <= oh[0] + margin_m
                and abs(ic[1] - oc[1]) <= oh[1] + margin_m)


def build_entity_groups(boxes: Mapping[str, Mapping[str, Any]],
                        plan_map: Mapping[str, Mapping[str, Any]] | None = None,
                        *, containment_min: float = 0.80,
                        footprint_margin_m: float = 0.05,
                        use_dependencies: bool = True,
                        basis: np.ndarray | None = None
                        ) -> dict[str, Any]:
    """Aggregate delivered object boxes into composite entity groups.

    Two objects join the same entity group when:

    * the plan declares a dependency (``plan_map[child]["dependencies"]``
      names the other object), or
    * one box is contained in the other (``containment_fraction`` >= 0.80 of
      the smaller box AND the smaller box's center lies in the larger box's
      horizontal footprint), or
    * the smaller box's center lies in the larger box's horizontal footprint
      and the smaller volume is <= 15% of the larger (small attachments such
      as sinks/hoods on a counter/stack).

    Returns ``{"groups": [...], "member_to_group": {...}, "n_groups": n,
    "relations": [...]}``; every input box appears in exactly one group.
    Each group carries ``entity_id`` (``entity::<root>``), ``root`` (largest
    member by volume), ``members``, ``union_box`` and ``reasons``.
    """
    ids = sorted(boxes)
    plan_map = dict(plan_map or {})
    # Free-standing probe objects are never attached to fixture entities.
    def _is_free(oid: str) -> bool:
        entry = plan_map.get(oid) or {}
        if entry.get("free"):
            return True
        return oid.startswith(("p3_free", "free_"))
    groupable = [i for i in ids if not _is_free(i)]
    parent: dict[str, str] = {i: i for i in ids}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    relations: list[dict[str, Any]] = []
    volumes = {i: box_volume(boxes[i]) for i in ids}
    # 1. declared dependencies
    if use_dependencies:
        for child in groupable:
            deps = (plan_map.get(child) or {}).get("dependencies") or []
            for dep in deps:
                dep = str(dep)
                if dep in groupable and dep != child:
                    union(child, dep)
                    relations.append({"child": child, "parent": dep,
                                      "kind": "declared_dependency"})
    # 2. containment / footprint attachment
    for a in groupable:
        for b in groupable:
            if a == b:
                continue
            if volumes[a] > volumes[b] + 1e-9:
                continue  # a is the smaller (or equal) candidate child
            frac = containment_fraction(boxes[b], boxes[a])
            inside = horizontal_containment(boxes[b], boxes[a], basis,
                                            margin_m=footprint_margin_m)
            small_attach = inside and volumes[a] <= 0.15 * max(volumes[b], 1e-9)
            if (frac >= containment_min and inside) or small_attach:
                union(a, b)
                relations.append({
                    "child": a, "parent": b,
                    "kind": ("containment" if frac >= containment_min
                             else "footprint_attachment"),
                    "containment_fraction": round(frac, 4),
                    "footprint_inside": inside})
    members: dict[str, list[str]] = {}
    for i in ids:
        members.setdefault(find(i), []).append(i)
    groups: list[dict[str, Any]] = []
    member_to_group: dict[str, str] = {}
    for root_key, member_ids in sorted(members.items()):
        root = max(member_ids, key=lambda i: (volumes[i], i))
        entity_id = f"entity::{root}"
        for m in member_ids:
            member_to_group[m] = entity_id
        groups.append({
            "entity_id": entity_id,
            "root": root,
            "members": sorted(member_ids),
            "union_box": box_union([boxes[m] for m in member_ids]),
            "volume_m3": float(sum(volumes[m] for m in member_ids)),
            "reasons": [r for r in relations
                        if r["child"] in member_ids and r["parent"] in member_ids],
        })
    return {"groups": groups, "member_to_group": member_to_group,
            "n_groups": len(groups), "relations": relations}


def group_coverage_accounting(
    assignments: Mapping[str, Sequence[str]],
    mesh_area_by_object: Mapping[str, float],
    part_area_by_object: Mapping[str, float] | None,
    groups: Mapping[str, Any],
    gt_demands: Mapping[str, float],
    *, structure_delivered: float, structure_demand: float
) -> dict[str, Any]:
    """Fixed-denominator coverage booked per entity group (dual figures).

    ``assignments`` is the frozen ``semantic_v2`` mapping ``gt_id -> [comp]``.
    Element-level coverage uses the P12 rule (cap per GT element by GT
    demand; parts area included in the delivered area).  The entity-group
    booking reports the delivered area attributed to each entity group and
    the per-group GT coverage; it never changes the element-level numerator.
    """
    part_area_by_object = dict(part_area_by_object or {})
    entity_delivered: dict[str, float] = {}
    for oid, area in mesh_area_by_object.items():
        eid = groups["member_to_group"].get(oid, f"entity::{oid}")
        entity_delivered[eid] = entity_delivered.get(eid, 0.0) + float(area)
        entity_delivered[eid] += float(part_area_by_object.get(oid, 0.0))
    group_ids = {str(g["entity_id"]) for g in groups["groups"]}
    entity_gt: dict[str, list[str]] = {}
    element_numerator = 0.0
    element_numerator_without_parts = 0.0
    per_gt: list[dict[str, Any]] = []
    for gid, demand in sorted(gt_demands.items()):
        comps = [str(c) for c in (assignments.get(gid) or [])]
        delivered = float(sum(mesh_area_by_object.get(c, 0.0) for c in comps))
        delivered_parts = delivered + float(
            sum(part_area_by_object.get(c, 0.0) for c in comps))
        covered = min(delivered_parts, float(demand)) if comps else 0.0
        covered_without = min(delivered, float(demand)) if comps else 0.0
        element_numerator += covered
        element_numerator_without_parts += covered_without
        comp_groups = sorted({groups["member_to_group"].get(c, f"entity::{c}")
                              for c in comps})
        for gg in comp_groups:
            entity_gt.setdefault(gg, []).append(gid)
        per_gt.append({"gt_id": gid, "gt_demand": float(demand),
                       "delivered_area": delivered_parts,
                       "covered": covered, "components": comps,
                       "entity_groups": comp_groups})
    struct_num = min(float(structure_delivered), float(structure_demand))
    denom = float(sum(float(d) for d in gt_demands.values())) + float(structure_demand)
    groups_out = []
    for g in groups["groups"]:
        eid = str(g["entity_id"])
        groups_out.append({
            "entity_id": eid,
            "root": g["root"],
            "members": g["members"],
            "delivered_closed_area_m2": float(entity_delivered.get(eid, 0.0)),
            "matched_gt_elements": entity_gt.get(eid, []),
            "gt_demand_matched_m2": float(sum(
                float(gt_demands.get(gt, 0.0))
                for gt in entity_gt.get(eid, []))),
        })
    return {
        "element_level": {
            "coverage_with_parts_percent": (100.0 * (element_numerator + struct_num) / denom
                                            if denom > 0 else None),
            "coverage_without_parts_percent": (
                100.0 * (element_numerator_without_parts + struct_num) / denom
                if denom > 0 else None),
            "object_numerator": element_numerator,
            "object_numerator_without_parts": element_numerator_without_parts,
            "structure_numerator": struct_num,
            "denominator": denom,
        },
        "entity_group_level": {
            "n_groups": len(groups_out),
            "groups": groups_out,
            "delivered_closed_area_total_m2": float(sum(entity_delivered.values())),
        },
        "per_gt": per_gt,
    }


def largest_horizontal_axis(size: Sequence[float], basis: np.ndarray) -> tuple[int, float]:
    """Largest horizontal extent (upright frame) and its runtime axis index."""
    basis = np.asarray(basis, dtype=float)
    ex = projected_extents(size, basis)
    best_axis, best_val = 0, -1.0
    for axis in range(3):
        # contribution of runtime axis to upright horizontal axes (x, y)
        horiz = math.hypot(float(basis[0, axis]), float(basis[1, axis]))
        val = float(np.asarray(size, dtype=float)[axis]) * horiz
        if val > best_val:
            best_axis, best_val = axis, val
    del ex
    return best_axis, best_val
