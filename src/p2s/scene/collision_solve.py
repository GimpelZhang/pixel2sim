"""Phase 13 P3: collision-constrained global pose optimization.

Deterministic, GT-free, zero model calls.  Operates on a scene run directory
(object XMLs + fitted poses):

1. Reconstruct each object's local box from ``object.xml`` and evaluate world
   AABBs for any candidate pose ``(xyz, rpy)`` analytically (same convention
   as ``assembly._apply_pose``);
2. **Global optimization**: coordinate descent over small yaw offsets (bounded
   to +/- ``max_yaw_deg``) and minimum-translation-vector separation of
   penetrating pairs, each object's translation limited by the frozen trust
   interval (``penetration_repair.trust_allowance`` relative to its initial
   pose);
3. Write accepted poses to ``fit.json`` (xyz/rpy), update translated facts
   bbox centres, re-integrate the scene, evaluate through ``scene_scan`` and
   the single C5 predicate; write ``scene/collision_solve_report.json``.

No object is dropped or reshaped; only poses move within the trust interval
(plus a bounded yaw refinement).
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Mapping

import numpy as np

MARGIN_M = 0.004
MAX_YAW_DEG = 15.0
YAW_STEP_DEG = 5.0
MAX_ITERS = 12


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


def _local_box_xml(object_xml: Path) -> tuple[np.ndarray, np.ndarray] | None:
    """AABB of the object's geometry in the object.xml frame (root pose)."""
    import mujoco

    try:
        model = mujoco.MjModel.from_xml_path(str(object_xml))
    except Exception:
        return None
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    los, his = [], []
    for gid in range(int(model.ngeom)):
        aabb = np.asarray(model.geom_aabb[gid], dtype=float)
        center = aabb[:3]
        half = np.abs(aabb[3:])
        corners = np.asarray([[center[0] + sx * half[0],
                               center[1] + sy * half[1],
                               center[2] + sz * half[2]]
                              for sx in (-1, 1) for sy in (-1, 1)
                              for sz in (-1, 1)], dtype=float)
        rotation = np.asarray(data.geom_xmat[gid], dtype=float).reshape(3, 3)
        world = corners @ rotation.T + np.asarray(data.geom_xpos[gid], dtype=float)
        los.append(world.min(axis=0))
        his.append(world.max(axis=0))
    if not los:
        return None
    return np.min(np.stack(los), axis=0), np.max(np.stack(his), axis=0)


def _pose_rotation(pose: Mapping[str, Any]) -> np.ndarray:
    from scipy.spatial.transform import Rotation

    rpy = pose.get("rpy") or [0.0, 0.0, 0.0]
    return Rotation.from_euler("xyz", [float(v) for v in rpy]).as_matrix()


def world_box(local_lo: np.ndarray, local_hi: np.ndarray,
              pose: Mapping[str, Any]) -> dict[str, Any]:
    """World AABB of a local box under the fitted pose convention."""
    R = _pose_rotation(pose)
    xyz = np.asarray(pose.get("xyz") or [0.0, 0.0, 0.0], dtype=float)
    corners = np.asarray([[x, y, z] for x in (local_lo[0], local_hi[0])
                          for y in (local_lo[1], local_hi[1])
                          for z in (local_lo[2], local_hi[2])], dtype=float)
    world = corners @ R.T + xyz
    lo, hi = world.min(axis=0), world.max(axis=0)
    return {"min": lo.tolist(), "max": hi.tolist(),
            "center": ((lo + hi) / 2.0).tolist(),
            "size": (hi - lo).tolist()}


def penetration_score(boxes: Mapping[str, Mapping[str, Any]],
                      *, margin_m: float = MARGIN_M
                      ) -> tuple[float, list[dict[str, Any]]]:
    ids = sorted(boxes)
    total = 0.0
    pairs = []
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            ba, bb = boxes[a], boxes[b]
            lo = np.maximum(ba["min"], bb["min"])
            hi = np.minimum(ba["max"], bb["max"])
            overlap = hi - lo
            if np.any(overlap <= 0):
                continue
            depth = float(np.min(overlap))
            if depth > margin_m:
                axis = int(np.argmin(overlap))
                pairs.append({"a": a, "b": b, "depth_m": depth, "axis": axis,
                              "overlap": overlap.tolist()})
                total += depth * (1.0 + 0.1 * axis)
    return float(total), pairs


def _load_objects(run_dir: Path) -> dict[str, dict[str, Any]]:
    objects_dir = run_dir / "objects"
    out: dict[str, dict[str, Any]] = {}
    if not objects_dir.is_dir():
        return out
    for obj_dir in sorted(p for p in objects_dir.iterdir() if p.is_dir()):
        xml = obj_dir / "object.xml"
        if not xml.exists():
            continue
        box = _local_box_xml(xml)
        if box is None:
            continue
        fit = _read(obj_dir / "fit.json")
        pose = dict(fit.get("pose") or {"xyz": [0.0, 0.0, 0.0],
                                        "rpy": [0.0, 0.0, 0.0]})
        pose.setdefault("xyz", [0.0, 0.0, 0.0])
        pose.setdefault("rpy", [0.0, 0.0, 0.0])
        facts = _read(obj_dir / "facts.json")
        center = (facts.get("bbox") or {}).get("center") or pose["xyz"]
        out[obj_dir.name] = {
            "local_lo": box[0], "local_hi": box[1],
            "pose0": {k: list(v) for k, v in pose.items()},
            "pose": {k: list(v) for k, v in pose.items()},
            "facts_center0": [float(v) for v in center],
            "category": facts.get("category")
            or _read(obj_dir / "object.json").get("category_name") or "",
        }
    return out


def _boxes(objects: Mapping[str, Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    return {oid: world_box(o["local_lo"], o["local_hi"], o["pose"])
            for oid, o in objects.items()}


def solve_scene(run_dir: str | Path, *, apply: bool = True,
                free_objects: set[str] | None = None,
                max_yaw_deg: float = MAX_YAW_DEG,
                yaw_step_deg: float = YAW_STEP_DEG,
                max_iters: int = MAX_ITERS) -> dict[str, Any]:
    """Optimize free-object poses to remove inter-object penetration."""
    from p2s.scene.assembly import integrate
    from p2s.scene.penetration_repair import (load_config, trust_allowance)

    run_dir = Path(run_dir)
    if free_objects is None:
        free_path = run_dir / "scene" / "free_objects.json"
        free = set()
        if free_path.exists():
            free = {str(v) for v in (_read(free_path).get("free_objects") or [])}
        if not free:
            plan = _read(run_dir / "scene" / "plan.json")
            free = {str(e.get("object_id")) for e in plan.get("objects") or []
                    if e.get("free")}
        if not free:
            free = set(_load_objects(run_dir))
        free_objects = free
    objects = _load_objects(run_dir)
    if not objects:
        return {"error": "no objects"}
    params = load_config()
    trust = params["trust_interval"]
    boxes = _boxes(objects)
    before_score, before_pairs = penetration_score(boxes)
    initial_boxes = boxes

    def allowed(oid: str, axis: int) -> float:
        o = objects[oid]
        half = float(initial_boxes[oid]["size"][axis]) / 2.0
        coord = float(o["pose0"]["xyz"][axis])
        return float(trust_allowance(coord, half, trust))

    # 1. yaw coordinate descent over free objects
    yaw_candidates = [d for d in np.arange(-max_yaw_deg, max_yaw_deg + 1e-9,
                                           yaw_step_deg)]
    for _sweep in range(2):
        changed = False
        for oid, obj in objects.items():
            if oid not in free_objects:
                continue
            yaw0 = float(obj["pose0"]["rpy"][2])
            base = {"xyz": list(obj["pose"]["xyz"]),
                    "rpy": list(obj["pose"]["rpy"])}
            best_rpy = list(base["rpy"])
            best_score = penetration_score(_boxes(objects))[0]
            for delta in yaw_candidates:
                if abs(float(delta)) < 1e-9:
                    continue
                obj["pose"] = {"xyz": list(base["xyz"]),
                               "rpy": [base["rpy"][0], base["rpy"][1],
                                       yaw0 + math.radians(float(delta))]}
                score = penetration_score(_boxes(objects))[0]
                if score < best_score - 1e-9:
                    best_score = score
                    best_rpy = list(obj["pose"]["rpy"])
                    changed = True
            obj["pose"] = {"xyz": list(base["xyz"]), "rpy": best_rpy}
        if not changed:
            break

    # 2. translation projection within trust intervals
    moved: dict[str, list[float]] = {}
    for _ in range(max_iters):
        boxes = _boxes(objects)
        score, pairs = penetration_score(boxes)
        if not pairs:
            break
        pair = max(pairs, key=lambda p: p["depth_m"])
        a, b = pair["a"], pair["b"]
        axis = int(pair["axis"])
        need = min(float(boxes[a]["size"][axis]), float(boxes[b]["size"][axis]))
        overlap = pair["overlap"][axis]
        sep = min(float(overlap) + MARGIN_M, need)
        sign = 1.0 if boxes[a]["center"][axis] >= boxes[b]["center"][axis] else -1.0
        for oid, direction in ((a, sign), (b, -sign)):
            if oid not in free_objects:
                continue
            obj = objects[oid]
            current = float(obj["pose"]["xyz"][axis])
            delta_so_far = current - float(obj["pose0"]["xyz"][axis])
            limit = allowed(oid, axis)
            room = max(0.0, limit - abs(delta_so_far))
            step = min(room, sep / 2.0)
            if step <= 1e-9:
                continue
            trial = dict(obj["pose"])
            xyz = list(obj["pose"]["xyz"])
            xyz[axis] = current + direction * step
            trial["xyz"] = xyz
            old = obj["pose"]
            obj["pose"] = trial
            if penetration_score(_boxes(objects))[0] <= score + 1e-9:
                moved[oid] = [xyz[i] - float(obj["pose0"]["xyz"][i])
                              for i in range(3)]
            else:
                obj["pose"] = old
    final_boxes = _boxes(objects)
    after_score, after_pairs = penetration_score(final_boxes)

    report: dict[str, Any] = {
        "stage": "phase13_p3_collision_solve",
        "run_dir": str(run_dir),
        "before": {"score": before_score, "n_pairs": len(before_pairs),
                   "pairs": before_pairs},
        "after": {"score": after_score, "n_pairs": len(after_pairs),
                  "pairs": after_pairs},
        "yaw_changes_deg": {
            oid: math.degrees(float(o["pose"]["rpy"][2])
                              - float(o["pose0"]["rpy"][2]))
            for oid, o in objects.items()
            if abs(float(o["pose"]["rpy"][2]) - float(o["pose0"]["rpy"][2])) > 1e-9},
        "translations_m": {
            oid: [float(o["pose"]["xyz"][i]) - float(o["pose0"]["xyz"][i])
                  for i in range(3)]
            for oid, o in objects.items()
            if any(abs(float(o["pose"]["xyz"][i]) - float(o["pose0"]["xyz"][i])) > 1e-9
                   for i in range(3))},
        "trust_intervals": {
            oid: [allowed(oid, ax) for ax in range(3)] for oid in objects
            if oid in free_objects},
        "apply": bool(apply),
    }
    if apply:
        for oid, o in objects.items():
            obj_dir = run_dir / "objects" / oid
            fit_path = obj_dir / "fit.json"
            fit = _read(fit_path)
            if fit:
                fit["pose"] = o["pose"]
                fit.setdefault("placement_refine", {})["phase13_collision_solve"] = {
                    "xyz_delta": report["translations_m"].get(oid, [0.0, 0.0, 0.0]),
                    "yaw_delta_deg": report["yaw_changes_deg"].get(oid, 0.0)}
                _write(fit_path, fit)
            pose_changed = (
                oid in report["translations_m"] or
                oid in report["yaw_changes_deg"])
            if pose_changed:
                facts_path = obj_dir / "facts.json"
                facts = _read(facts_path)
                new_box = world_box(o["local_lo"], o["local_hi"],
                                    o["pose"])
                if facts.get("bbox") is not None:
                    facts["bbox"] = new_box
                    _write(facts_path, facts)
        integrate(run_dir)
    report_path = run_dir / "scene" / "collision_solve_report.json"
    _write(report_path, report)
    return report


# --------------------------------------------------------------------------
# Phase 14 P3: trust-interval linear-programming separation (repair round)
# --------------------------------------------------------------------------

def _pair_constraint_options(boxes: Mapping[str, Mapping[str, Any]],
                             a: str, b: str, allow: Mapping[str, list[float]],
                             *, margin_m: float = MARGIN_M
                             ) -> list[tuple[int, int, float]]:
    """Enumerate feasible separation constraints for one overlapping pair.

    Each option is ``(axis, sign, need)`` meaning
    ``sign * (delta_a[axis] - delta_b[axis]) >= need`` where ``delta_*`` are
    translations from the current pose.  Options exceeding the sum of both
    objects' trust allowances along that axis are pruned.
    """
    options = []
    for axis in range(3):
        need_a_plus = margin_m + (float(boxes[b]["max"][axis])
                                  - float(boxes[a]["min"][axis]))
        need_b_plus = margin_m + (float(boxes[a]["max"][axis])
                                  - float(boxes[b]["min"][axis]))
        room = float(allow[a][axis]) + float(allow[b][axis])
        if need_a_plus <= room + 1e-9:
            options.append((axis, 1, float(need_a_plus)))
        if need_b_plus <= room + 1e-9:
            options.append((axis, -1, float(need_b_plus)))
    return options


def solve_translations_lp(run_dir: str | Path, *, margin_m: float = MARGIN_M
                          ) -> dict[str, Any]:
    """Find a minimum-L1 translation set separating all penetrating pairs.

    Uses the frozen trust interval relative to ``pose0`` (the pose at the
    start of the call) as box bounds for a linear program over translations.
    For each overlapping pair one of the feasible axis/sign separation
    constraints is chosen (enumeration; pruned by the trust bounds) and
    ``scipy.optimize.linprog`` solves the resulting feasibility/minimum-L1
    problem.  Deterministic; GT-free; zero model calls.
    """
    import itertools

    from scipy.optimize import linprog

    from p2s.scene.penetration_repair import load_config, trust_allowance

    run_dir = Path(run_dir)
    objects = _load_objects(run_dir)
    if not objects:
        return {"feasible": False, "reason": "no objects", "deltas": {}}
    boxes = _boxes(objects)
    score, pairs = penetration_score(boxes, margin_m=margin_m)
    if not pairs:
        return {"feasible": True, "already_separated": True, "deltas": {},
                "before": {"score": score, "n_pairs": 0, "pairs": []}}
    params = load_config()
    trust = params["trust_interval"]
    ids = sorted(objects)
    # The LP solves translations from the CURRENT pose; the trust allowance is
    # computed relative to the starting pose0 of the call.
    allow = {
        oid: [
            float(trust_allowance(float(objects[oid]["pose0"]["xyz"][ax]),
                                  float(boxes[oid]["size"][ax]) / 2.0, trust))
            for ax in range(3)]
        for oid in ids}
    option_lists = []
    detail = []
    for pair in pairs:
        opts = _pair_constraint_options(boxes, pair["a"], pair["b"], allow,
                                        margin_m=margin_m)
        detail.append({"a": pair["a"], "b": pair["b"],
                       "depth_m": pair["depth_m"],
                       "n_options": len(opts)})
        option_lists.append(opts)
    if any(not opts for opts in option_lists):
        return {"feasible": False, "reason": "no feasible single-pair option",
                "deltas": {}, "pair_options": detail,
                "before": {"score": score, "n_pairs": len(pairs),
                           "pairs": pairs}}
    total_combos = 1
    for opts in option_lists:
        total_combos *= len(opts)
    index = {oid: i for i, oid in enumerate(ids)}
    n_objects = len(ids)
    nvar = n_objects * 6  # (p,n) per axis per object: delta = p - n
    bounds = []
    for oid in ids:
        for axis in range(3):
            bounds.append((0.0, float(allow[oid][axis])))
            bounds.append((0.0, float(allow[oid][axis])))
    objective = np.ones(nvar)
    best = None
    best_combo = None
    combos = itertools.product(*option_lists)
    if total_combos > 20000:
        return {"feasible": False, "reason": "constraint enumeration too large",
                "deltas": {}, "pair_options": detail,
                "n_combos": int(total_combos)}
    for combo in combos:
        rows = []
        rhs = []
        for (axis, sign, need), pair in zip(combo, pairs):
            row = np.zeros(nvar)

            def add(oid: str, coef: float) -> None:
                base = index[oid] * 6 + axis * 2
                row[base] += coef
                row[base + 1] -= coef

            if sign > 0:
                add(pair["a"], 1.0)
                add(pair["b"], -1.0)
            else:
                add(pair["b"], 1.0)
                add(pair["a"], -1.0)
            # need: row @ x >= need  ->  -row @ x <= -need
            rows.append(-row)
            rhs.append(-need)
        res = linprog(objective, A_ub=np.asarray(rows), b_ub=np.asarray(rhs),
                      bounds=bounds, method="highs")
        if res.success:
            val = float(res.fun)
            if best is None or val < best - 1e-12:
                best = val
                best_combo = combo
                deltas = {}
                for oid in ids:
                    deltas[oid] = [
                        float(res.x[index[oid] * 6 + ax * 2]
                              - res.x[index[oid] * 6 + ax * 2 + 1])
                        for ax in range(3)]
                best_deltas = deltas
    if best is None:
        return {"feasible": False, "reason": "LP infeasible under trust bounds",
                "deltas": {}, "pair_options": detail,
                "before": {"score": score, "n_pairs": len(pairs),
                           "pairs": pairs}}
    return {
        "feasible": True,
        "l1_displacement_m": float(best),
        "deltas": best_deltas,
        "constraints": [
            {"a": pair["a"], "b": pair["b"], "axis": int(orig[0]),
             "sign": int(orig[1]), "need_m": float(orig[2])}
            for orig, pair in zip(best_combo, pairs)],
        "pair_options": detail,
        "trust_allowances": allow,
        "before": {"score": score, "n_pairs": len(pairs), "pairs": pairs},
    }


def solve_scene_lp(run_dir: str | Path, *, apply: bool = True,
                   max_rounds: int = 1, margin_m: float = MARGIN_M
                   ) -> dict[str, Any]:
    """Apply the LP separation solver for up to ``max_rounds`` repair rounds."""
    from p2s.scene.assembly import integrate

    run_dir = Path(run_dir)
    rounds = []
    for round_idx in range(int(max_rounds)):
        res = solve_translations_lp(run_dir, margin_m=margin_m)
        rounds.append({
            "round": round_idx,
            "feasible": bool(res.get("feasible")),
            "l1_displacement_m": res.get("l1_displacement_m"),
            "deltas": res.get("deltas"),
            "before": res.get("before"),
            "constraints": res.get("constraints"),
            "reason": res.get("reason"),
        })
        if not res.get("feasible") or not res.get("deltas"):
            break
        if not apply:
            break
        for oid, delta in sorted(res["deltas"].items()):
            if max(abs(float(v)) for v in delta) <= 1e-9:
                continue
            obj_dir = run_dir / "objects" / oid
            fit_path = obj_dir / "fit.json"
            fit = _read(fit_path)
            if fit:
                pose = dict(fit.get("pose") or {})
                xyz = [float(pose.get("xyz", [0, 0, 0])[i]) + float(delta[i])
                       for i in range(3)]
                pose["xyz"] = xyz
                fit["pose"] = pose
                fit.setdefault("placement_refine", {})[
                    "phase14_collision_solve_lp"] = {
                        "round": round_idx, "xyz_delta": list(delta)}
                _write(fit_path, fit)
            facts_path = obj_dir / "facts.json"
            facts = _read(facts_path)
            bbox = facts.get("bbox") or {}
            if bbox.get("min") is not None:
                lo = np.asarray(bbox["min"], dtype=float) + np.asarray(delta)
                hi = np.asarray(bbox["max"], dtype=float) + np.asarray(delta)
                facts["bbox"] = {"min": lo.tolist(), "max": hi.tolist(),
                                 "center": ((lo + hi) / 2.0).tolist(),
                                 "size": (hi - lo).tolist()}
                facts.setdefault("placement_refine", {})[
                    "phase14_collision_solve_lp"] = {
                        "round": round_idx, "xyz_delta": list(delta)}
                _write(facts_path, facts)
        integrate(run_dir)
        # check whether anything remains
        objects = _load_objects(run_dir)
        boxes = _boxes(objects)
        score_after, pairs_after = penetration_score(boxes, margin_m=margin_m)
        rounds[-1]["after"] = {"score": score_after,
                               "n_pairs": len(pairs_after),
                               "pairs": pairs_after}
        if not pairs_after:
            break
    objects = _load_objects(run_dir)
    boxes = _boxes(objects)
    score_after, pairs_after = penetration_score(boxes, margin_m=margin_m)
    report = {
        "stage": "phase14_p3_collision_solve_lp",
        "run_dir": str(run_dir),
        "rounds": rounds,
        "apply": bool(apply),
        "after": {"score": score_after, "n_pairs": len(pairs_after),
                  "pairs": pairs_after},
    }
    _write(run_dir / "scene" / "collision_solve_lp_report.json", report)
    return report



def _merge_object_pair_distance(out: dict[tuple[str, str], float | None],
                                body_a: str, body_b: str,
                                best: float | None) -> None:
    """Aggregate a body-pair distance into its object-pair minimum.

    Phase 15 fix: a multi-link object exposes several body pairs against the
    same other object (e.g. ``black_hand_tool__arm_lower`` and
    ``black_hand_tool__arm_upper`` vs ``tomato_soup_can__can``).  The distance
    for an object pair must be the MINIMUM over all its body pairs; the
    previous last-write assignment let a clear later body pair overwrite a
    penetrating earlier one (false zero-violation verdict).
    """
    key = (body_a.split("__", 1)[0], body_b.split("__", 1)[0])
    if key not in out:
        out[key] = best
        return
    prev = out[key]
    if best is None:
        return
    if prev is None or float(best) < float(prev):
        out[key] = best


def solve_scene_distance(run_dir: str | Path, *, apply: bool = True,
                         max_iters: int = 40,
                         tol_m: float = 0.002,
                         trust_anchor: Mapping[str, Sequence[float]] | None = None
                         ) -> dict[str, Any]:
    """Exact-geometry repair: separate penetrating pairs with ``mj_geomDistance``.

    Phase 14 P3 collision-solver parameter upgrade.  Instead of the conservative
    world-AABB model, this solver evaluates the exact MuJoCo link-pair
    distances used by ``scene_scan`` (``mj_geomDistance``) and performs a
    bounded coordinate search over free-object translations within the frozen
    trust intervals (relative to the pose at the start of the call).  Each step
    picks the feasible single-axis move that maximally reduces the violation
    (number of penetrating pairs, total penetration deficit) with the smallest
    displacement; loops until no pair is below ``-tol_m`` or ``max_iters``.
    Deterministic; GT-free; zero model calls.
    """
    import mujoco

    from p2s.scene.penetration_repair import load_config, trust_allowance
    from p2s.scene.scan import _collision_geoms_by_body, _local_radius

    run_dir = Path(run_dir)
    xml = run_dir / "scene" / "scene.xml"
    objects = _load_objects(run_dir)
    start_boxes = _boxes(objects)
    params = load_config()
    trust = params["trust_interval"]
    allow: dict[str, list[float]] = {}
    anchor_offset: dict[str, list[float]] = {}
    for oid, obj in objects.items():
        allow[oid] = []
        anchor_offset[oid] = [0.0, 0.0, 0.0]
        for axis in range(3):
            half = float(start_boxes[oid]["size"][axis]) / 2.0
            coord = float(obj["pose0"]["xyz"][axis])
            if trust_anchor is not None and oid in trust_anchor:
                anchor = np.asarray(trust_anchor[oid], dtype=float)
                coord = float(anchor[axis])
                anchor_offset[oid][axis] = float(
                    obj["pose0"]["xyz"][axis] - anchor[axis])
            allow[oid].append(float(trust_allowance(coord, half, trust)))

    model = mujoco.MjModel.from_xml_path(str(xml))
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    qpos0 = np.array(data.qpos, dtype=float)
    groups = _collision_geoms_by_body(model)
    names = sorted(groups)
    radii = {g: float(_local_radius(model, g))
             for g in range(int(model.ngeom))}
    object_ids = sorted({n.split("__", 1)[0] for n in names})
    qadr: dict[str, int] = {}
    for bid in range(int(model.nbody)):
        bname = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, bid) or ""
        if "__" not in bname:
            continue
        oid = bname.split("__", 1)[0]
        if oid in object_ids and oid not in qadr and int(model.body_jntnum[bid]) > 0:
            j = int(model.body_jntadr[bid])
            if int(model.jnt_type[j]) == int(mujoco.mjtJoint.mjJNT_FREE):
                qadr[oid] = int(model.jnt_qposadr[j])

    def evaluate(deltas: Mapping[str, Sequence[float]]
                 ) -> dict[tuple[str, str], float | None]:
        data.qpos[:] = qpos0
        for oid, delta in deltas.items():
            if oid in qadr:
                data.qpos[qadr[oid]:qadr[oid] + 3] += np.asarray(delta, float)
        mujoco.mj_forward(model, data)
        centres = np.asarray(data.geom_xpos, dtype=float)
        out: dict[tuple[str, str], float | None] = {}
        for i, na in enumerate(names):
            for nb in names[i + 1:]:
                if na.split("__", 1)[0] == nb.split("__", 1)[0]:
                    # intra-object designed fits are exempt (same rule as
                    # p2s.scene.scan); the solver must not separate them.
                    continue
                best = None
                for ga in groups[na]:
                    for gb in groups[nb]:
                        if float(np.linalg.norm(centres[ga] - centres[gb])) > \
                                radii[ga] + radii[gb] + 0.5:
                            continue
                        try:
                            dist = float(mujoco.mj_geomDistance(
                                model, data, ga, gb, 0.5, None))
                        except TypeError:
                            dist = float(mujoco.mj_geomDistance(
                                model, data, ga, gb, 0.5))
                        except Exception:
                            continue
                        if best is None or dist < best:
                            best = dist
                _merge_object_pair_distance(out, na, nb, best)
        return out

    def violation(distances: Mapping[tuple[str, str], float | None]
                  ) -> tuple[int, float, float]:
        deficits = [float(-tol_m - d) for d in distances.values()
                    if d is not None and d < -tol_m]
        min_d = min([d for d in distances.values() if d is not None],
                    default=1.0)
        return len(deficits), float(sum(deficits)), float(min_d)

    deltas: dict[str, list[float]] = {oid: [0.0, 0.0, 0.0]
                                      for oid in qadr}
    distances = evaluate(deltas)
    initial_viol = violation(distances)
    steps: list[dict[str, Any]] = []
    fallback_events: list[dict[str, Any]] = []
    unfixable_seen: set[tuple[str, str]] = set()
    for it in range(int(max_iters)):
        n_viol, deficit, min_d = violation(distances)
        if n_viol == 0:
            break
        violating = sorted(
            [(pair, d) for pair, d in distances.items()
             if d is not None and d < -tol_m],
            key=lambda item: (item[1], item[0]))
        worst_pair = violating[0][0]
        best = None
        chosen_pair = None
        for pair_index, (pair, _depth) in enumerate(violating):
            pair_best = None
            for oid in pair:
                if oid not in qadr:
                    continue
                for axis in range(3):
                    for sign in (1.0, -1.0):
                        # remaining room relative to the trust anchor (the
                        # anchor is the pre-repair pose across re-solve rounds)
                        current_total = (anchor_offset[oid][axis]
                                         + deltas[oid][axis])
                        room = float(allow[oid][axis]) - current_total * sign
                        if room <= 1e-6:
                            continue
                        for frac in (1.0, 0.75, 0.5, 0.25):
                            step = sign * room * frac
                            trial = {k: list(v) for k, v in deltas.items()}
                            trial[oid][axis] += step
                            dist_t = evaluate(trial)
                            nv, df, md = violation(dist_t)
                            disp = abs(step)
                            key = (nv, df, disp)
                            # strictly reduce violations/deficit; equal
                            # (nv, deficit) neutral moves are NOT accepted.
                            if (nv, df) < (n_viol, deficit):
                                if pair_best is None or key < pair_best[0]:
                                    pair_best = (key, oid, axis, step, trial)
            if pair_best is not None:
                if pair_index > 0:
                    fallback_events.append({
                        "iter": it,
                        "skipped_worst_pair": list(worst_pair),
                        "chosen_pair": list(pair),
                    })
                    for skipped, _d in violating[:pair_index]:
                        unfixable_seen.add(skipped)
                best = pair_best
                chosen_pair = pair
                break
            if pair_index == 0:
                unfixable_seen.add(pair)
        if best is None or chosen_pair is None:
            break
        _, oid, axis, step, trial = best
        deltas = trial
        distances = evaluate(deltas)
        steps.append({"iter": it, "object_id": oid, "axis": int(axis),
                      "step_m": float(step),
                      "violations": violation(distances)[0],
                      "min_distance_m": violation(distances)[2]})
        if data.qpos is None:
            break
    final_viol = violation(distances)
    report: dict[str, Any] = {
        "stage": "phase14_p3_collision_solve_distance",
        "run_dir": str(run_dir),
        "initial_violations": initial_viol[0],
        "initial_min_distance_m": initial_viol[2],
        "final_violations": final_viol[0],
        "final_min_distance_m": final_viol[2],
        "steps": steps,
        "n_steps": len(steps),
        "deltas": deltas,
        "trust_allowances": allow,
        "trust_anchor_provided": trust_anchor is not None,
        "cumulative_from_anchor_m": {
            oid: [anchor_offset[oid][i] + deltas[oid][i] for i in range(3)]
            for oid in deltas},
        "pair_fallback": fallback_events,
        "unfixable_pairs_seen": [list(p) for p in sorted(unfixable_seen)],
        "apply": bool(apply),
    }
    if apply and steps:
        for oid, delta in deltas.items():
            if max(abs(float(v)) for v in delta) <= 1e-9:
                continue
            obj_dir = run_dir / "objects" / oid
            fit_path = obj_dir / "fit.json"
            fit = _read(fit_path)
            if fit:
                pose = dict(fit.get("pose") or {})
                pose["xyz"] = [float(pose.get("xyz", [0, 0, 0])[i])
                               + float(delta[i]) for i in range(3)]
                fit["pose"] = pose
                fit.setdefault("placement_refine", {})[
                    "phase14_collision_solve_distance"] = {
                        "xyz_delta": list(delta)}
                _write(fit_path, fit)
            facts_path = obj_dir / "facts.json"
            facts = _read(facts_path)
            bbox = facts.get("bbox") or {}
            if bbox.get("min") is not None:
                lo = np.asarray(bbox["min"], dtype=float) + np.asarray(delta)
                hi = np.asarray(bbox["max"], dtype=float) + np.asarray(delta)
                facts["bbox"] = {"min": lo.tolist(), "max": hi.tolist(),
                                 "center": ((lo + hi) / 2.0).tolist(),
                                 "size": (hi - lo).tolist()}
                _write(facts_path, facts)
        from p2s.scene.assembly import integrate

        integrate(run_dir)
    _write(run_dir / "scene" / "collision_solve_distance_report.json", report)
    return report
