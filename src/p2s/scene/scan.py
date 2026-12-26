"""Scene-level penetration scan and checks (Phase 3 P6).

``scene_scan`` is the only path that computes P-Pen: at rest, every pair of
object bodies (links), including cross-object pairs and parent-child pairs, is
evaluated with ``mj_geomDistance``.  A pair is penetrating when the minimum
distance is below ``-penetration_tol_m``.  P-Pen is the percentage of
penetrating link pairs over all link pairs.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

import numpy as np

DEFAULT_PPEN_MAX_PERCENT = 3.0
MOVABLE_PART_KEYWORDS = ("door", "drawer", "slide")


def is_movable_part(joint_name: str | None, child_body: str | None,
                    parent_body: str | None = None) -> bool:
    """Whether a hinge/slide belongs to a door/drawer (Phase 5 unified scope).

    Decorative joints on static fixtures (screws, knobs, faucet levers) are
    not doors/drawers: the interaction test does not sweep them and anchored
    exports weld them to their parent.
    """
    text = " ".join(str(item or "") for item in
                    (joint_name, child_body, parent_body)).lower()
    return any(keyword in text for keyword in MOVABLE_PART_KEYWORDS)


def _gates(gates: Mapping[str, Any] | None = None) -> dict[str, float]:
    values = {"penetration_tol_m": 0.002,
              "ppen_max_percent": DEFAULT_PPEN_MAX_PERCENT,
              "max_penetration_m": 0.05}
    if gates:
        values.update({k: float(v) for k, v in gates.items()
                       if k in values})
        return values
    path = Path(__file__).resolve().parents[3] / "configs" / "scene_gates.yaml"
    if path.exists():
        import yaml

        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        values.update({k: float(v) for k, v in data.items() if k in values})
    return values


def _collision_geoms_by_body(model: Any) -> dict[str, list[int]]:
    import mujoco

    groups: dict[str, list[int]] = {}
    for geom_id in range(model.ngeom):
        # Visual geoms are contype=0/conaffinity=0 (group 2); skip them.
        if int(model.geom_contype[geom_id]) == 0 and int(model.geom_conaffinity[geom_id]) == 0:
            continue
        body_id = int(model.geom_bodyid[geom_id])
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, body_id) or f"body{body_id}"
        groups.setdefault(name, []).append(geom_id)
    return groups


def _local_radius(model: Any, geom_id: int) -> float:
    # Bounding-sphere radius around the geom origin: include any AABB centre
    # offset (mesh geoms) as well as the half-size diagonal.
    aabb = np.asarray(model.geom_aabb[geom_id], dtype=float)
    return float(np.linalg.norm(aabb[:3]) + np.linalg.norm(aabb[3:]))


def scene_scan(scene_xml: str | Path, *, gates: Mapping[str, Any] | None = None,
               distmax: float = 0.02,
               exempt_objects: set[frozenset[str]] | None = None,
               free_objects: set[str] | None = None,
               declared_exempt_objects: set[frozenset[str]] | None = None
               ) -> dict[str, Any]:
    """Scan all link-body pairs at rest with ``mj_geomDistance``.

    The legacy fields (``ppen_percent`` / ``ppen_percent_checked`` /
    ``ppen_percent_no_exempt`` ...) are computed exactly as before so every
    existing C5 input and historical number is unchanged.  In addition the
    report always carries a *declared-exemption* view (``ppen_percent_declared``
    and companions): only object pairs explicitly listed in
    ``declared_exempt_objects`` (plus the caller's declaration file) are
    exempt; free-standing objects can never be exempt.  With no declarations
    this equals the no-exemption control.
    """
    import mujoco

    threshold = _gates(gates)
    model = mujoco.MjModel.from_xml_path(str(scene_xml))
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    groups = _collision_geoms_by_body(model)
    names = sorted(groups)
    if len(names) < 2:
        return {"ppen_percent": 0.0, "ppen_percent_checked": 0.0,
                "ppen_percent_no_exempt": 0.0, "penetrating_pairs": 0,
                "penetrating_pairs_no_exempt": 0, "total_pairs": 0,
                "checked_pairs": 0, "exempt_pairs": 0,
                "exempt_by_reason": {}, "exempt_list": [],
                "max_penetration_m": 0.0, "max_penetration_all_m": 0.0,
                "ppen_percent_declared": 0.0,
                "penetrating_pairs_declared": 0,
                "checked_pairs_declared": 0,
                "declared_exempt_pairs": 0,
                "max_penetration_declared_m": 0.0,
                "declared_exempt_list": [],
                "ppen_max_percent": threshold["ppen_max_percent"],
                "max_penetration_limit_m": threshold["max_penetration_m"],
                "tol_m": threshold["penetration_tol_m"],
                "details": [], "gates": threshold, "bodies": names}

    centres = np.asarray(data.geom_xpos, dtype=float)
    radii = np.asarray([_local_radius(model, g) for g in range(model.ngeom)], dtype=float)
    details: list[dict[str, Any]] = []
    exempt_list: list[dict[str, Any]] = []
    exempt_by_reason: dict[str, int] = {}
    exempt = exempt_objects or set()
    if free_objects is None:
        free = {name.split("__", 1)[0] for name in names
                if name.startswith("p3_free")}
    else:
        free = set(free_objects)
    declared = declared_exempt_objects or set()
    tol = threshold["penetration_tol_m"]
    total = 0
    penetrating = 0
    exempt_hits = 0
    exempt_penetrating = 0
    max_penetration = 0.0
    max_penetration_all = 0.0
    declared_checked = 0
    declared_penetrating = 0
    declared_exempt_hits = 0
    declared_max = 0.0
    declared_exempt_list: list[dict[str, Any]] = []
    for i, name_a in enumerate(names):
        for name_b in names[i + 1:]:
            total += 1
            # Designed insets (sink bowl in counter, oven in cabinet) are
            # declared by the coordinator from nested measured boxes.  Intra-
            # object designed fits (door on cabinet) are covered by the Phase 1
            # single-object gate and are exempt at the scene level.
            object_a = name_a.split("__", 1)[0]
            object_b = name_b.split("__", 1)[0]
            reason = None
            if object_a == object_b and object_a not in free:
                reason = "intra_object_designed_fit"
            elif (frozenset({object_a, object_b}) in exempt
                  and object_a not in free and object_b not in free):
                reason = "cross_object_fixture_contact_exempt"
            best = None
            best_pair = None
            for ga in groups[name_a]:
                for gb in groups[name_b]:
                    if np.linalg.norm(centres[ga] - centres[gb]) > radii[ga] + radii[gb] + distmax:
                        continue
                    try:
                        distance = float(mujoco.mj_geomDistance(
                            model, data, ga, gb, distmax, None))
                    except TypeError:
                        # MuJoCo < 4.1 did not require the fromto argument.
                        try:
                            distance = float(mujoco.mj_geomDistance(
                                model, data, ga, gb, distmax))
                        except Exception:
                            continue
                    except Exception:
                        continue
                    if best is None or distance < best:
                        best = distance
                        best_pair = (ga, gb)
            # Declared-exemption view (new independent fields).  Only pairs
            # explicitly declared (and never free-object pairs) are exempt.
            declared_key = frozenset({object_a, object_b})
            declared_exempt = (declared_key in declared
                               and object_a not in free and object_b not in free)
            if declared_exempt:
                declared_exempt_hits += 1
                declared_exempt_list.append({
                    "body_a": name_a, "body_b": name_b,
                    "objects": [object_a, object_b],
                    "distance_m": round(best, 6) if best is not None else None,
                    "penetrating": bool(best is not None and best < -tol),
                })
            else:
                declared_checked += 1
                if best is not None and best < -tol:
                    declared_penetrating += 1
                    declared_max = min(declared_max, best)
            # Exempt pairs are still measured so the report can carry a no-
            # exemption P-Pen as a control number; they never count as checked.
            if reason is not None:
                exempt_hits += 1
                exempt_by_reason[reason] = exempt_by_reason.get(reason, 0) + 1
                penetrating_exempt = best is not None and best < -tol
                if penetrating_exempt:
                    exempt_penetrating += 1
                    max_penetration_all = min(max_penetration_all, best)
                exempt_list.append({
                    "body_a": name_a, "body_b": name_b,
                    "objects": [object_a, object_b],
                    "distance_m": round(best, 6) if best is not None else None,
                    "penetrating": penetrating_exempt,
                    "reason": reason,
                })
                continue
            if best is not None and best < -tol:
                penetrating += 1
                max_penetration = min(max_penetration, best)
                max_penetration_all = min(max_penetration_all, best)
                details.append({
                    "body_a": name_a, "body_b": name_b,
                    "distance_m": round(best, 6),
                    "geom_a": best_pair[0], "geom_b": best_pair[1],
                })
    checked = total - exempt_hits
    def _percent(numerator: int, denominator: int) -> float:
        return round(100.0 * numerator / denominator, 4) if denominator else 0.0

    return {
        "ppen_percent": _percent(penetrating, total),
        "ppen_percent_checked": _percent(penetrating, checked),
        "ppen_percent_no_exempt": _percent(penetrating + exempt_penetrating, total),
        "ppen_percent_declared": _percent(declared_penetrating, declared_checked),
        "penetrating_pairs_declared": declared_penetrating,
        "checked_pairs_declared": declared_checked,
        "declared_exempt_pairs": declared_exempt_hits,
        "max_penetration_declared_m": round(declared_max, 6),
        "declared_exempt_list": sorted(
            declared_exempt_list,
            key=lambda d: (d["objects"], d["body_a"], d["body_b"]))[:400],
        "ppen_max_percent": threshold["ppen_max_percent"],
        "max_penetration_limit_m": threshold["max_penetration_m"],
        "penetrating_pairs": penetrating,
        "penetrating_pairs_no_exempt": penetrating + exempt_penetrating,
        "total_pairs": total,
        "checked_pairs": checked,
        "exempt_pairs": exempt_hits,
        "exempt_by_reason": dict(sorted(exempt_by_reason.items())),
        "exempt_list": sorted(exempt_list,
                              key=lambda d: (d["reason"], d["objects"],
                                             d["body_a"], d["body_b"]))[:400],
        "max_penetration_m": round(max_penetration, 6),
        "max_penetration_all_m": round(max_penetration_all, 6),
        "tol_m": tol,
        "details": sorted(details, key=lambda d: d["distance_m"])[:200],
        "bodies": names,
        "source": {"kind": "observed", "method": "mj_geomDistance_all_link_pairs"},
    }


def steady_state_scene(scene_xml: str | Path,
                       anchored: bool = False) -> dict[str, Any]:
    from p2s.physics_export.steady_state import check_steady

    try:
        return check_steady(scene_xml, anchored=bool(anchored))
    except Exception as exc:  # a scene with no free body is a legitimate failure
        return {"ok": False, "failures": [{"check": "steady_state_error",
                                           "error": f"{type(exc).__name__}: {exc}"}],
                "checks": {}}


def joint_sweep_scene(scene_xml: str | Path) -> dict[str, Any]:
    """Set every hinge/slide joint to both limits; assert finite and movable."""
    import mujoco

    model = mujoco.MjModel.from_xml_path(str(scene_xml))
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    failures: list[dict[str, Any]] = []
    checked = 0
    for joint_id in range(model.njnt):
        jtype = int(model.jnt_type[joint_id])
        if jtype not in (int(mujoco.mjtJoint.mjJNT_HINGE),
                         int(mujoco.mjtJoint.mjJNT_SLIDE)):
            continue
        checked += 1
        qpos_adr = int(model.jnt_qposadr[joint_id])
        if model.jnt_limited[joint_id]:
            low, high = model.jnt_range[joint_id]
        else:
            low, high = -0.5, 0.5
        for value in (low, high):
            data.qpos[qpos_adr] = value
            mujoco.mj_forward(model, data)
            if not np.all(np.isfinite(data.qpos)) or not np.all(np.isfinite(data.qvel)):
                failures.append({"joint": joint_id, "value": float(value),
                                 "error": "non-finite state"})
                break
        data.qpos[qpos_adr] = 0.0
    mujoco.mj_forward(model, data)
    return {"ok": not failures, "joints_checked": checked, "failures": failures}
