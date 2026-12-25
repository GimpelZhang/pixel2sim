"""Phase 11 P3: GT-free global layout relaxation (measurement + adjacency +
support/wall terms).

All inputs are runtime-side only (estimated cameras, measured boxes, plan
categories, category priors, Phase 10 P2 parametric room structure); GT is
never read.

Decision variables are per-object 3-D translation offsets ``delta_i`` from the
delivered centres.  The quadratic objective is solved globally (regularised
linear least squares):

  E = sum_i w_measure_i * ||d_i + delta_i - m_i||^2
    + sum_(i,j in adjacency) w_adj_ij * ||(d_i + delta_i) - (d_j + delta_j)
                                       - (m_i - m_j)||^2
    + sum_i w_floor_i * (up . (d_i + delta_i) - floor_target_i)^2
    + sum_i w_support_i * (up . (d_i + delta_i) - support_target_i)^2
    + sum_i w_wall_i * (n_wall . (d_i + delta_i) - wall_target_i)^2

* measurement term anchors each object to its measured box centre (weight from
  measurement confidence: dense-view multi-view consensus up-weights);
* adjacency term uses the measurement-evidence neighbour graph (objects whose
  measured centres are within 1.5 m horizontally) and targets the measured
  relative offsets (measurement evidence prior);
* floor / counter-support / wall terms come from the Phase 10 P2 parametric
  structure planes (runtime depth; absent structure => those terms are off)
  and the category pose priors (``configs/fixture_priors.yaml``).

The solve is deterministic and zero model calls.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

NEIGHBOR_HORIZONTAL_M = 1.5
DEFAULT_WEIGHTS = {
    "measurement": 1.0,
    "adjacency": 0.35,
    "floor": 2.5,
    "counter": 2.0,
    "wall": 1.5,
}


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _visual_object_boxes(scene_xml: Path) -> dict[str, dict[str, Any]]:
    from p2s.scene.placement_refine import _visual_object_boxes as vib

    return vib(scene_xml)


def _box_extent_along(size: Sequence[float], direction: np.ndarray) -> float:
    """Extent of an axis-aligned box along ``direction`` (unit vector)."""
    return float(np.sum(np.abs(direction) * np.asarray(size, dtype=float)))


def _pose_priors(category: str | None, priors: Mapping[str, Any]) -> dict[str, Any]:
    from p2s.measurement.fixture_priors import category_prior

    return category_prior(category, priors)


def _support_targets(category: str | None, measured_center: np.ndarray,
                     measured_size: np.ndarray, *, up: np.ndarray,
                     structure_entities: Sequence[Mapping[str, Any]],
                     priors: Mapping[str, Any]) -> dict[str, Any]:
    """Runtime support/wall constraints for one object (GT-free)."""
    prior = _pose_priors(category, priors)
    poses = set(prior.get("pose") or [])
    out: dict[str, Any] = {}
    h_up = _box_extent_along(measured_size, up) / 2.0
    c_up = float(measured_center @ up)
    if "floor" in poses:
        floor = next((e for e in structure_entities if e.get("kind") == "floor"), None)
        if floor is not None:
            plane_n = np.asarray(floor.get("plane", {}).get("normal") or up, dtype=float)
            plane_n /= max(float(np.linalg.norm(plane_n)), 1e-12)
            plane_p = np.asarray(floor["center"], dtype=float)
            # use the structural up direction for the vertical extent
            h_up_l = _box_extent_along(measured_size, up) / 2.0
            target_up = float(plane_p @ up)
            out["floor_target_up"] = target_up + h_up_l
            out["floor_weight"] = 1.0
    if "counter" in poses:
        counters = [e for e in structure_entities if e.get("kind") == "counter"]
        if counters:
            # nearest counter plane in the horizontal plane
            best = None
            for e in counters:
                p = np.asarray(e["center"], dtype=float)
                lateral = float(np.linalg.norm((p - measured_center)
                                               - up * float((p - measured_center) @ up)))
                if best is None or lateral < best[0]:
                    best = (lateral, e)
            e = best[1]
            plane_p = np.asarray(e["center"], dtype=float)
            target_up = float(plane_p @ up) + h_up
            out["support_target_up"] = target_up
            out["support_weight"] = 1.0
    if "wall" in poses:
        walls = [e for e in structure_entities if e.get("kind") == "wall"]
        if walls:
            best = None
            for e in walls:
                plane = e.get("plane") or {}
                n = np.asarray(plane.get("normal") or e.get("axes", [[1, 0, 0]])[2],
                               dtype=float)
                n_norm = float(np.linalg.norm(n))
                if n_norm < 1e-9:
                    continue
                n = n / n_norm
                p = np.asarray(e["center"], dtype=float)
                dist = abs(float((measured_center - p) @ n))
                if best is None or dist < best[0]:
                    best = (dist, e, n, p)
            if best is not None:
                dist, e, n, p = best
                side = 1.0 if float((measured_center - p) @ n) >= 0 else -1.0
                half = _box_extent_along(measured_size, n) / 2.0
                target = float(p @ n) + side * half
                out["wall_normal"] = n.tolist()
                out["wall_target"] = target
                out["wall_weight"] = 1.0
    return out


def optimize_scene(run_dir: str | Path, *, structure_manifest: Path | None = None,
                   priors: Mapping[str, Any] | None = None,
                   weights: Mapping[str, float] | None = None,
                   delta_scale: float = 1.0,
                   apply: bool = False) -> dict[str, Any]:
    """Global layout relaxation for one scene; returns report."""
    from p2s.measurement.fixture_priors import load_fixture_priors
    from p2s.scene.placement_refine import (_shift_pose_only, _write_json)

    run_dir = Path(run_dir)
    weights = dict(DEFAULT_WEIGHTS, **(weights or {}))
    priors = priors if priors is not None else load_fixture_priors()
    plan = _read(run_dir / "scene" / "plan.json")
    plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
    manifest = _read(structure_manifest) if structure_manifest else {}
    entities = manifest.get("entities") or []
    up = np.asarray(manifest.get("up") or [0.0, 0.0, 1.0], dtype=float)
    up = up / max(float(np.linalg.norm(up)), 1e-12)
    delivered = _visual_object_boxes(run_dir / "scene" / "scene.xml")
    objects: dict[str, dict[str, Any]] = {}
    for oid, entry in plan_map.items():
        obj_dir = run_dir / "objects" / oid
        facts = _read(obj_dir / "facts.json")
        box = facts.get("bbox") or {}
        if box.get("center") is None or box.get("size") is None:
            continue
        conf = facts.get("confidence") or {}
        n_views = float(conf.get("n_views") or 0)
        measured_center = np.asarray(box["center"], dtype=float)
        measured_size = np.asarray(box["size"], dtype=float)
        delivered_center = (np.asarray(delivered[oid]["center"], dtype=float)
                            if oid in delivered else measured_center.copy())
        objects[oid] = {
            "category": entry.get("category"),
            "measured_center": measured_center,
            "measured_size": measured_size,
            "delivered_center": delivered_center,
            "measurement_confidence": float(min(max(n_views, 1.0), 8.0)),
            "support": _support_targets(entry.get("category"), measured_center,
                                        measured_size, up=up,
                                        structure_entities=entities,
                                        priors=priors),
        }
    oids = sorted(objects)
    n = len(oids)
    if n == 0:
        return {"scene_id": run_dir.name, "objects": {}, "n_objects": 0}
    index = {oid: i for i, oid in enumerate(oids)}
    A = np.zeros((3 * n, 3 * n), dtype=float)
    b = np.zeros(3 * n, dtype=float)

    def add_term(i: int, j: int | None, target_vec: np.ndarray, weight: float,
                 direction: np.ndarray | None = None) -> None:
        """Add w * ||(x_i - x_j) - target||^2 or w * (direction.(x_i)-t)^2."""
        nonlocal A, b
        if j is not None:
            base_i = np.zeros(3 * n)
            base_i[3 * i:3 * i + 3] = 1.0
            base_j = np.zeros(3 * n)
            base_j[3 * j:3 * j + 3] = 1.0
            row = direction if direction is not None else None
            if row is None:
                A[3 * i:3 * i + 3, 3 * i:3 * i + 3] += weight * np.eye(3)
                A[3 * j:3 * j + 3, 3 * j:3 * j + 3] += weight * np.eye(3)
                A[3 * i:3 * i + 3, 3 * j:3 * j + 3] -= weight * np.eye(3)
                A[3 * j:3 * j + 3, 3 * i:3 * i + 3] -= weight * np.eye(3)
                b[3 * i:3 * i + 3] += weight * target_vec
                b[3 * j:3 * j + 3] -= weight * target_vec
            else:
                v = base_i - base_j
                A += weight * np.outer(v * row, v * row)
                b += weight * target_vec
        else:
            if direction is None:
                A[3 * i:3 * i + 3, 3 * i:3 * i + 3] += weight * np.eye(3)
                b[3 * i:3 * i + 3] += weight * target_vec
            else:
                # direction . x_i = scalar target
                scalar = float(target_vec)
                for k in range(3):
                    for l in range(3):
                        A[3 * i + k, 3 * i + l] += weight * direction[k] * direction[l]
                b[3 * i:3 * i + 3] += weight * scalar * direction

    # measurement anchors: minimise || (d_i + delta_i) - m_i ||^2
    for oid in oids:
        obj = objects[oid]
        i = index[oid]
        target_delta = obj["measured_center"] - obj["delivered_center"]
        weight = weights["measurement"] * obj["measurement_confidence"]
        add_term(i, None, target_delta, weight)

    # adjacency offsets: measurement-evidence neighbour graph
    adjacency_pairs = []
    for ai, a in enumerate(oids):
        ma = objects[a]["measured_center"]
        for other in oids[ai + 1:]:
            mb = objects[other]["measured_center"]
            delta = ma - mb
            if float(np.hypot(delta[0], delta[1])) <= NEIGHBOR_HORIZONTAL_M:
                # target relative offset = measured relative offset
                # x_a - x_other = (d_a - d_other) + (delta_a - delta_other)
                target_rel = (ma - mb) - (objects[a]["delivered_center"]
                                          - objects[other]["delivered_center"])
                add_term(index[a], index[other], target_rel, weights["adjacency"])
                adjacency_pairs.append([a, other])

    # support / wall constraints (one-dimensional projections)
    support_terms = []
    for oid in oids:
        obj = objects[oid]
        i = index[oid]
        sup = obj["support"]
        d = obj["delivered_center"]
        if "floor_target_up" in sup:
            # up . (d + delta) = target  => up . delta = target - up.d
            target = sup["floor_target_up"] - float(up @ d)
            add_term(i, None, target, weights["floor"] * sup.get("floor_weight", 1.0),
                     direction=up)
            support_terms.append({"object_id": oid, "kind": "floor",
                                  "target_up": sup["floor_target_up"]})
        if "support_target_up" in sup:
            target = sup["support_target_up"] - float(up @ d)
            add_term(i, None, target, weights["counter"] * sup.get("support_weight", 1.0),
                     direction=up)
            support_terms.append({"object_id": oid, "kind": "counter",
                                  "target_up": sup["support_target_up"]})
        if "wall_target" in sup:
            n_w = np.asarray(sup["wall_normal"], dtype=float)
            target = sup["wall_target"] - float(n_w @ d)
            add_term(i, None, target, weights["wall"] * sup.get("wall_weight", 1.0),
                     direction=n_w)
            support_terms.append({"object_id": oid, "kind": "wall",
                                  "target_proj": sup["wall_target"]})

    # solve with small Tikhonov regularisation for numerical stability
    A += 1e-6 * np.eye(3 * n)
    solution = np.linalg.solve(A, b)
    deltas = {oid: (float(delta_scale)
                    * solution[3 * index[oid]:3 * index[oid] + 3]).tolist()
              for oid in oids}
    report = {
        "stage": "phase11_p3_layout_optimize",
        "scene_id": run_dir.name,
        "n_objects": n,
        "weights": weights,
        "adjacency_pairs": adjacency_pairs,
        "support_terms": support_terms,
        "deltas": deltas,
        "delta_norms": {oid: float(np.linalg.norm(deltas[oid])) for oid in oids},
        "has_structure": bool(entities),
        "applied": bool(apply),
        "model_calls": 0,
    }
    if apply:
        changed = False
        for oid in oids:
            delta = np.asarray(deltas[oid], dtype=float)
            if float(np.linalg.norm(delta)) > 1e-6:
                _shift_pose_only(run_dir / "objects" / oid, delta,
                                 "phase11_layout_global_relaxation")
                changed = True
        if changed:
            from p2s.scene.assembly import integrate

            integrate(run_dir)
    _write_json(run_dir / "scene" / "layout_optimize_report.json", report)
    return report


# ---------------------------------------------------------------------------
# Phase 12 P4: trust-aware progressive relaxation + copypose-full rules
# ---------------------------------------------------------------------------

DEFAULT_V2_ROUNDS = 3
DEFAULT_V2_MAX_STEP_M = 0.35
DEFAULT_V2_TRUST_VIEWS = 4.0


def _trust_weight(confidence: Mapping[str, Any] | None) -> float:
    """Trust in the measurement anchor in [0.5, 1.0] from recorded views."""
    conf = confidence or {}
    try:
        n_views = float(conf.get("n_views") or 0.0)
    except (TypeError, ValueError):
        n_views = 0.0
    trust = 0.5 + 0.5 * min(max(n_views, 0.0), DEFAULT_V2_TRUST_VIEWS) / DEFAULT_V2_TRUST_VIEWS
    if conf.get("untrusted"):
        trust *= 0.75
    return float(trust)


def optimize_scene_v2(run_dir: str | Path, *,
                      structure_manifest: Path | None = None,
                      priors: Mapping[str, Any] | None = None,
                      weights: Mapping[str, float] | None = None,
                      delta_scale: float = 1.0,
                      rounds: int = DEFAULT_V2_ROUNDS,
                      max_step_m: float = DEFAULT_V2_MAX_STEP_M,
                      apply: bool = False) -> dict[str, Any]:
    """Trust-aware progressive relaxation with copypose-full rule constraints.

    * trust: measurement anchor weight scales with the recorded view count
      (``_trust_weight``); the per-object step gain decreases with trust so
      well-measured objects move less, poorly-measured ones relax more;
    * progressive: up to ``rounds`` damped least-squares rounds, each with a
      per-object step clamp of ``max_step_m``;
    * rules: ``copypose_full.rule_placement_constraints`` adds same-class
      tiling (pairwise equal spacing), wall snapping and counter snapping as
      linear constraints integrated in the same objective.
    """
    from p2s.measurement.fixture_priors import load_fixture_priors
    from p2s.scene.copypose_full import rule_placement_constraints
    from p2s.scene.placement_refine import (_shift_pose_only, _write_json)

    run_dir = Path(run_dir)
    weights = dict(DEFAULT_WEIGHTS, **(dict(weights or {})))
    weights.setdefault("rules", 1.0)
    priors = priors if priors is not None else load_fixture_priors()
    plan = _read(run_dir / "scene" / "plan.json")
    plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
    manifest = _read(structure_manifest) if structure_manifest else {}
    entities = manifest.get("entities") or []
    up = np.asarray(manifest.get("up") or [0.0, 0.0, 1.0], dtype=float)
    up = up / max(float(np.linalg.norm(up)), 1e-12)
    delivered = _visual_object_boxes(run_dir / "scene" / "scene.xml")
    objects: dict[str, dict[str, Any]] = {}
    for oid, entry in plan_map.items():
        facts = _read(run_dir / "objects" / oid / "facts.json")
        box = facts.get("bbox") or {}
        if box.get("center") is None or box.get("size") is None:
            continue
        measured_center = np.asarray(box["center"], dtype=float)
        measured_size = np.asarray(box["size"], dtype=float)
        delivered_center = (np.asarray(delivered[oid]["center"], dtype=float)
                            if oid in delivered else measured_center.copy())
        trust = _trust_weight(facts.get("confidence") or {})
        objects[oid] = {
            "category": entry.get("category"),
            "measured_center": measured_center,
            "measured_size": measured_size,
            "delivered_center": delivered_center,
            "trust": trust,
            "support": _support_targets(entry.get("category"), measured_center,
                                        measured_size, up=up,
                                        structure_entities=entities,
                                        priors=priors),
        }
    oids = sorted(objects)
    n = len(oids)
    if n == 0:
        return {"scene_id": run_dir.name, "n_objects": 0, "deltas": {}}
    index = {oid: i for i, oid in enumerate(oids)}
    rules = rule_placement_constraints(run_dir, manifest, priors)
    adjacency_pairs = []
    for ai, a in enumerate(oids):
        ma = objects[a]["measured_center"]
        for other in oids[ai + 1:]:
            mb = objects[other]["measured_center"]
            delta = ma - mb
            if float(np.hypot(delta[0], delta[1])) <= NEIGHBOR_HORIZONTAL_M:
                adjacency_pairs.append([a, other])

    current = {oid: np.asarray(objects[oid]["delivered_center"], dtype=float).copy()
               for oid in oids}
    accumulated = {oid: np.zeros(3, dtype=float) for oid in oids}
    round_log: list[dict[str, Any]] = []
    for rnd in range(int(rounds)):
        A = np.zeros((3 * n, 3 * n), dtype=float)
        b = np.zeros(3 * n, dtype=float)

        def add_single(i: int, direction: np.ndarray, target: float,
                       weight: float) -> None:
            d = np.asarray(direction, dtype=float)
            block = A[3 * i:3 * i + 3, 3 * i:3 * i + 3]
            block += weight * np.outer(d, d)
            b[3 * i:3 * i + 3] += weight * float(target) * d

        def add_pair(i: int, j: int, direction: np.ndarray | None,
                     target: np.ndarray | float, weight: float) -> None:
            if direction is None:
                t = np.asarray(target, dtype=float)
                A[3 * i:3 * i + 3, 3 * i:3 * i + 3] += weight * np.eye(3)
                A[3 * j:3 * j + 3, 3 * j:3 * j + 3] += weight * np.eye(3)
                A[3 * i:3 * i + 3, 3 * j:3 * j + 3] -= weight * np.eye(3)
                A[3 * j:3 * j + 3, 3 * i:3 * i + 3] -= weight * np.eye(3)
                b[3 * i:3 * i + 3] += weight * t
                b[3 * j:3 * j + 3] -= weight * t
            else:
                d = np.asarray(direction, dtype=float)
                v = np.zeros(3 * n)
                v[3 * i:3 * i + 3] = d
                v[3 * j:3 * j + 3] = -d
                A[:, :] += weight * np.outer(v, v)
                b[:] += weight * float(target) * v

        # measurement anchors (trust-weighted, full 3-D vector target)
        for oid in oids:
            obj = objects[oid]
            i = index[oid]
            target = obj["measured_center"] - current[oid]
            w_meas = weights["measurement"] * obj["trust"]
            A[3 * i:3 * i + 3, 3 * i:3 * i + 3] += w_meas * np.eye(3)
            b[3 * i:3 * i + 3] += w_meas * target
        # adjacency relative offsets (measured evidence)
        for a, other in adjacency_pairs:
            ma = objects[a]["measured_center"]
            mb = objects[other]["measured_center"]
            target = (ma - mb) - (current[a] - current[other])
            add_pair(index[a], index[other], None, target, weights["adjacency"])
        # support / wall planes (structure manifest)
        for oid in oids:
            obj = objects[oid]
            i = index[oid]
            sup = obj["support"]
            if "floor_target_up" in sup:
                add_single(i, up, sup["floor_target_up"] - float(up @ current[oid]),
                           weights["floor"] * sup.get("floor_weight", 1.0))
            if "support_target_up" in sup:
                add_single(i, up,
                           sup["support_target_up"] - float(up @ current[oid]),
                           weights["counter"] * sup.get("support_weight", 1.0))
            if "wall_target" in sup:
                nw = np.asarray(sup["wall_normal"], dtype=float)
                add_single(i, nw,
                           sup["wall_target"] - float(nw @ current[oid]),
                           weights["wall"] * sup.get("wall_weight", 1.0))
        # copypose-full rules
        for c in rules["single"]:
            oid = c["object_id"]
            if oid not in index:
                continue
            d = np.asarray(c["direction"], dtype=float)
            add_single(index[oid], d,
                       float(c["target"]) - float(d @ current[oid]),
                       float(c.get("weight", 1.0)) * weights["rules"])
        for pair in rules["pairs"]:
            a, bb = pair["a"], pair["b"]
            if a not in index or bb not in index:
                continue
            d = np.asarray(pair["direction"], dtype=float)
            target = float(pair["spacing"]) - float(d @ (current[a] - current[bb]))
            add_pair(index[a], index[bb], d, target,
                     float(pair.get("weight", 1.0)) * weights["rules"])
        A += 1e-6 * np.eye(3 * n)
        try:
            solution = np.linalg.solve(A, b)
        except np.linalg.LinAlgError:
            solution = np.linalg.lstsq(A, b, rcond=None)[0]
        steps = {}
        for oid in oids:
            i = index[oid]
            trust = objects[oid]["trust"]
            gain = float(delta_scale) * (0.5 + (1.0 - trust))
            step = gain * solution[3 * i:3 * i + 3]
            norm = float(np.linalg.norm(step))
            if norm > float(max_step_m):
                step = step * (float(max_step_m) / max(norm, 1e-12))
                norm = float(max_step_m)
            current[oid] = current[oid] + step
            accumulated[oid] = accumulated[oid] + step
            steps[oid] = norm
        round_log.append({
            "round": rnd,
            "mean_step_m": float(np.mean(list(steps.values()))) if steps else 0.0,
            "max_step_m": float(max(steps.values())) if steps else 0.0,
            "mean_trust": float(np.mean([objects[o]["trust"] for o in oids])),
        })

    deltas = {oid: accumulated[oid].tolist() for oid in oids}
    report = {
        "stage": "phase12_p4_layout_v2",
        "scene_id": run_dir.name,
        "n_objects": n,
        "weights": weights,
        "delta_scale": float(delta_scale),
        "rounds": int(rounds),
        "max_step_m": float(max_step_m),
        "trust": {oid: objects[oid]["trust"] for oid in oids},
        "round_log": round_log,
        "adjacency_pairs": adjacency_pairs,
        "rule_constraints": {
            "n_single": len(rules["single"]),
            "n_tiling_pairs": len(rules["pairs"]),
            "rows": rules["rows"],
        },
        "deltas": deltas,
        "delta_norms": {oid: float(np.linalg.norm(accumulated[oid]))
                        for oid in oids},
        "has_structure": bool(entities),
        "applied": bool(apply),
        "model_calls": 0,
    }
    if apply:
        changed = False
        for oid in oids:
            delta = accumulated[oid]
            if float(np.linalg.norm(delta)) > 1e-6:
                _shift_pose_only(run_dir / "objects" / oid, delta,
                                 "phase12_layout_v2_trust_relaxation")
                changed = True
        if changed:
            from p2s.scene.assembly import integrate

            integrate(run_dir)
    _write_json(run_dir / "scene" / "layout_v2_report.json", report)
    _write_json(run_dir / "scene" / "copypose_full_report.json", rules["log"])
    return report
