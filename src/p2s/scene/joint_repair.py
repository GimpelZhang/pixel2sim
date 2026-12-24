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


def validate_range_evidence(evidence: Mapping[str, Any] | None,
                            joint_name: str,
                            declared: tuple[float, float],
                            feasible: tuple[float, float]) -> tuple[bool, str]:
    """CP1 hard constraint: joint-range narrowing requires explicit evidence.

    Accepted evidence formats (protocol v3 / CP1 2026-12-24):
      * ``observed_motion``: an observed joint range from observation data
        (``source`` + ``observed_range`` within the declared range);
      * ``geometric_collision_sweep``: a proof that the declared range is
        geometrically infeasible -- the sampled collision intervals and the
        maximal collision-free interval around q0 computed from the authored
        geometry (manifold3d E.6), with source, samples and both intervals.
    Anything else (including missing evidence or a bare "shrink until clean"
    result) is rejected.
    """
    if not isinstance(evidence, Mapping):
        return False, "missing_evidence"
    if str(evidence.get("joint") or "") != str(joint_name):
        return False, "evidence_joint_mismatch"
    declared_ev = evidence.get("declared_range")
    if not (isinstance(declared_ev, (list, tuple)) and len(declared_ev) == 2):
        return False, "missing_declared_range"
    try:
        d_lo, d_hi = float(declared_ev[0]), float(declared_ev[1])
    except (TypeError, ValueError):
        return False, "bad_declared_range"
    if (abs(d_lo - declared[0]) > 1e-6 or abs(d_hi - declared[1]) > 1e-6):
        return False, "declared_range_mismatch"
    if not str(evidence.get("source") or "").strip():
        return False, "missing_source"
    kind = str(evidence.get("kind") or "")
    if kind == "observed_motion":
        try:
            o_lo, o_hi = (float(v) for v in evidence.get("observed_range"))
        except (TypeError, ValueError):
            return False, "bad_observed_range"
        if o_lo < d_lo - 1e-6 or o_hi > d_hi + 1e-6 or o_lo > o_hi:
            return False, "observed_range_outside_declared"
        if abs(o_lo - feasible[0]) > 1e-6 or abs(o_hi - feasible[1]) > 1e-6:
            return False, "feasible_interval_does_not_match_observed_range"
        return True, "ok_observed_motion"
    if kind == "geometric_collision_sweep":
        intervals = evidence.get("collision_intervals")
        if not isinstance(intervals, list) or not intervals:
            return False, "missing_collision_intervals"
        for interval in intervals:
            if not isinstance(interval, (list, tuple)) or len(interval) != 2:
                return False, "bad_collision_interval"
            i_lo, i_hi = float(interval[0]), float(interval[1])
            if i_lo < d_lo - 1e-6 or i_hi > d_hi + 1e-6 or i_lo > i_hi:
                return False, "collision_interval_outside_declared"
        try:
            res_lo, res_hi = (float(v) for v in evidence.get("feasible_interval_around_q0"))
            frac = float(evidence.get("infeasible_fraction"))
            samples = int(evidence.get("samples_per_joint") or 0)
        except (TypeError, ValueError):
            return False, "bad_geometric_evidence"
        if samples < 33:
            return False, "insufficient_sweep_samples"
        if frac <= 0.0:
            return False, "no_infeasibility_proof"
        if abs(res_lo - feasible[0]) > 1e-6 or abs(res_hi - feasible[1]) > 1e-6:
            return False, "feasible_interval_mismatch"
        if str(evidence.get("method") or "") != "manifold3d_E6_sweep":
            return False, "method_not_manifold3d_E6_sweep"
        return True, "ok_geometric_proof"
    return False, "unknown_evidence_kind"


def apply_range_narrowing(program_text: str, joint_name: str,
                          declared: tuple[float, float],
                          feasible: tuple[float, float],
                          evidence: Mapping[str, Any] | None
                          ) -> tuple[str, bool, str]:
    """Rewrite joint limits only when CP1-valid evidence supports the change."""
    if not (declared[0] <= feasible[0] <= feasible[1] <= declared[1]):
        return program_text, False, "feasible_interval_outside_declared"
    ok, reason = validate_range_evidence(evidence, joint_name, declared, feasible)
    if not ok:
        return program_text, False, reason
    new_text, rewritten = rewrite_joint_limits(
        program_text, joint_name, feasible[0], feasible[1])
    if not rewritten:
        return program_text, False, "program_limits_not_rewritable"
    return new_text, True, reason


def _sweep_collision_evidence(scene_xml: Path, object_id: str,
                              joint: dict[str, Any], *,
                              samples: int = 65) -> dict[str, Any] | None:
    """Compute geometric E.6 sweep collision intervals for one joint.

    Returns ``None`` when there is no collision in the declared range.  The
    result is evidence for ``validate_range_evidence`` (kind
    ``geometric_collision_sweep``).
    """
    from p2s.metrics.ppen_paper import (SceneLinks, _evaluate_pairs,
                                        all_link_pairs)

    scene = SceneLinks(scene_xml)
    pairs = [pair for pair in all_link_pairs(scene)
             if pair[0].split("::", 1)[0] == object_id
             and pair[1].split("::", 1)[0] == object_id]
    if not pairs:
        return None
    joint_full_name = str(joint.get("name") or "")
    # Resolve the SceneLinks joint entry (names match scene.xml joint names).
    entry = next((j for j in scene.joints.get(object_id, [])
                  if str(j.get("name")) == joint_full_name), None)
    if entry is None:
        return None
    prefix = f"{object_id}__"
    joint_name = (joint_full_name[len(prefix):]
                  if joint_full_name.startswith(prefix) else joint_full_name)
    lo, hi = float(entry["low"]), float(entry["high"])
    if hi - lo <= 1e-9:
        return None
    grid = np.linspace(lo, hi, int(samples))
    colliding = []
    for value in grid:
        scene.reset_qpos()
        scene.data.qpos[int(entry["qposadr"])] = float(value)
        scene.forward()
        rots, poss = scene.body_poses()
        cache = scene.world_manifolds(rots, poss)
        result = _evaluate_pairs(scene, pairs, world_cache=cache)
        colliding.append(bool(result.get("penetrating_link_pairs")))
    if not any(colliding):
        return None
    step = float(hi - lo) / float(max(1, int(samples) - 1))
    # Collision intervals on the sample grid (open-ended conservative bounds).
    intervals: list[list[float]] = []
    start_index = None
    for index, flag in enumerate(colliding):
        if flag and start_index is None:
            start_index = index
        elif not flag and start_index is not None:
            intervals.append([float(grid[start_index]), float(grid[index - 1])])
            start_index = None
    if start_index is not None:
        intervals.append([float(grid[start_index]), float(grid[-1])])
    # Maximal collision-free interval containing q0=0, shrunk by one grid step
    # on each side touching a collision interval (conservative boundary).
    q0 = 0.0
    # Find nearest colliding index below/above q0 in grid.
    below = [float(grid[i]) for i, flag in enumerate(colliding)
             if flag and grid[i] < q0 - 1e-12]
    above = [float(grid[i]) for i, flag in enumerate(colliding)
             if flag and grid[i] > q0 + 1e-12]
    at_zero = any(flag and abs(grid[i] - q0) <= 1e-12
                  for i, flag in enumerate(colliding))
    if at_zero:
        return {
            "kind": "geometric_collision_sweep",
            "method": "manifold3d_E6_sweep",
            "joint": joint_name,
            "declared_range": [lo, hi],
            "collision_intervals": intervals,
            "feasible_interval_around_q0": [q0, q0],
            "infeasible_fraction": sum(colliding) / len(colliding),
            "samples_per_joint": int(samples),
            "source": f"manifold3d E.6 sweep of {object_id} authored geometry",
            "collides_at_rest": True,
        }
    feasible_lo = (max(below) + step) if below else lo
    feasible_hi = (min(above) - step) if above else hi
    feasible_lo = max(lo, min(feasible_lo, q0))
    feasible_hi = min(hi, max(feasible_hi, q0))
    return {
        "kind": "geometric_collision_sweep",
        "method": "manifold3d_E6_sweep",
        "joint": joint_name,
        "declared_range": [lo, hi],
        "collision_intervals": intervals,
        "feasible_interval_around_q0": [float(feasible_lo), float(feasible_hi)],
        "infeasible_fraction": float(sum(colliding) / len(colliding)),
        "samples_per_joint": int(samples),
        "source": f"manifold3d E.6 sweep of {object_id} authored geometry",
        "collides_at_rest": False,
    }


def repair_intra_sweep(run_dir: Path, object_id: str, *,
                       allow_range_narrowing: bool = True) -> dict[str, Any]:
    """Repair all-state intra-object self-intersection (CP1-compliant).

    1. joint-origin offset <= 0.08 m for parent-child rest AABB overlap;
    2. joint-range narrowing ONLY with CP1 evidence
       (``geometric_collision_sweep`` proof computed from the authored
       geometry, recorded before/after with the collision intervals);
       without evidence the sweep failure is kept and reported honestly
       (range=prior convention, never an un-evidenced shrink).
    """
    import xml.etree.ElementTree as ET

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
    evidence_log: list[dict[str, Any]] = []

    # Candidate 1: joint-origin offsets for parent-child rest AABB overlaps.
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
                        "evidence": evidence_log,
                        "before_pairs": len(before_pairs),
                        "after_pairs": 0}

    # Candidate 1b: zero-range joint encoding fix.  A program joint declared
    # limits=(0, 0) (a fixed joint) is exported as range="0 0"; MuJoCo then
    # treats the joint as UNLIMITED (slide/hinge full default sweep), so the
    # E.6 sweep evaluates states far outside the declared zero range.  Encode
    # the declared zero range as a tiny limited interval so the sweep checks
    # only the declared range (evidence recorded; this is not a narrowing of a
    # declared range).
    zero_range_fixes: list[dict[str, Any]] = []
    try:
        root = ET.parse(xml).getroot()
        prefix = f"{object_id}__"
        for node in root.iter("joint"):
            full = str(node.get("name") or "")
            if not full.startswith(prefix):
                continue
            parts = (node.get("range") or "").split()
            if len(parts) != 2:
                continue
            try:
                lo, hi = float(parts[0]), float(parts[1])
            except ValueError:
                continue
            if abs(lo) > 1e-9 or abs(hi) > 1e-9:
                continue
            joint_name = full[len(prefix):]
            new_text, ok_rw = rewrite_joint_limits(
                program_path.read_text(encoding="utf-8"), joint_name,
                0.0, 1e-4)
            if not ok_rw:
                zero_range_fixes.append({"joint": joint_name,
                                         "reason": "limits_not_rewritable"})
                continue
            program_path.write_text(new_text, encoding="utf-8")
            if not _rebuild_object(run_dir, object_id):
                program_path.write_text(original_program, encoding="utf-8")
                zero_range_fixes.append({"joint": joint_name,
                                         "reason": "rebuild_failed"})
                continue
            from p2s.scene.assembly import export_scene

            export_scene(run_dir)
            zero_range_fixes.append({
                "joint": joint_name,
                "reason": "zero_range_encoding_fix",
                "declared_range_in_program": [0.0, 0.0],
                "exported_range_before": "0 0 (MuJoCo treated as unlimited)",
                "encoded_range": [0.0, 1e-4],
                "note": ("program declared a fixed joint (limits 0,0); the "
                         "exporter/MuJoCo sentinel made it unlimited; encode "
                         "as a tiny limited range within the declared zero range")})
            evidence_log.append(zero_range_fixes[-1])
            if not _intra_pairs_for_object(xml, object_id):
                return {"repaired": True,
                        "type": "intra_object_zero_range_encoding_fix",
                        "object_id": object_id,
                        "evidence": evidence_log,
                        "before_pairs": len(before_pairs), "after_pairs": 0}
    except ET.ParseError:
        pass

    # Candidate 2: evidence-backed joint-range narrowing (per joint).
    for _attempt in range(4):
        current_pairs = _intra_pairs_for_object(xml, object_id)
        if not current_pairs:
            return {"repaired": True, "type": "intra_object_repair",
                    "object_id": object_id,
                    "evidence": evidence_log,
                    "before_pairs": len(before_pairs), "after_pairs": 0}
        if not allow_range_narrowing:
            break
        try:
            root = ET.parse(xml).getroot()
        except ET.ParseError:
            break
        joint_prefix = f"{object_id}__"
        joint_names = [str(node.get("name")) for node in root.iter("joint")
                       if str(node.get("name") or "").startswith(joint_prefix)
                       and str(node.get("type")) in ("hinge", "slide")]
        progress = False
        for full_name in joint_names:
            joint_name = full_name[len(joint_prefix):]
            ranges = _scene_joint_ranges(xml, object_id)
            if joint_name not in ranges:
                continue
            declared = ranges[joint_name]
            evidence = _sweep_collision_evidence(
                xml, object_id, {"name": full_name})
            if evidence is None:
                continue
            if evidence.get("collides_at_rest"):
                evidence_log.append({"joint": joint_name, "reason": "collides_at_rest"})
                continue
            feasible = tuple(evidence["feasible_interval_around_q0"])
            if feasible[1] - feasible[0] <= 1e-6:
                evidence_log.append({"joint": joint_name,
                                     "reason": "no_feasible_interval"})
                continue
            new_text, ok, why = apply_range_narrowing(
                program_path.read_text(encoding="utf-8"), joint_name,
                declared, feasible, evidence)
            evidence_log.append({"joint": joint_name, "applied": ok,
                                 "reason": why,
                                 "declared": list(declared),
                                 "feasible": list(feasible),
                                 "infeasible_fraction": evidence.get("infeasible_fraction"),
                                 "collision_intervals": evidence.get("collision_intervals")})
            if not ok:
                continue
            program_path.write_text(new_text, encoding="utf-8")
            if not _rebuild_object(run_dir, object_id):
                program_path.write_text(original_program, encoding="utf-8")
                evidence_log[-1]["apply_error"] = "rebuild_failed"
                continue
            from p2s.scene.assembly import export_scene

            export_scene(run_dir)
            progress = True
            break
        if not progress:
            break
    after_pairs = _intra_pairs_for_object(xml, object_id)
    if not after_pairs:
        return {"repaired": True,
                "type": "intra_object_evidence_backed_range_narrowing",
                "object_id": object_id,
                "evidence": evidence_log,
                "before_pairs": len(before_pairs), "after_pairs": 0,
                "note": ("joint range narrowed only with geometric collision "
                         "proof evidence; before/after recorded")}
    program_path.write_text(original_program, encoding="utf-8")
    _rebuild_object(run_dir, object_id)
    from p2s.scene.assembly import export_scene

    export_scene(run_dir)
    return {"repaired": False,
            "reason": "no_origin_offset_or_evidence_backed_range_fix",
            "object_id": object_id,
            "before_pairs": len(before_pairs),
            "after_pairs": len(after_pairs),
            "evidence": evidence_log}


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


def repair_scene(run_dir: str | Path, out_dir: str | Path | None = None, *,
                 max_iterations: int = 60, margin_m: float = 0.004,
                 consistency_weight: float = 0.25,
                 in_place: bool = False) -> dict[str, Any]:
    """Run GT-free joint repair on a scene run; writes ledger + returns it.

    ``in_place=True`` operates directly on ``run_dir`` (used by the deep
    orchestration loop so every repair round passes through the GT-free joint
    objective instead of bare translations).
    """
    from p2s.metrics.ppen_paper import evaluate_scene
    from p2s.scene.assembly import export_scene
    from p2s.scene.penetration_repair import (_load_pose, _set_pose,
                                              load_config, trust_allowance,
                                              world_object_boxes)

    run_dir = Path(run_dir)
    if in_place:
        out_dir = run_dir
    else:
        if out_dir is None:
            raise ValueError("out_dir required when not in_place")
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
    xml = out_dir / "scene" / "scene.xml"
    if not xml.exists():
        export_scene(out_dir)
    # Per-object measurement anchors (GT-free: world AABB centre of the run's
    # own geometry at the start of repair) and trust allowances.
    anchors: dict[str, np.ndarray] = {}
    initial_pose: dict[str, np.ndarray] = {}
    allowances: dict[str, dict[str, float]] = {}
    facts_boxes: dict[str, dict[str, Any]] = {}
    initial_boxes = world_object_boxes(xml)
    for obj_dir in sorted(p for p in objects_dir.iterdir() if p.is_dir()):
        oid = obj_dir.name
        box = initial_boxes.get(oid)
        if not box:
            continue
        center = box.get("center")
        size = box.get("size")
        pose = _load_pose(obj_dir) or {}
        anchors[oid] = np.asarray(center, dtype=float)
        initial_pose[oid] = np.asarray(pose.get("xyz") or [0.0, 0.0, 0.0], dtype=float)
        facts_boxes[oid] = _read_json(obj_dir / "facts.json").get("bbox") or {}
        allowances[oid] = {
            axis: float(trust_allowance(float(center[i]), float(size[i]) / 2.0, trust))
            for i, axis in enumerate(("x", "y", "z"))}
    before = evaluate_scene(xml, state_mode="rest")
    moves: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []
    remeasure_triggered: list[dict[str, Any]] = []
    remeasure_done: set[str] = set()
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
                offset = pos - initial_pose[oid]
                move_dir = np.zeros(3)
                move_dir[axis] = direction
                # Remaining trust budget on this axis (cumulative displacement
                # from the initial placement, measured against the trust
                # interval of the object's world coordinate).
                budget = float(allowances[oid][("x", "y", "z")[axis]])
                # Find max move along move_dir keeping |offset+move_dir*t|<=budget.
                max_axis = float(offset[axis])
                target = max_axis + direction * needed
                clipped = float(np.clip(target, -budget, budget))
                move = abs(clipped - max_axis)
                if move > 1e-6:
                    new_offset = offset + move_dir * move
                    cost_before = _measurement_cost(offset, allowances[oid])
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
                    prior_anchor = anchors.get(oid)
                    triggered = {
                        "iteration": iteration, "object_id": oid,
                        "paired_with": ob if oid == oa else oa,
                        "needed_m": needed, "reason": "trust_interval_exceeded"}
                    remeasure_triggered.append(triggered)
                    obj_dir = objects_dir / oid
                    if (oid not in remeasure_done
                            and (obj_dir / "evidence" / "depth").is_dir()):
                        remeasure_done.add(oid)
                        try:
                            from p2s.measurement.recheck import remeasure_object_dir

                            # CP1: beyond the trust interval -> force a P1
                            # measurement recheck instead of a forced move.
                            report = remeasure_object_dir(obj_dir, force=True,
                                                          scale_align=False)
                            if report.get("rechecked"):
                                new_bbox = report.get("after_bbox") or {}
                                new_center = new_bbox.get("center")
                                if new_center is not None:
                                    anchors[oid] = np.asarray(new_center, dtype=float)
                                    allowances[oid] = {
                                        axis_name: float(trust_allowance(
                                            float(new_center[i]),
                                            float((new_bbox.get("size") or
                                                   [0.1, 0.1, 0.1])[i]) / 2.0,
                                            trust))
                                        for i, axis_name in enumerate(("x", "y", "z"))}
                                    triggered["rechecked"] = True
                                    triggered["after_center"] = list(new_center)
                                    triggered["after_method"] = report.get("after_method")
                                    if prior_anchor is None or float(np.linalg.norm(
                                            np.asarray(new_center) - prior_anchor)) > 1e-4:
                                        changed = True
                        except Exception as exc:
                            triggered["error"] = f"{type(exc).__name__}: {exc}"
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
                              "action": sweep_result.get("action"),
                              "evidence": sweep_result.get("evidence"),
                              "note": sweep_result.get("note")})
            elif not sweep_result.get("already_clean"):
                unresolved.append({"iteration": "sweep", "objects": [oid],
                                   "reason": sweep_result.get("reason"),
                                   "type": sweep_result.get("type"),
                                   "evidence": sweep_result.get("evidence"),
                                   "after_pairs": sweep_result.get("after_pairs")})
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
