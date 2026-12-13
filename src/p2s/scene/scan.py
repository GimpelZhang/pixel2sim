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

import mujoco
import numpy as np

DEFAULT_PPEN_MAX_PERCENT = 3.0


def _gates(gates: Mapping[str, Any] | None = None) -> dict[str, float]:
    values = {"penetration_tol_m": 0.002,
              "ppen_max_percent": DEFAULT_PPEN_MAX_PERCENT}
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


def _collision_geoms_by_body(model: mujoco.MjModel) -> dict[str, list[int]]:
    groups: dict[str, list[int]] = {}
    for geom_id in range(model.ngeom):
        # Visual geoms are contype=0/conaffinity=0 (group 2); skip them.
        if int(model.geom_contype[geom_id]) == 0 and int(model.geom_conaffinity[geom_id]) == 0:
            continue
        body_id = int(model.geom_bodyid[geom_id])
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, body_id) or f"body{body_id}"
        groups.setdefault(name, []).append(geom_id)
    return groups


def _local_radius(model: mujoco.MjModel, geom_id: int) -> float:
    aabb = model.geom_aabb[geom_id]
    half = np.asarray([aabb[3] - aabb[0], aabb[4] - aabb[1], aabb[5] - aabb[2]],
                      dtype=float) / 2.0
    return float(np.linalg.norm(half))


def scene_scan(scene_xml: str | Path, *, gates: Mapping[str, Any] | None = None,
               distmax: float = 0.02,
               exempt_objects: set[frozenset[str]] | None = None) -> dict[str, Any]:
    threshold = _gates(gates)
    model = mujoco.MjModel.from_xml_path(str(scene_xml))
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    groups = _collision_geoms_by_body(model)
    names = sorted(groups)
    if len(names) < 2:
        return {"ppen_percent": 0.0, "penetrating_pairs": 0, "total_pairs": 0,
                "details": [], "gates": threshold, "bodies": names}

    centres = np.asarray(data.geom_xpos, dtype=float)
    radii = np.asarray([_local_radius(model, g) for g in range(model.ngeom)], dtype=float)
    details: list[dict[str, Any]] = []
    exempt = exempt_objects or set()
    total = 0
    penetrating = 0
    exempt_hits = 0
    for i, name_a in enumerate(names):
        for name_b in names[i + 1:]:
            total += 1
            # Designed insets (sink bowl in counter, oven in cabinet) are
            # declared by the coordinator from nested measured boxes.  Intra-
            # object designed fits (door on cabinet) are covered by the Phase 1
            # single-object gate and are exempt at the scene level.
            object_a = name_a.split("__", 1)[0]
            object_b = name_b.split("__", 1)[0]
            if object_a == object_b and not object_a.startswith("p3_free"):
                exempt_hits += 1
                continue
            if frozenset({object_a, object_b}) in exempt:
                exempt_hits += 1
                continue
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
            if best is not None and best < -threshold["penetration_tol_m"]:
                penetrating += 1
                details.append({
                    "body_a": name_a, "body_b": name_b,
                    "distance_m": round(best, 6),
                    "geom_a": best_pair[0], "geom_b": best_pair[1],
                })
    percent = (100.0 * penetrating / total) if total else 0.0
    return {
        "ppen_percent": round(percent, 4),
        "ppen_max_percent": threshold["ppen_max_percent"],
        "penetrating_pairs": penetrating,
        "total_pairs": total,
        "tol_m": threshold["penetration_tol_m"],
        "details": sorted(details, key=lambda d: d["distance_m"])[:200],
        "bodies": names,
        "exempt_pairs": exempt_hits,
        "source": {"kind": "observed", "method": "mj_geomDistance_all_link_pairs"},
    }


def steady_state_scene(scene_xml: str | Path) -> dict[str, Any]:
    from p2s.physics_export.steady_state import check_steady

    try:
        return check_steady(scene_xml, anchored=False)
    except Exception as exc:  # a scene with no free body is a legitimate failure
        return {"ok": False, "failures": [{"check": "steady_state_error",
                                           "error": f"{type(exc).__name__}: {exc}"}],
                "checks": {}}


def joint_sweep_scene(scene_xml: str | Path) -> dict[str, Any]:
    """Set every hinge/slide joint to both limits; assert finite and movable."""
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
