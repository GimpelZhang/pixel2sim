"""Phase 7 P3: scene-level overlap de-duplication and penetration repair.

Governance (plan P3):

1. **Duplicate instances** - objects whose measured centres coincide are no
   longer simply all retained.  Cross-view evidence (observed mask + depth
   points) decides:
   * merge into one (same instance observed twice): the lowest-support copies
     are dropped (``object.xml`` renamed to ``object.xml.merged``);
   * separate placements (multi-peak evidence): each instance is moved to its
     own evidence peak;
   * otherwise the duplicate is downgraded to untrusted and removed from the
     scene (``object.xml.unmeasured``) with an issue-ledger entry.
2. **Penetration repair** - for every penetrating checked pair, compute the
   minimum axis-aligned separation and move the object(s) along that axis
   within the trust interval
   ``|delta| <= min(max(0.25 * |v|, 0.025), 0.5 * half_size)`` where ``v`` is
   the adjusted centre coordinate (or half-size) in world metres.  Box
   primitives may instead shrink along the axis inside the same interval.
   Support/wall/table-top contact takes priority; a pair that cannot be
   separated inside the trust interval is downgraded to untrusted in the issue
   ledger.  Every repair verdict is evaluated through ``scene_scan`` and the
   single unified C5 predicate (``p2s.metrics.c5``).
"""

from __future__ import annotations

import json
import math
import os
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG = ROOT / "configs" / "penetration_repair.yaml"
DEFAULT_GATES = ROOT / "configs" / "scene_gates.yaml"

DEFAULT_PARAMS = {
    "trust_interval": {"relative": 0.25, "floor_m": 0.025,
                       "half_size_cap_fraction": 0.5},
    "penetration": {"margin_m": 0.004, "max_iterations": 24},
    "duplicates": {"center_merge_m": 0.05, "min_evidence_points": 30,
                   "peak_separation_m": 0.08, "merge_aabb_iou": 0.50,
                   "max_peaks": 4},
    "repair": {"protect_support": True, "allow_size_shrink": True,
               "unmeasured_action": "rename"},
}


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    import yaml

    target = Path(path) if path else DEFAULT_CONFIG
    params = {key: dict(value) for key, value in DEFAULT_PARAMS.items()}
    if target.exists():
        data = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
        for key, value in data.items():
            if isinstance(value, dict) and key in params:
                params[key].update(value)
            elif key not in ("schema_version",):
                params[key] = value
    return params


def peen_tolerance(path: str | Path | None = None) -> float:
    import yaml

    target = Path(path) if path else DEFAULT_GATES
    if target.exists():
        try:
            data = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
            return float(data.get("penetration_tol_m", 0.002))
        except Exception:
            pass
    return 0.002


# --------------------------------------------------------------------------
# geometry helpers
# --------------------------------------------------------------------------

def _body_object_map(xml: str | Path) -> dict[str, str]:
    import mujoco

    model = mujoco.MjModel.from_xml_path(str(xml))
    mapping = {}
    for body_id in range(model.nbody):
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, body_id) or ""
        if "__" in name:
            mapping[name] = name.split("__", 1)[0]
    return mapping


def world_object_boxes(xml: str | Path) -> dict[str, dict[str, Any]]:
    import mujoco

    model = mujoco.MjModel.from_xml_path(str(xml))
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    boxes: dict[str, dict[str, Any]] = {}
    for geom_id in range(model.ngeom):
        body_id = int(model.geom_bodyid[geom_id])
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, body_id) or ""
        if "__" not in name:
            continue
        object_id = name.split("__", 1)[0]
        aabb = np.asarray(model.geom_aabb[geom_id], dtype=float)
        local_lo = aabb[:3] - aabb[3:]
        local_hi = aabb[:3] + aabb[3:]
        corners = np.asarray([[x, y, z]
                              for x in (local_lo[0], local_hi[0])
                              for y in (local_lo[1], local_hi[1])
                              for z in (local_lo[2], local_hi[2])])
        rotation = np.asarray(data.geom_xmat[geom_id], dtype=float).reshape(3, 3)
        world = corners @ rotation.T + np.asarray(data.geom_xpos[geom_id])
        if object_id not in boxes:
            boxes[object_id] = {"min": world.min(axis=0),
                                "max": world.max(axis=0)}
        else:
            boxes[object_id]["min"] = np.minimum(boxes[object_id]["min"],
                                                 world.min(axis=0))
            boxes[object_id]["max"] = np.maximum(boxes[object_id]["max"],
                                                 world.max(axis=0))
    out = {}
    for object_id, box in boxes.items():
        lo, hi = box["min"], box["max"]
        out[object_id] = {
            "min": [float(v) for v in lo],
            "max": [float(v) for v in hi],
            "center": [float(v) for v in (lo + hi) / 2.0],
            "size": [float(v) for v in (hi - lo)],
        }
    return out


def _aabb_iou(a: Mapping[str, Any], b: Mapping[str, Any]) -> float:
    lo = np.maximum(a["min"], b["min"])
    hi = np.minimum(a["max"], b["max"])
    inter = float(np.prod(np.maximum(0.0, hi - lo)))
    va = float(np.prod(np.maximum(0.0, np.asarray(a["max"]) - a["min"])))
    vb = float(np.prod(np.maximum(0.0, np.asarray(b["max"]) - b["min"])))
    union = va + vb - inter
    return inter / union if union > 1e-12 else 0.0


def trust_allowance(value: float, half_size: float,
                    trust: Mapping[str, Any]) -> float:
    """Allowed |delta| for a world centre coordinate or half-size."""
    relative = float(trust.get("relative", 0.25))
    floor = float(trust.get("floor_m", 0.025))
    cap = float(trust.get("half_size_cap_fraction", 0.5))
    return max(0.0, min(max(relative * abs(float(value)), floor),
                        cap * abs(float(half_size))))


# --------------------------------------------------------------------------
# evidence helpers
# --------------------------------------------------------------------------

def _evidence_points(object_dir: Path) -> dict[str, Any]:
    """Back-project observed mask + depth evidence for an object."""
    mask_dir = object_dir / "evidence" / "mask"
    depth_dir = object_dir / "evidence" / "depth"
    cameras_path = object_dir / "cameras.json"
    if not (mask_dir.is_dir() and depth_dir.is_dir() and cameras_path.exists()):
        return {"points": np.zeros((0, 3)), "views": [], "pixels": 0}
    try:
        cameras = json.loads(cameras_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"points": np.zeros((0, 3)), "views": [], "pixels": 0}
    views = {str(v["name"]): v for v in cameras.get("views") or []}
    chunks = []
    used_views = []
    pixels = 0
    for mask_path in sorted(mask_dir.glob("*.npy")):
        name = mask_path.stem
        depth_path = depth_dir / f"{name}.npy"
        view = views.get(name)
        if not depth_path.exists() or view is None:
            continue
        mask = np.load(mask_path).astype(bool)
        depth = np.load(depth_path).astype(np.float64)
        if mask.shape != depth.shape:
            continue
        valid = mask & np.isfinite(depth) & (depth > 0.05)
        if not valid.any():
            continue
        k = np.asarray(view["K"], dtype=float)
        t = np.asarray(view["T_world_to_cam"], dtype=float)
        ys, xs = np.nonzero(valid)
        z = depth[ys, xs]
        cam = np.stack([(xs + 0.5 - k[0, 2]) * z / k[0, 0],
                        (ys + 0.5 - k[1, 2]) * z / k[1, 1], z], axis=1)
        world = (cam - t[:3, 3]) @ t[:3, :3]
        chunks.append(world)
        used_views.append(name)
        pixels += int(valid.sum())
    return {
        "points": np.concatenate(chunks) if chunks else np.zeros((0, 3)),
        "views": used_views,
        "pixels": pixels,
    }


def _spatial_peaks(points: np.ndarray, *, cell_m: float,
                   min_points: int, max_peaks: int
                   ) -> list[dict[str, Any]]:
    if len(points) == 0:
        return []
    keys = np.floor(points / max(cell_m, 1e-6)).astype(np.int64)
    unique, inverse, counts = np.unique(keys, axis=0, return_inverse=True,
                                        return_counts=True)
    order = np.argsort(-counts)
    peaks: list[dict[str, Any]] = []
    for index in order:
        if counts[index] < min_points:
            break
        cluster = points[inverse == index]
        center = cluster.mean(axis=0)
        if any(np.linalg.norm(center - peak["center"]) < cell_m
               for peak in peaks):
            continue
        peaks.append({"center": center.tolist(), "points": int(counts[index])})
        if len(peaks) >= max_peaks:
            break
    return peaks


# --------------------------------------------------------------------------
# duplicate instances
# --------------------------------------------------------------------------

def _object_facts_center(object_dir: Path) -> list[float] | None:
    path = object_dir / "facts.json"
    if path.exists():
        try:
            facts = json.loads(path.read_text(encoding="utf-8"))
            center = ((facts or {}).get("bbox") or {}).get("center")
            if center is not None and len(center) == 3:
                return [float(v) for v in center]
        except (OSError, ValueError):
            pass
    return None


def _set_pose(object_dir: Path, pose: dict[str, Any], source: str) -> dict[str, Any]:
    path = object_dir / "fit.json"
    payload = {}
    if path.exists():
        try:
            payload = json.loads(path.read_text(encoding="utf-8")) or {}
        except (OSError, ValueError):
            payload = {}
    payload["pose"] = pose
    payload.setdefault("source", source)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


def _load_pose(object_dir: Path) -> dict[str, Any]:
    path = object_dir / "fit.json"
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8")) or {}
            pose = data.get("pose")
            if isinstance(pose, dict):
                return {"xyz": [float(v) for v in pose.get("xyz", [0, 0, 0])],
                        "rpy": [float(v) for v in pose.get("rpy", [0, 0, 0])]}
        except (OSError, ValueError):
            pass
    return {"xyz": [0.0, 0.0, 0.0], "rpy": [0.0, 0.0, 0.0]}


def deduplicate_instances(run_dir: str | Path,
                          params: Mapping[str, Any] | None = None,
                          *, apply: bool = True) -> dict[str, Any]:
    """Detect duplicate-centre objects and merge / separate / unmeasure them."""
    params = params if params is not None else load_config()
    dup = params["duplicates"]
    run_dir = Path(run_dir)
    objects_dir = run_dir / "objects"
    if not objects_dir.is_dir():
        return {"clusters": [], "actions": [], "issues": []}
    entries = []
    for object_dir in sorted(p for p in objects_dir.iterdir() if p.is_dir()):
        if not (object_dir / "object.xml").exists():
            continue
        center = _object_facts_center(object_dir)
        if center is None:
            continue
        entries.append({"object_id": object_dir.name, "dir": object_dir,
                        "center": center})
    clusters: list[list[dict[str, Any]]] = []
    used: set[str] = set()
    threshold = float(dup.get("center_merge_m", 0.05))
    for item in entries:
        if item["object_id"] in used:
            continue
        group = [item]
        used.add(item["object_id"])
        for other in entries:
            if other["object_id"] in used:
                continue
            if float(np.linalg.norm(np.asarray(item["center"])
                                    - np.asarray(other["center"]))) < threshold:
                group.append(other)
                used.add(other["object_id"])
        if len(group) > 1:
            clusters.append(group)
    actions: list[dict[str, Any]] = []
    issues: list[dict[str, Any]] = []
    peak_sep = float(dup.get("peak_separation_m", 0.08))
    min_points = int(dup.get("min_evidence_points", 30))
    merge_iou = float(dup.get("merge_aabb_iou", 0.50))
    for group in clusters:
        evidence = {item["object_id"]: _evidence_points(item["dir"])
                    for item in group}
        combined = np.concatenate(
            [evidence[item["object_id"]]["points"] for item in group
             if len(evidence[item["object_id"]]["points"]) > 0], axis=0) \
            if any(len(evidence[item["object_id"]]["points"]) > 0
                   for item in group) else np.zeros((0, 3))
        peaks = _spatial_peaks(combined, cell_m=peak_sep,
                               min_points=max(min_points, 10),
                               max_peaks=int(dup.get("max_peaks", 4)))
        # Object world boxes for IoU-based merge decision (fallback: facts bbox).
        boxes = {}
        xml = run_dir / "scene" / "scene.xml"
        if xml.exists():
            try:
                boxes = world_object_boxes(xml)
            except ValueError as exc:
                from p2s.scene.mesh_sanitize import (is_mesh_surface_error,
                                                     sanitize_invalid_meshes)

                if not is_mesh_surface_error(exc):
                    raise
                sanitize_invalid_meshes(xml)
                boxes = world_object_boxes(xml)
        for item in group:
            if item["object_id"] in boxes:
                continue
            facts_path = item["dir"] / "facts.json"
            if not facts_path.exists():
                continue
            try:
                facts = json.loads(facts_path.read_text(encoding="utf-8"))
                bbox = (facts or {}).get("bbox") or {}
                if bbox.get("min") and bbox.get("max"):
                    lo = np.asarray(bbox["min"], dtype=float)
                    hi = np.asarray(bbox["max"], dtype=float)
                    boxes[item["object_id"]] = {
                        "min": [float(v) for v in lo],
                        "max": [float(v) for v in hi],
                        "center": [float(v) for v in (lo + hi) / 2.0],
                        "size": [float(v) for v in (hi - lo)],
                    }
            except (OSError, ValueError):
                continue
        ids = [item["object_id"] for item in group]
        same_extent = all(
            ids and _aabb_iou(boxes.get(ids[0], {}), boxes.get(i, {})) >= merge_iou
            for i in ids[1:]) if all(i in boxes for i in ids) else False
        spread = (float(np.linalg.norm(combined.max(axis=0) - combined.min(axis=0)))
                  if len(combined) else 0.0)
        decision: str
        if len(peaks) >= 2 and (not same_extent
                                or float(np.linalg.norm(
                                    np.asarray(peaks[0]["center"])
                                    - np.asarray(peaks[1]["center"]))) > peak_sep):
            decision = "separate"
        elif len(combined) >= min_points and same_extent:
            decision = "merge"
        elif same_extent:
            # No observed-mask evidence available (synthetic / box-only run):
            # coincident boxes of identical extent are one instance.
            decision = "merge"
        else:
            decision = "unmeasured"
        if decision == "merge":
            ranked = sorted(group, key=lambda item: (
                -int(evidence[item["object_id"]]["pixels"]),
                -len(evidence[item["object_id"]]["views"]),
                item["object_id"]))
            keeper = ranked[0]
            removed = []
            if apply:
                for item in ranked[1:]:
                    source = item["dir"] / "object.xml"
                    if source.exists():
                        source.rename(item["dir"] / "object.xml.merged")
                    removed.append(item["object_id"])
            actions.append({"decision": "merge", "cluster": ids,
                            "kept": keeper["object_id"],
                            "removed": removed or [item["object_id"]
                                                   for item in ranked[1:]],
                            "evidence_pixels": {
                                item["object_id"]:
                                    int(evidence[item["object_id"]]["pixels"])
                                for item in group}})
        elif decision == "separate":
            assignments = []
            for index, item in enumerate(group):
                peak = peaks[index % len(peaks)]
                target_center = np.asarray(peak["center"], dtype=float)
                pose = _load_pose(item["dir"])
                current_box = boxes.get(item["object_id"])
                if current_box is not None:
                    current_center = np.asarray(current_box["center"], dtype=float)
                    offset = current_center - np.asarray(pose["xyz"], dtype=float)
                    new_xyz = target_center - offset
                else:
                    new_xyz = np.asarray(pose["xyz"], dtype=float)
                    new_xyz[:2] = target_center[:2]
                new_pose = {"xyz": [float(v) for v in new_xyz],
                            "rpy": list(pose["rpy"])}
                if apply:
                    _set_pose(item["dir"], new_pose, "duplicate_separation")
                assignments.append({"object_id": item["object_id"],
                                    "new_pose": new_pose})
            actions.append({"decision": "separate", "cluster": ids,
                            "peaks": [peak["center"] for peak in peaks],
                            "assignments": assignments})
        else:
            removed = []
            if apply:
                for item in group:
                    source = item["dir"] / "object.xml"
                    if source.exists():
                        source.rename(item["dir"] / "object.xml.unmeasured")
                    removed.append(item["object_id"])
            actions.append({"decision": "unmeasured", "cluster": ids,
                            "removed": removed or ids,
                            "reason": "duplicate centre without cross-view "
                                      "merge/separate evidence"})
            issues.append({"kind": "duplicate_unmeasured", "objects": ids,
                           "reason": "no consistent cross-view support"})
    return {"clusters": [[item["object_id"] for item in group]
                         for group in clusters],
            "actions": actions, "issues": issues}


# --------------------------------------------------------------------------
# penetration repair
# --------------------------------------------------------------------------

def _box_geom_info(object_xml: Path) -> dict[str, Any] | None:
    """Return the single box geom of an object XML if it is a pure box."""
    try:
        root = ET.parse(str(object_xml)).getroot()
    except (OSError, ET.ParseError):
        return None
    worldbody = root.find("worldbody")
    if worldbody is None:
        return None
    bodies = list(worldbody.iter("body"))
    if len(bodies) != 1:
        return None
    geoms = [child for child in bodies[0] if child.tag == "geom"]
    if len(geoms) != 1 or geoms[0].get("type") != "box":
        return None
    geom = geoms[0]
    try:
        half = [float(v) for v in (geom.get("size") or "").split()]
        center = [float(v) for v in (geom.get("pos") or "0 0 0").split()]
    except ValueError:
        return None
    if len(half) != 3:
        return None
    return {"element_path": "worldbody/body/geom", "half": half,
            "pos": center if len(center) == 3 else [0.0, 0.0, 0.0]}


def _set_box_half(object_xml: Path, half: list[float]) -> bool:
    try:
        tree = ET.parse(str(object_xml))
    except (OSError, ET.ParseError):
        return False
    root = tree.getroot()
    worldbody = root.find("worldbody")
    if worldbody is None:
        return False
    bodies = list(worldbody.iter("body"))
    if len(bodies) != 1:
        return False
    geoms = [child for child in bodies[0] if child.tag == "geom"]
    if len(geoms) != 1 or geoms[0].get("type") != "box":
        return False
    geoms[0].set("size", " ".join(f"{float(v):.9g}" for v in half))
    ET.indent(root, space="  ")
    tree.write(object_xml, encoding="utf-8", xml_declaration=False)
    return True


def _penetrating_pairs(scan: Mapping[str, Any]) -> list[tuple[str, str]]:
    pairs = []
    for detail in scan.get("details") or []:
        oid_a = str(detail.get("body_a") or "").split("__", 1)[0]
        oid_b = str(detail.get("body_b") or "").split("__", 1)[0]
        if oid_a and oid_b and oid_a != oid_b:
            pairs.append((oid_a, oid_b))
    return pairs


def repair_penetrations(run_dir: str | Path,
                        params: Mapping[str, Any] | None = None,
                        *, apply: bool = True,
                        free_objects: set[str] | None = None
                        ) -> dict[str, Any]:
    from p2s.metrics.c5 import c5_details
    from p2s.scene.assembly import (_fixture_exemptions, export_scene,
                                    integrate)
    from p2s.scene.scan import scene_scan

    params = params if params is not None else load_config()
    run_dir = Path(run_dir)
    trust = params["trust_interval"]
    repair_cfg = params["repair"]
    margin = float(params["penetration"].get("margin_m", 0.004))
    max_iterations = int(params["penetration"].get("max_iterations", 24))
    tol = peen_tolerance()
    objects_dir = run_dir / "objects"
    if free_objects is None:
        free_path = run_dir / "scene" / "free_objects.json"
        free_objects = set()
        if free_path.exists():
            try:
                free_objects = {str(v) for v in
                                (json.loads(free_path.read_text(encoding="utf-8"))
                                 or {}).get("free_objects") or []}
            except (OSError, ValueError):
                free_objects = set()
    if apply and not (run_dir / "scene" / "plan.json").exists():
        return {"error": "scene/plan.json missing"}
    adjustments: list[dict[str, Any]] = []
    issues: list[dict[str, Any]] = []
    untrusted: set[str] = set()
    before_scan: dict[str, Any] | None = None
    xml = run_dir / "scene" / "scene.xml"
    if not xml.exists():
        if apply:
            integrate(run_dir)
        else:
            return {"error": "scene.xml missing and apply=False"}
    objects = sorted(p.name for p in objects_dir.iterdir()
                     if p.is_dir() and (p / "object.xml").exists()) \
        if objects_dir.is_dir() else []
    exempt = _fixture_exemptions(objects, free_objects)
    for iteration in range(max_iterations):
        if apply:
            integrated = integrate(run_dir)
            xml = Path(integrated["scene_xml"])
        try:
            scan = scene_scan(xml, gates=None, exempt_objects=exempt,
                              free_objects=free_objects)
        except ValueError as exc:
            from p2s.scene.mesh_sanitize import (is_mesh_surface_error,
                                                 sanitize_invalid_meshes)

            if not is_mesh_surface_error(exc):
                raise
            sanitize_invalid_meshes(xml)
            scan = scene_scan(xml, gates=None, exempt_objects=exempt,
                              free_objects=free_objects)
        if before_scan is None:
            before_scan = scan
        pairs = _penetrating_pairs(scan)
        if not pairs:
            break
        boxes = world_object_boxes(xml)
        changed = False
        for oid_a, oid_b in pairs:
            handled_key = (oid_a, oid_b) if oid_a <= oid_b else (oid_b, oid_a)
            if oid_a in untrusted or oid_b in untrusted:
                continue
            box_a = boxes.get(oid_a)
            box_b = boxes.get(oid_b)
            if box_a is None or box_b is None:
                continue
            lo = np.maximum(box_a["min"], box_b["min"])
            hi = np.minimum(box_a["max"], box_b["max"])
            overlap = hi - lo
            if np.all(overlap <= 0):
                continue
            axis = int(np.argmin(overlap))
            needed = float(overlap[axis]) + margin
            center_a = np.asarray(box_a["center"], dtype=float)
            center_b = np.asarray(box_b["center"], dtype=float)
            sign = 1.0 if center_a[axis] >= center_b[axis] else -1.0
            candidates = []
            for oid, box, direction in ((oid_a, box_a, sign),
                                        (oid_b, box_b, -sign)):
                object_dir = objects_dir / oid
                pose = _load_pose(object_dir)
                half = float(box["size"][axis]) / 2.0
                allowance = trust_allowance(pose["xyz"][axis], half, trust)
                move = min(needed, allowance)
                # Support priority: do not change the bottom z of a grounded object.
                bottom = float(box["min"][2])
                blocked = False
                if axis == 2 and repair_cfg.get("protect_support", True):
                    # moving down breaks the support contact; only upward is allowed
                    if direction < 0 and bottom <= 0.05:
                        blocked = True
                    elif bottom <= 0.05:
                        blocked = True
                if not blocked and move >= min(needed, 1e-6):
                    candidates.append({
                        "kind": "translate", "object_id": oid, "axis": axis,
                        "delta": float(direction * move), "resolved": bool(
                            move >= needed - 1e-9),
                        "allowance": float(allowance)})
                if repair_cfg.get("allow_size_shrink", True) and _box_geom_info(
                        object_dir / "object.xml") is not None:
                    shrink_allow = trust_allowance(half, half, trust)
                    shrink_need = float(overlap[axis]) + margin
                    shrink = min(shrink_need, shrink_allow)
                    if shrink > 1e-6:
                        candidates.append({
                            "kind": "shrink", "object_id": oid, "axis": axis,
                            "delta": -float(shrink), "resolved": bool(
                                shrink >= shrink_need - 1e-9),
                            "allowance": float(shrink_allow)})
            # Apply only fully resolving moves inside the trust interval; pairs
            # that cannot be resolved are downgraded to untrusted (no partial
            # moves that merely drift).
            resolving = [item for item in candidates if item["resolved"]]
            if not resolving:
                untrusted.update({oid_a, oid_b})
                issues.append({"kind": "penetration_unresolved",
                               "objects": [oid_a, oid_b], "axis": axis,
                               "overlap_m": float(overlap[axis]),
                               "reason": "no move inside trust interval"})
                continue
            choice = min(resolving, key=lambda item: abs(item["delta"])
                         / max(item["allowance"], 1e-9))
            object_dir = objects_dir / choice["object_id"]
            if choice["kind"] == "translate":
                pose = _load_pose(object_dir)
                new_xyz = list(pose["xyz"])
                new_xyz[choice["axis"]] += choice["delta"]
                if apply:
                    _set_pose(object_dir, {"xyz": new_xyz, "rpy": pose["rpy"]},
                              "penetration_repair_translate")
                adjustments.append({"iteration": iteration,
                                    "pair": [oid_a, oid_b], **choice,
                                    "new_xyz": new_xyz})
                changed = True
            else:
                info = _box_geom_info(object_dir / "object.xml")
                if info is None:
                    continue
                new_half = list(info["half"])
                new_half[choice["axis"]] = max(
                    1e-4, new_half[choice["axis"]] + choice["delta"])
                if apply:
                    _set_box_half(object_dir / "object.xml", new_half)
                adjustments.append({"iteration": iteration,
                                    "pair": [oid_a, oid_b], **choice,
                                    "new_half": new_half})
                changed = True
        if not changed:
            # Mark remaining implicated objects untrusted (ledger) and stop.
            for oid_a, oid_b in pairs:
                issues.append({"kind": "penetration_unresolved",
                               "objects": [oid_a, oid_b],
                               "reason": "pair not resolvable inside trust interval"})
                untrusted.update({oid_a, oid_b})
            break
    if apply:
        final_report = export_scene(run_dir)
        xml = run_dir / "scene" / "scene.xml"
        scan = final_report.get("scan") or {}
        interaction_mod_path = ROOT / "tools" / "phase3_interaction_test.py"
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "p3_interaction_repair", interaction_mod_path)
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(module)
        interaction = module.run(xml, free_objects=free_objects, anchored=False)
        (run_dir / "scene" / "interaction_report.json").write_text(
            json.dumps(interaction, indent=2) + "\n", encoding="utf-8")
    else:
        final_report = {"scan": scan, "passed": bool(
            scan.get("ppen_percent", 100.0) < scan.get("ppen_max_percent", 3.0))}
        scan = scene_scan(xml, gates=None, exempt_objects=exempt,
                          free_objects=free_objects)
        interaction = {"ok": None}
    ledger = {
        "schema_version": 1,
        "run_dir": str(run_dir),
        "applied": bool(apply),
        "before_scan": {key: (before_scan or {}).get(key) for key in (
            "total_pairs", "checked_pairs", "penetrating_pairs",
            "ppen_percent", "max_penetration_m")},
        "after_scan": {key: scan.get(key) for key in (
            "total_pairs", "checked_pairs", "penetrating_pairs",
            "ppen_percent", "max_penetration_m")},
        "adjustments": adjustments,
        "issues": issues,
        "untrusted_objects": sorted(untrusted),
        "interaction_ok": interaction.get("ok"),
        "c5_after": c5_details(scan, interaction),
        "passed": final_report.get("passed"),
    }
    if apply:
        (run_dir / "repair_ledger.json").write_text(
            json.dumps(ledger, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8")
    return ledger


def repair_scene(run_dir: str | Path, params: Mapping[str, Any] | None = None,
                 *, apply: bool = True,
                 free_objects: set[str] | None = None) -> dict[str, Any]:
    """Run duplicate governance then penetration repair; return both ledgers."""
    params = params if params is not None else load_config()
    run_dir = Path(run_dir)
    duplicates = deduplicate_instances(run_dir, params, apply=apply) \
        if (run_dir / "scene" / "scene.xml").exists() or apply else {
            "clusters": [], "actions": [], "issues": []}
    repair = repair_penetrations(run_dir, params, apply=apply,
                                 free_objects=free_objects)
    combined = {"duplicates": duplicates, "repair": repair}
    if apply and (run_dir / "scene" / "scene.xml").exists():
        (run_dir / "repair_ledger.json").write_text(
            json.dumps(combined, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8")
    return combined
