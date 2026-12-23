"""Phase 9 P2: GT-free joint placement / penetration repair + intra-object repair.

Runtime decision signals are strictly GT-free (protocol v3 §4):
  * penetration: manifold3d E.6 resting-state penetrating link pairs
    (``p2s.metrics.ppen_paper.evaluate_scene(..., state_mode="rest")``);
  * measurement consistency: cumulative object displacement from the measured
    box centre relative to the trust interval
    ``min(max(0.25*|v|, 0.025), 0.5*half_size)`` plus a consistency quadratic
    penalty on that displacement;
  * adjacency offset / support: object AABB contact geometry.

No GT metric (Obj@25%, Pair@10cm, OCD) is used at run time; the F3②
"OCD does not rise after repair" check is evaluation-side (same-run before/after
comparison in the evaluator).

Repairs:
  * cross-object penetrating pairs: translate one object along the minimum AABB
    separation axis inside the trust interval, accepting only moves that lower
    the joint objective (penetration + consistency).  A pair needing more than
    the trust interval triggers a P1 measurement recheck for the object instead
    of a forced out-of-interval move;
  * intra-object link pairs: adjust the child link's joint origin in the
    authored ``program.py`` (hinge-origin offset parameter adjustment, no whole-
    object translation), rebuild the object and re-export the scene; pairs that
    cannot be adjusted by a small joint-origin offset are recorded as
    unresolved (pilot/CP1 report), never hidden.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
from pathlib import Path
from typing import Any, Mapping

import numpy as np

MAX_INTRA_OFFSET_M = 0.08


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                               default=float) + "\n", encoding="utf-8")


def _read_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _measurement_cost(move_vec: np.ndarray, trust_allowances: Mapping[str, float]
                      ) -> float:
    cost = 0.0
    for axis, name in enumerate(("x", "y", "z")):
        allowance = max(float(trust_allowances.get(name, 0.025)), 1e-6)
        ratio = abs(float(move_vec[axis])) / allowance
        if ratio > 1.0 + 1e-9:
            return float("inf")
        cost += ratio * ratio
    return float(cost)


def joint_objective(penetration_pairs: int, penetration_depth: float,
                    move_vec: np.ndarray,
                    trust_allowances: Mapping[str, float],
                    *, consistency_weight: float = 0.25) -> float:
    """GT-free scalar objective: penetration term + measurement consistency."""
    consistency = _measurement_cost(move_vec, trust_allowances)
    if not np.isfinite(consistency):
        return float("inf")
    return float(penetration_pairs + penetration_depth
                 + consistency_weight * consistency)


# --------------------------------------------------------------------------
# intra-object program joint-origin repair
# --------------------------------------------------------------------------

def rewrite_joint_origin(program_text: str, joint_name: str, axis: int,
                         delta: float) -> tuple[str, bool]:
    """Add ``delta`` to one component of ``p.joint(joint_name, origin=(..))``."""
    marker = re.search(
        r"p\.joint\(\s*[\"']" + re.escape(joint_name) + r"[\"']",
        program_text)
    if not marker:
        return program_text, False
    # Find the matching closing parenthesis of this p.joint(...) call.
    open_index = program_text.index("(", marker.start())
    depth = 0
    close_index = -1
    in_string = None
    for index in range(open_index, len(program_text)):
        ch = program_text[index]
        if in_string:
            if ch == "\\":
                continue
            if ch == in_string:
                in_string = None
            continue
        if ch in ("'", '"'):
            in_string = ch
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                close_index = index
                break
    if close_index < 0:
        return program_text, False
    call_text = program_text[open_index:close_index + 1]
    origin_match = re.search(r"origin\s*=\s*\(([^()]*)\)", call_text)
    if not origin_match:
        return program_text, False
    components = [c.strip() for c in origin_match.group(1).split(",")]
    if len(components) != 3 or axis < 0 or axis > 2:
        return program_text, False
    component = components[axis]
    if delta >= 0:
        components[axis] = f"({component}) + {delta:.6f}"
    else:
        components[axis] = f"({component}) - {abs(delta):.6f}"
    new_origin = "origin=(" + ", ".join(components) + ")"
    new_call = (call_text[:origin_match.start()] + new_origin
                + call_text[origin_match.end():])
    return (program_text[:open_index] + new_call
            + program_text[close_index + 1:]), True


def rewrite_joint_limits(program_text: str, joint_name: str,
                         lo: float, hi: float) -> tuple[str, bool]:
    """Rewrite a numeric ``limits=(a, b)`` inside ``p.joint(joint_name, ...)``."""
    marker = re.search(
        r"p\.joint\(\s*[\"']" + re.escape(joint_name) + r"[\"']",
        program_text)
    if not marker:
        return program_text, False
    open_index = program_text.index("(", marker.start())
    depth = 0
    close_index = -1
    quote = None
    for index in range(open_index, len(program_text)):
        ch = program_text[index]
        if quote:
            if ch == quote and program_text[index - 1] != "\\":
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                close_index = index
                break
    if close_index < 0:
        return program_text, False
    call_text = program_text[open_index:close_index + 1]
    match = re.search(
        r"limits\s*=\s*\(\s*([-+0-9.eE]+)\s*,\s*([-+0-9.eE]+)\s*\)",
        call_text)
    if not match:
        return program_text, False
    replacement = f"limits=({lo:.6f}, {hi:.6f})"
    new_call = call_text[:match.start()] + replacement + call_text[match.end():]
    return (program_text[:open_index] + new_call
            + program_text[close_index + 1:]), True


def _scene_joint_ranges(scene_xml: Path, object_id: str) -> dict[str, tuple[float, float]]:
    import xml.etree.ElementTree as ET

    try:
        root = ET.parse(scene_xml).getroot()
    except (ET.ParseError, OSError):
        return {}
    prefix = f"{object_id}__"
    out: dict[str, tuple[float, float]] = {}
    for joint in root.iter("joint"):
        name = str(joint.get("name") or "")
        if not name.startswith(prefix):
            continue
        if str(joint.get("type")) not in ("hinge", "slide"):
            continue
        parts = (joint.get("range") or "").split()
        if len(parts) != 2:
            continue
        try:
            out[name[len(prefix):]] = (float(parts[0]), float(parts[1]))
        except ValueError:
            continue
    return out


def _intra_pairs_for_object(scene_xml: Path, object_id: str) -> list[dict[str, Any]]:
    from p2s.metrics.ppen_paper import evaluate_scene

    try:
        result = evaluate_scene(scene_xml, state_mode="all")
    except Exception:
        return []
    out = []
    for entry in result.get("penetrating_pairs_any") or []:
        oa = str(entry.get("link_a", "")).split("::", 1)[0]
        ob = str(entry.get("link_b", "")).split("::", 1)[0]
        if oa == object_id and ob == object_id:
            out.append(entry)
    return out


def _write_xml_with_ranges(scene_xml: Path, out_xml: Path,
                           object_id: str,
                           ranges: dict[str, tuple[float, float]]) -> None:
    import xml.etree.ElementTree as ET

    tree = ET.parse(scene_xml)
    root = tree.getroot()
    prefix = f"{object_id}__"
    for joint in root.iter("joint"):
        name = str(joint.get("name") or "")
        if name.startswith(prefix):
            short = name[len(prefix):]
            if short in ranges:
                lo, hi = ranges[short]
                joint.set("range", f"{lo:.6f} {hi:.6f}")
    tree.write(out_xml, encoding="utf-8", xml_declaration=False)


def _shrink_interval(lo: float, hi: float, scale: float, q0: float = 0.0
                     ) -> tuple[float, float] | None:
    if abs(hi - lo) < 1e-9:
        return None
    if lo >= -1e-12 and hi >= -1e-12 and q0 == 0.0:
        # q0 at the lower endpoint (or both positive): shrink the upper end.
        return (lo, q0 + (hi - q0) * scale)
    if hi <= 1e-12 and lo <= 1e-12 and q0 == 0.0:
        return (q0 + (lo - q0) * scale, hi)
    return (q0 + (lo - q0) * scale, q0 + (hi - q0) * scale)


def repair_intra_sweep(run_dir: Path, object_id: str, *,
                       percent_scales: tuple[float, ...] = (0.9, 0.75, 0.6,
                                                            0.45, 0.3, 0.2, 0.1, 0.05)
                       ) -> dict[str, Any]:
    """Repair all-state intra-object self-intersection by joint-range / origin.

    GT-free geometric objective: the object must have zero intra-object
    penetrating link pairs in the E.6 all-state union.  Candidate program
    parameter adjustments:
      1. small joint-origin offset for a parent/child pair whose rest AABBs
         overlap (<= 0.08 m; away from the parent);
      2. joint-range narrowing: shrink one (or all) joint ranges around q0
         just enough that the sweep no longer intersects the object itself.
    Each accepted adjustment is written back to ``program.py`` and rebuilt;
    the original vs repaired limits are recorded (articulation range change
    disclosed).
    """
    import tempfile

    from p2s.metrics.ppen_paper import evaluate_scene

    object_dir = run_dir / "objects" / object_id
    xml = run_dir / "scene" / "scene.xml"
    program_path = object_dir / "program.py"
    if not program_path.exists() or not xml.exists():
        return {"repaired": False, "reason": "missing_program_or_scene"}
    before_pairs = _intra_pairs_for_object(xml, object_id)
    if not before_pairs:
        return {"repaired": False, "reason": "no_intra_pairs",
                "already_clean": True}
    original_program = program_path.read_text(encoding="utf-8")
    ranges = _scene_joint_ranges(xml, object_id)
    attempts: list[dict[str, Any]] = []

    def try_ranges(candidate: dict[str, tuple[float, float]],
                   label: str) -> bool:
        with tempfile.TemporaryDirectory(prefix="p9_sweep_") as tmp:
            probe = Path(tmp) / "scene.xml"
            _write_xml_with_ranges(xml, probe, object_id, candidate)
            # evaluate_scene resolves meshdir relative to the XML's parent, so
            # write the probe beside scene.xml instead via a temporary name.
            probe_real = xml.parent / f".sweep_probe_{object_id}.xml"
            _write_xml_with_ranges(xml, probe_real, object_id, candidate)
            try:
                remaining = _intra_pairs_for_object(probe_real, object_id)
            finally:
                try:
                    probe_real.unlink()
                except OSError:
                    pass
        attempts.append({"candidate": label, "remaining_pairs": len(remaining)})
        if remaining:
            return False
        # Apply the candidate to program.py.
        text = original_program
        ok_all = True
        for joint_name, (lo, hi) in candidate.items():
            old = ranges.get(joint_name)
            if old is not None and abs(old[0] - lo) < 1e-9 and abs(old[1] - hi) < 1e-9:
                continue
            text, ok = rewrite_joint_limits(text, joint_name, lo, hi)
            if not ok:
                ok_all = False
                break
        if not ok_all:
            attempts[-1]["apply_error"] = "program_limits_not_rewritable"
            return False
        program_path.write_text(text, encoding="utf-8")
        if not _rebuild_object(run_dir, object_id):
            program_path.write_text(original_program, encoding="utf-8")
            attempts[-1]["apply_error"] = "rebuild_failed"
            return False
        from p2s.scene.assembly import export_scene

        export_scene(run_dir)
        return True

    # Candidate 1: joint-origin offsets for parent-child rest AABB overlaps.
    child_map = _object_body_child_map(run_dir, object_id)
    source_links = []
    for entry in before_pairs:
        la = str(entry.get("link_a", "")).split("::", 1)[-1]
        lb = str(entry.get("link_b", "")).split("::", 1)[-1]
        la = la[len(object_id) + 2:] if la.startswith(object_id + "__") else la
        lb = lb[len(object_id) + 2:] if lb.startswith(object_id + "__") else lb
        source_links.append((la, lb))
    for la, lb in sorted(set(source_links)):
        result = repair_intra_object(run_dir, object_id, la, lb)
        if result.get("repaired"):
            if not _intra_pairs_for_object(xml, object_id):
                return {"repaired": True,
                        "type": "intra_object_joint_origin_offset",
                        "object_id": object_id, "action": result,
                        "attempts": attempts,
                        "before_pairs": len(before_pairs),
                        "after_pairs": 0}
    # Candidate 2: joint-range narrowing (single joint, then all joints).
    if ranges and any(abs(hi - lo) > 1e-9 for lo, hi in ranges.values()):
        for joint_name, (lo, hi) in ranges.items():
            for scale in percent_scales:
                interval = _shrink_interval(lo, hi, scale)
                if interval is None:
                    continue
                candidate = dict(ranges)
                candidate[joint_name] = interval
                if try_ranges(candidate, f"{joint_name}:scale={scale}"):
                    return {"repaired": True,
                            "type": "intra_object_joint_limit_narrowing",
                            "object_id": object_id,
                            "joint": joint_name,
                            "limits_before": {"lo": lo, "hi": hi},
                            "limits_after": {"lo": interval[0], "hi": interval[1]},
                            "scale": scale,
                            "attempts": attempts,
                            "before_pairs": len(before_pairs),
                            "after_pairs": 0,
                            "note": ("joint range narrowed to the collision-free "
                                     "interval around q0 (articulation range "
                                     "change disclosed)")}
        for scale in percent_scales:
            candidate = {}
            for joint_name, (lo, hi) in ranges.items():
                interval = _shrink_interval(lo, hi, scale)
                candidate[joint_name] = interval if interval else (lo, hi)
            if try_ranges(candidate, f"all:scale={scale}"):
                return {"repaired": True,
                        "type": "intra_object_joint_limit_narrowing_all",
                        "object_id": object_id,
                        "limits_before": {k: {"lo": v[0], "hi": v[1]}
                                          for k, v in ranges.items()},
                        "limits_after": {k: {"lo": v[0], "hi": v[1]}
                                         for k, v in candidate.items()},
                        "scale": scale,
                        "attempts": attempts,
                        "before_pairs": len(before_pairs),
                        "after_pairs": 0,
                        "note": ("all joint ranges narrowed to a collision-free "
                                 "scale (articulation range change disclosed)")}
    program_path.write_text(original_program, encoding="utf-8")
    return {"repaired": False,
            "reason": "no_collision_free_joint_range_or_origin",
            "object_id": object_id,
            "before_pairs": len(before_pairs),
            "attempts": attempts[-8:]}


def _object_body_child_map(run_dir: Path, object_id: str) -> dict[str, dict[str, Any]]:
    """Map child body name -> joint name / parent body from object.xml."""
    import xml.etree.ElementTree as ET

    path = run_dir / "objects" / object_id / "object.xml"
    if not path.exists():
        return {}
    out: dict[str, dict[str, Any]] = {}
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError:
        return {}
    world = root.find("worldbody")
    if world is None:
        return {}

    def walk(body: ET.Element, parent: str | None) -> None:
        name = body.get("name") or ""
        joint = body.find("joint")
        if joint is not None and parent is not None:
            out[name] = {"parent": parent, "joint": joint.get("name"),
                         "type": joint.get("type"),
                         "axis": joint.get("axis"),
                         "pos": body.get("pos")}
        for child in body.findall("body"):
            walk(child, name)

    for body in world.findall("body"):
        walk(body, None)
    return out


def _link_aabb_world(xml_path: Path, object_id: str, link_name: str
                     ) -> dict[str, list[float]] | None:
    """World AABB of one link's collision geoms in a scene.xml."""
    import mujoco

    model = mujoco.MjModel.from_xml_path(str(xml_path))
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    lo = np.full(3, np.inf)
    hi = np.full(3, -np.inf)
    found = False
    for geom_id in range(int(model.ngeom)):
        body_id = int(model.geom_bodyid[geom_id])
        body = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, body_id) or ""
        if body != f"{object_id}__{link_name}" and body != link_name:
            continue
        aabb = np.asarray(model.geom_aabb[geom_id], dtype=float)
        local_lo = aabb[:3] - aabb[3:]
        local_hi = aabb[:3] + aabb[3:]
        corners = np.asarray([[x, y, z] for x in (local_lo[0], local_hi[0])
                              for y in (local_lo[1], local_hi[1])
                              for z in (local_lo[2], local_hi[2])])
        rotation = np.asarray(data.geom_xmat[geom_id], dtype=float).reshape(3, 3)
        world = corners @ rotation.T + np.asarray(data.geom_xpos[geom_id], dtype=float)
        lo = np.minimum(lo, world.min(axis=0))
        hi = np.maximum(hi, world.max(axis=0))
        found = True
    if not found:
        return None
    return {"min": lo.tolist(), "max": hi.tolist(), "center": ((lo + hi) / 2).tolist(),
            "size": (hi - lo).tolist()}


def _rebuild_object(run_dir: Path, object_id: str) -> bool:
    from p2s.mcp_server.backend import RealBackend
    from p2s.physics_export.export import export_asset

    object_dir = run_dir / "objects" / object_id
    try:
        backend = RealBackend()
        backend.build(object_dir)
        export_asset(object_dir)
        return True
    except Exception:
        return False


def repair_intra_object(run_dir: Path, object_id: str, link_a: str, link_b: str, *,
                        margin_m: float = 0.004) -> dict[str, Any]:
    """Try a joint-origin offset on ``program.py`` for an intra-object pair."""
    object_dir = run_dir / "objects" / object_id
    child_map = _object_body_child_map(run_dir, object_id)
    la, lb = link_a, link_b
    # link names in ppen_paper details are body names without the object prefix
    # when unique; normalise both spellings.
    for name in list(child_map):
        if la.startswith(f"{object_id}__"):
            la = la.split("__", 1)[1]
        if lb.startswith(f"{object_id}__"):
            lb = lb.split("__", 1)[1]
    child, parent = None, None
    if la in child_map and child_map[la]["parent"] == lb:
        child, parent = la, lb
    elif lb in child_map and child_map[lb]["parent"] == la:
        child, parent = lb, la
    if child is None:
        return {"repaired": False, "reason": "no_parent_child_joint_between_links",
                "child_map": sorted(child_map)}
    info = child_map[child]
    if info.get("type") != "hinge":
        return {"repaired": False, "reason": f"joint_type_{info.get('type')}_unsupported"}
    box_a = _link_aabb_world(run_dir / "scene" / "scene.xml", object_id, la)
    box_b = _link_aabb_world(run_dir / "scene" / "scene.xml", object_id, lb)
    if not box_a or not box_b:
        return {"repaired": False, "reason": "missing_link_aabb"}
    lo = np.maximum(np.asarray(box_a["min"]), np.asarray(box_b["min"]))
    hi = np.minimum(np.asarray(box_a["max"]), np.asarray(box_b["max"]))
    overlap = hi - lo
    if not np.any(overlap > 0):
        return {"repaired": False, "reason": "aabb_disjoint"}
    axis = int(np.argmin(overlap))
    needed = float(overlap[axis]) + float(margin_m)
    if needed > MAX_INTRA_OFFSET_M:
        return {"repaired": False, "reason": "joint_origin_offset_exceeds_bound",
                "needed_m": needed, "axis": axis}
    # Direction: move the child outward, away from the parent box centre along
    # the separation axis.
    parent_center = np.asarray((box_a if la == parent else box_b)["center"])
    child_center = np.asarray((box_a if la == child else box_b)["center"])
    direction = 1.0 if child_center[axis] >= parent_center[axis] else -1.0
    # Child body quat is identity in the object programs (checked by reading
    # the body pos in object.xml); world axis == parent local axis for root.
    program_path = object_dir / "program.py"
    if not program_path.exists():
        return {"repaired": False, "reason": "program.py_missing"}
    text = program_path.read_text(encoding="utf-8")
    joint_name = str(info["joint"])
    delta = direction * needed
    new_text, ok = rewrite_joint_origin(text, joint_name, axis, delta)
    if not ok:
        return {"repaired": False, "reason": "program_joint_origin_not_rewritable",
                "joint": joint_name}
    backup = text
    program_path.write_text(new_text, encoding="utf-8")
    if not _rebuild_object(run_dir, object_id):
        program_path.write_text(backup, encoding="utf-8")
        return {"repaired": False, "reason": "rebuild_failed", "joint": joint_name}
    return {
        "repaired": True,
        "type": "intra_object_joint_origin_offset",
        "object_id": object_id,
        "joint": joint_name,
        "links": [la, lb],
        "axis": ("x", "y", "z")[axis],
        "delta_m": float(delta),
        "needed_m": needed,
        "program_updated": True,
        "note": "child link joint origin offset (hinge parameter adjustment); "
                "no whole-object translation",
    }


def repair_scene(run_dir: str | Path, out_dir: str | Path, *,
                 max_iterations: int = 60, margin_m: float = 0.004,
                 consistency_weight: float = 0.25) -> dict[str, Any]:
    """Run GT-free joint repair on a scene run; writes ledger + returns it."""
    from p2s.metrics.ppen_paper import evaluate_scene
    from p2s.scene.assembly import export_scene
    from p2s.scene.penetration_repair import (_load_pose, _set_pose,
                                              load_config, trust_allowance,
                                              world_object_boxes)

    run_dir = Path(run_dir)
    out_dir = Path(out_dir)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    shutil.copytree(run_dir, out_dir,
                    ignore=shutil.ignore_patterns("evaluation", "derived",
                                                  "_boundary_eval_renders"))
    cfg = load_config()
    trust = cfg.get("trust_interval", {
        "relative": 0.25, "floor_m": 0.025, "half_size_cap_fraction": 0.5})
    objects_dir = out_dir / "objects"
    # Per-object measurement anchor (GT-free: measured facts box centre) and
    # trust allowances.
    anchors: dict[str, np.ndarray] = {}
    allowances: dict[str, dict[str, float]] = {}
    facts_boxes: dict[str, dict[str, Any]] = {}
    for obj_dir in sorted(p for p in objects_dir.iterdir() if p.is_dir()):
        facts = _read_json(obj_dir / "facts.json")
        bbox = facts.get("bbox") or {}
        center = bbox.get("center")
        size = bbox.get("size")
        if center is None or size is None:
            continue
        anchors[obj_dir.name] = np.asarray(center, dtype=float)
        facts_boxes[obj_dir.name] = bbox
        allowances[obj_dir.name] = {
            axis: float(trust_allowance(float(center[i]), float(size[i]) / 2.0, trust))
            for i, axis in enumerate(("x", "y", "z"))}
    xml = out_dir / "scene" / "scene.xml"
    if not xml.exists():
        export_scene(out_dir)
    before = evaluate_scene(xml, state_mode="rest")
    moves: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []
    remeasure_triggered: list[dict[str, Any]] = []
    started = time.monotonic()
    current = before
    for iteration in range(1, int(max_iterations) + 1):
        details = (current.get("rest") or {}).get("details") or []
        if not details:
            break
        boxes = world_object_boxes(out_dir / "scene" / "scene.xml")
        changed = False
        seen_pairs: set[tuple[str, str]] = set()
        for detail in details:
            oa = str(detail.get("object_a") or str(detail.get("link_a", "")).split("::", 1)[0])
            ob = str(detail.get("object_b") or str(detail.get("link_b", "")).split("::", 1)[0])
            link_a = str(detail.get("link_a", "")).split("::", 1)[-1]
            link_b = str(detail.get("link_b", "")).split("::", 1)[-1]
            if oa == ob:
                key = ("intra", oa, link_a, link_b)
                if key in seen_pairs:
                    continue
                seen_pairs.add(key)
                result = repair_intra_object(out_dir, oa, link_a, link_b,
                                             margin_m=margin_m)
                if result.get("repaired"):
                    export_scene(out_dir)
                    moves.append({"iteration": iteration, **result})
                    changed = True
                else:
                    unresolved.append({"iteration": iteration, "objects": [oa],
                                       "links": [link_a, link_b],
                                       "d": detail.get("d"),
                                       "reason": result.get("reason"),
                                       **{k: v for k, v in result.items()
                                          if k not in ("repaired", "reason") and
                                          isinstance(v, (int, float, str))}})
                continue
            key = (min(oa, ob), max(oa, ob))
            if key in seen_pairs:
                continue
            seen_pairs.add(key)
            box_a, box_b = boxes.get(oa), boxes.get(ob)
            if not box_a or not box_b:
                unresolved.append({"iteration": iteration, "objects": [oa, ob],
                                   "reason": "missing_object_box"})
                continue
            lo = np.maximum(box_a["min"], box_b["min"])
            hi = np.minimum(box_a["max"], box_b["max"])
            overlap = hi - lo
            if not np.any(overlap > 0):
                unresolved.append({"iteration": iteration, "objects": [oa, ob],
                                   "reason": "separating_axis_not_in_aabb_overlap",
                                   "d": detail.get("d")})
                continue
            axis = int(np.argmin(overlap))
            needed = float(overlap[axis]) + float(margin_m)
            ca = np.asarray(box_a["center"], dtype=float)
            cb = np.asarray(box_b["center"], dtype=float)
            sign = 1.0 if ca[axis] >= cb[axis] else -1.0
            candidates = []
            for oid, direction in ((oa, sign), (ob, -sign)):
                if oid not in anchors:
                    continue
                object_dir = objects_dir / oid
                pose = _load_pose(object_dir)
                pos = np.asarray(pose["xyz"], dtype=float)
                current_offset = pos - anchors[oid]
                move_dir = np.zeros(3)
                move_dir[axis] = direction
                # Largest move within the remaining trust allowance.
                allow_vec = np.asarray([allowances[oid]["x"],
                                        allowances[oid]["y"],
                                        allowances[oid]["z"]]) - current_offset
                remaining = float(allow_vec[axis] * direction)
                move = min(needed, max(0.0, remaining))
                if move > 1e-6:
                    new_offset = current_offset + move_dir * move
                    cost_before = _measurement_cost(current_offset, allowances[oid])
                    cost_after = _measurement_cost(new_offset, allowances[oid])
                    if np.isfinite(cost_after):
                        objective = joint_objective(
                            1, float(detail.get("d") or 0.0), new_offset,
                            allowances[oid], consistency_weight=consistency_weight)
                        candidates.append({
                            "object_id": oid, "move": move,
                            "pos": pos + move_dir * move,
                            "new_offset": new_offset, "cost_before": cost_before,
                            "cost_after": cost_after, "objective": objective,
                            "full": move >= needed - 1e-9,
                        })
            if not candidates:
                unresolved.append({
                    "iteration": iteration, "objects": [oa, ob],
                    "reason": "trust_interval_exceeded",
                    "needed_m": needed, "d": detail.get("d"),
                    "action": "remeasure_queued"})
                for oid in (oa, ob):
                    remeasure_triggered.append({
                        "iteration": iteration, "object_id": oid,
                        "paired_with": ob if oid == oa else oa,
                        "needed_m": needed, "reason": "trust_interval_exceeded"})
                    obj_dir = objects_dir / oid
                    if (obj_dir / "evidence" / "depth").is_dir():
                        try:
                            from p2s.measurement.recheck import remeasure_object_dir

                            report = remeasure_object_dir(obj_dir)
                            if report.get("rechecked"):
                                new_center = ((report.get("after_bbox") or {}).get("center"))
                                if new_center is not None:
                                    anchors[oid] = np.asarray(new_center, dtype=float)
                                    allowances[oid] = {
                                        axis_name: float(trust_allowance(
                                            float(new_center[i]),
                                            float(((report.get("after_bbox") or {}).get(
                                                "size") or [0.1, 0.1, 0.1])[i]) / 2.0,
                                            trust))
                                        for i, axis_name in enumerate(("x", "y", "z"))}
                                    remeasure_triggered[-1]["rechecked"] = True
                        except Exception as exc:
                            remeasure_triggered[-1]["error"] = (
                                f"{type(exc).__name__}: {exc}")
                continue
            # Pick the candidate with the lowest joint objective (prefer full
            # resolution, then lower consistency displacement).
            candidates.sort(key=lambda item: (
                not item["full"], item["objective"], item["cost_after"]))
            best = candidates[0]
            object_dir = objects_dir / best["object_id"]
            pose = _load_pose(object_dir)
            pose["xyz"] = [float(v) for v in best["pos"]]
            _set_pose(object_dir, pose, "phase9_p2_joint_repair")
            moves.append({
                "iteration": iteration,
                "type": "cross_object_translation",
                "object_id": best["object_id"],
                "paired_with": ob if best["object_id"] == oa else oa,
                "axis": ("x", "y", "z")[axis],
                "delta_m": float(best["move"] * (sign if best["object_id"] == oa else -sign)),
                "needed_m": needed,
                "full_resolution": bool(best["full"]),
                "consistency_cost_before": best["cost_before"],
                "consistency_cost_after": best["cost_after"],
                "objective": best["objective"],
                "d": detail.get("d"),
            })
            export_scene(out_dir)
            changed = True
            break  # re-evaluate scene after one move
        if not changed:
            break
        current = evaluate_scene(xml, state_mode="rest")
    after = evaluate_scene(xml, state_mode="rest")
    # Phase 9 P2 sweep pre-pass: fix all-state intra-object self-intersection
    # objects via joint-origin offset / joint-range narrowing (GT-free).
    sweep_repairs: list[dict[str, Any]] = []
    sweep_checked: set[str] = set()
    for _sweep_round in range(2):
        intra_objects: set[str] = set()
        try:
            all_state = evaluate_scene(xml, state_mode="all")
            for entry in all_state.get("penetrating_pairs_any") or []:
                oa = str(entry.get("link_a", "")).split("::", 1)[0]
                ob = str(entry.get("link_b", "")).split("::", 1)[0]
                if oa and oa == ob:
                    intra_objects.add(oa)
        except Exception as exc:
            unresolved.append({"iteration": "sweep", "reason": "all_state_eval_failed",
                               "error": f"{type(exc).__name__}: {exc}"})
            break
        remaining = sorted(intra_objects - sweep_checked)
        if not remaining:
            break
        progress = False
        for oid in remaining:
            sweep_checked.add(oid)
            sweep_result = repair_intra_sweep(out_dir, oid)
            sweep_repairs.append(sweep_result)
            if sweep_result.get("repaired"):
                progress = True
                moves.append({"iteration": "sweep",
                              "type": sweep_result.get("type"),
                              "object_id": oid,
                              "joint": sweep_result.get("joint"),
                              "limits_before": sweep_result.get("limits_before"),
                              "limits_after": sweep_result.get("limits_after"),
                              "scale": sweep_result.get("scale"),
                              "note": sweep_result.get("note")})
            elif not sweep_result.get("already_clean"):
                unresolved.append({"iteration": "sweep", "objects": [oid],
                                   "reason": sweep_result.get("reason"),
                                   "type": sweep_result.get("type"),
                                   "attempts": sweep_result.get("attempts")})
        if not progress:
            break
    ledger = {
        "tool": "p2s.scene.joint_repair",
        "source_run": str(run_dir),
        "out_dir": str(out_dir),
        "runtime_constraints": "GT-free (penetration + measurement consistency + trust interval)",
        "objective": "penetration_pairs + penetration_depth + "
                     f"{consistency_weight}*consistency_quadratic",
        "before": {
            "ppen_percent": before.get("ppen_percent"),
            "object_pair_percent": before.get("object_pair_percent"),
            "penetrating_objects_rest": before.get("penetrating_objects_rest"),
            "n_penetrating_objects": len(before.get("penetrating_objects_rest") or []),
        },
        "after": {
            "ppen_percent": after.get("ppen_percent"),
            "object_pair_percent": after.get("object_pair_percent"),
            "penetrating_objects_rest": after.get("penetrating_objects_rest"),
            "n_penetrating_objects": len(after.get("penetrating_objects_rest") or []),
        },
        "moves": moves,
        "n_moves": len(moves),
        "sweep_repairs": sweep_repairs,
        "n_sweep_repairs": sum(1 for r in sweep_repairs if r.get("repaired")),
        "unresolved": unresolved,
        "n_unresolved": len(unresolved),
        "remeasure_triggered": remeasure_triggered,
        "wall_seconds": round(time.monotonic() - started, 2),
        "model_calls": 0,
    }
    _write_json(out_dir / "joint_repair_ledger.json", ledger)
    return ledger
