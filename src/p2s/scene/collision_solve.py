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
            delta = np.asarray(report["translations_m"].get(oid, [0.0, 0.0, 0.0]))
            if float(np.linalg.norm(delta)) > 1e-9:
                facts_path = obj_dir / "facts.json"
                facts = _read(facts_path)
                bbox = facts.get("bbox") or {}
                if bbox.get("min") is not None:
                    lo = np.asarray(bbox["min"], dtype=float) + delta
                    hi = np.asarray(bbox["max"], dtype=float) + delta
                    facts["bbox"] = {"min": lo.tolist(), "max": hi.tolist(),
                                     "center": ((lo + hi) / 2.0).tolist(),
                                     "size": (hi - lo).tolist()}
                    _write(facts_path, facts)
        integrate(run_dir)
    report_path = run_dir / "scene" / "collision_solve_report.json"
    _write(report_path, report)
    return report
