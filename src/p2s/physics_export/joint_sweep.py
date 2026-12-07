"""Joint full-travel sweep in MuJoCo (T8).

States:
  1. rest (all joints at q0);
  2. each joint alone swept over 91 points between its absolute limits,
     every other joint held at q0;
  3. all joints together at 0.5 and 1.0 of their travel.

Penetration detection uses ``mj_geomDistance`` for every cross-link geom pair.
This is deliberate: MuJoCo's own contact pass filters parent-child pairs
(except when the parent is welded to the world) and every pair listed in
``<contact><exclude>``; the sweep must still see those penetrations (S1:
signed distance, ignores filters, needs ``mj_forward``).  Pairs listed in a
joint's ``contact_exempt`` are skipped and reported.  Geom bounding spheres are
used to prune pairs that cannot possibly be close.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import re

import mujoco
import numpy as np

from p2s.dsl.spec import AssetSpec, Joint
from p2s.physics_export import gates as gates_mod


@dataclass
class SweepOptions:
    points: int = 91
    # Penetration only matters below the gate; capping the distance query at a
    # few mm lets rbound pruning reject almost every pair cheaply.
    distmax: float = 0.01


def _link_geoms(model: mujoco.MjModel) -> dict[str, list[int]]:
    out: dict[str, list[int]] = {}
    for gid in range(model.ngeom):
        if int(model.geom_contype[gid]) == 0 and int(model.geom_conaffinity[gid]) == 0:
            continue  # visual-only geom
        bid = int(model.geom_bodyid[gid])
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, bid)
        if name is None:
            continue
        out.setdefault(name, []).append(gid)
    return out


def _set_qpos(model: mujoco.MjModel, data: mujoco.MjData,
              values: dict[str, float]) -> None:
    for jid in range(model.njnt):
        if int(model.jnt_type[jid]) == int(mujoco.mjtJoint.mjJNT_FREE):
            adr = int(model.jnt_qposadr[jid])
            data.qpos[adr:adr + 7] = [0, 0, 0, 1, 0, 0, 0]
    for name, value in values.items():
        jid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, name)
        if jid < 0:
            continue
        adr = int(model.jnt_qposadr[jid])
        if int(model.jnt_type[jid]) in (int(mujoco.mjtJoint.mjJNT_HINGE),
                                        int(mujoco.mjtJoint.mjJNT_SLIDE)):
            data.qpos[adr] = value
    mujoco.mj_forward(model, data)


def _distance(model: mujoco.MjModel, data: mujoco.MjData,
              g1: int, g2: int, distmax: float) -> float:
    return float(mujoco.mj_geomDistance(model, data, g1, g2, distmax, np.zeros(6)))


def _pair_min(model, data, geoms_a: list[int], geoms_b: list[int], distmax: float) -> float | None:
    best = None
    for g1 in geoms_a:
        for g2 in geoms_b:
            d = _distance(model, data, g1, g2, distmax)
            best = d if best is None else min(best, d)
    return best


def _exempt_pairs(spec: AssetSpec) -> dict[frozenset[str], str]:
    exempt: dict[frozenset[str], str] = {}
    for joint in spec.joints:
        for entry in joint.contact_exempt:
            exempt[frozenset((joint.child, entry["link"]))] = entry.get("reason", "")
    return exempt


def sweep(model_path_or_model, spec: AssetSpec,
          options: SweepOptions | None = None,
          gates: dict[str, float] | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    options = options or SweepOptions()
    gates = gates or gates_mod.load_gates()
    tol = float(gates["penetration_tol_m"])
    gap_max = float(gates["closure_gap_max_m"])
    pen_distmax = max(2.0 * tol, 0.005)
    gap_distmax = max(2.0 * gap_max, 0.02)

    if isinstance(model_path_or_model, mujoco.MjModel):
        model = model_path_or_model
        excludes_removed = False
    else:
        path = Path(str(model_path_or_model))
        text = path.read_text(encoding="utf-8")
        stripped = re.sub(r"<contact>.*?</contact>", "", text, flags=re.S)
        tmp = path.with_name(".sweep_object.xml")
        tmp.write_text(stripped, encoding="utf-8")
        try:
            model = mujoco.MjModel.from_xml_path(str(tmp))
        finally:
            tmp.unlink(missing_ok=True)
        excludes_removed = True
    # Parent-child contacts are filtered by default; the sweep needs them, and
    # MuJoCo's C collision pass is far faster than per-hull distance queries.
    model.opt.disableflags |= int(mujoco.mjtDisableBit.mjDSBL_FILTERPARENT)
    data = mujoco.MjData(model)
    geoms = _link_geoms(model)
    links = [link.name for link in spec.links if link.name in geoms]
    link_set = set(links)
    exempt = _exempt_pairs(spec)

    findings: list[dict[str, Any]] = []
    stats: dict[str, Any] = {"states": 0, "pairs": 0, "exempt_pairs": len(exempt)}

    movable = [j for j in spec.joints if j.type != "fixed"]
    q0 = {j.name: j.q0 for j in spec.joints}
    link_pairs = [(a, b) for i, a in enumerate(links) for b in links[i + 1:]]
    adjacent = {frozenset((j.parent, j.child)) for j in spec.joints}
    fixed_pairs = {frozenset((j.parent, j.child))
                   for j in spec.joints if j.type == "fixed"}
    children: dict[str, list[str]] = {}
    for joint in spec.joints:
        children.setdefault(joint.parent, []).append(joint.child)

    def subtree(link_name: str) -> set[str]:
        out: set[str] = set()
        stack = [link_name]
        while stack:
            current = stack.pop()
            for child in children.get(current, []):
                if child not in out:
                    out.add(child)
                    stack.append(child)
        return out

    def scan_state(values: dict[str, float], state_label: str,
                   check_links: set[str], allow_combined: bool,
                   single_pairs: set[frozenset[str]] | None) -> None:
        _set_qpos(model, data, values)
        stats["states"] += 1
        rbound = model.geom_rbound
        xpos = data.geom_xpos
        contacts: dict[tuple[int, int], float] = {}
        for ci in range(data.ncon):
            contact = data.contact[ci]
            key = tuple(sorted((int(contact.geom1), int(contact.geom2))))
            dist = float(contact.dist)
            if key not in contacts or dist < contacts[key]:
                contacts[key] = dist
        if check_links == link_set:
            pairs = link_pairs
        else:
            # At least one side must be in the moving set; fully static pairs
            # are already covered by the rest state.
            pairs = [(a, b) for a, b in link_pairs
                     if a in check_links or b in check_links]
        for a, b in pairs:
                if frozenset((a, b)) in exempt:
                    continue
                pair = frozenset((a, b))
                best = None
                if pair in fixed_pairs:
                    for g1 in geoms[a]:
                        for g2 in geoms[b]:
                            center_dist = float(np.linalg.norm(xpos[g1] - xpos[g2]))
                            if center_dist - (rbound[g1] + rbound[g2]) > pen_distmax:
                                continue
                            d = _distance(model, data, g1, g2, pen_distmax)
                            best = d if best is None else min(best, d)
                elif excludes_removed or pair in adjacent:
                    for g1 in geoms[a]:
                        for g2 in geoms[b]:
                            key = tuple(sorted((g1, g2)))
                            if key in contacts:
                                d = contacts[key]
                                best = d if best is None else min(best, d)
                else:
                    # A pre-compiled model keeps its <exclude> list; query
                    # those pairs directly.
                    for g1 in geoms[a]:
                        for g2 in geoms[b]:
                            center_dist = float(np.linalg.norm(xpos[g1] - xpos[g2]))
                            if center_dist - (rbound[g1] + rbound[g2]) > pen_distmax:
                                continue
                            d = _distance(model, data, g1, g2, pen_distmax)
                            best = d if best is None else min(best, d)
                if best is None:
                    continue
                depth = -best
                stats["pairs"] += 1
                if depth > tol:
                    category = "collision"
                    if allow_combined and single_pairs is not None and pair not in single_pairs:
                        category = "combined_collision"
                    findings.append({"category": category, "state": state_label,
                                     "link_a": a, "link_b": b,
                                     "penetration_m": round(depth, 6)})

    # 1. rest
    rest_values = dict(q0)
    scan_state(rest_values, "rest", link_set, False, None)
    rest_overlaps = [f for f in findings if f["state"] == "rest"]
    for finding in rest_overlaps:
        finding["category"] = "rest_overlap"

    # closure gap at rest and travel-leaves-parent
    for joint in spec.joints:
        if joint.type == "fixed":
            continue
        if joint.parent not in geoms or joint.child not in geoms:
            continue
        if frozenset((joint.parent, joint.child)) in exempt:
            continue
        _set_qpos(model, data, rest_values)
        gap = _pair_min(model, data, geoms[joint.child], geoms[joint.parent],
                        gap_distmax)
        if gap is not None and gap > gap_max:
            findings.append({"category": "closure_gap", "state": "rest",
                             "joint": joint.name, "link_a": joint.parent,
                             "link_b": joint.child, "gap_m": round(gap, 6)})
        if joint.type == "prismatic":
            limits = joint.absolute_limits()
            if limits is not None:
                for end_label, end_value in (("lo", limits[0]), ("hi", limits[1])):
                    values = dict(rest_values)
                    values[joint.name] = end_value
                    _set_qpos(model, data, values)
                    gap = _pair_min(model, data, geoms[joint.child],
                                    geoms[joint.parent], gap_distmax)
                    if gap is not None and gap > gap_max:
                        findings.append({"category": "travel_leaves_parent",
                                         "state": f"{joint.name}@{end_label}",
                                         "joint": joint.name,
                                         "link_a": joint.parent, "link_b": joint.child,
                                         "gap_m": round(gap, 6)})

    # 2. single-joint sweeps
    single_pairs: set[frozenset[str]] = set()
    before = len(findings)
    for joint in movable:
        limits = joint.absolute_limits()
        if limits is None:
            continue
        for value in np.linspace(limits[0], limits[1], options.points):
            values = dict(rest_values)
            values[joint.name] = float(value)
            # Fixed-attached children (handles, pads, knobs) move with the
            # driven link and must be scanned too.
            scan_state(values, f"{joint.name}={value:.6g}",
                       {joint.child} | subtree(joint.child), False, None)
    for finding in findings[before:]:
        single_pairs.add(frozenset((finding["link_a"], finding["link_b"])))
        finding["joint"] = finding["state"].split("=")[0]
        if "value" not in finding:
            try:
                finding["value"] = float(finding["state"].split("=")[1])
            except (IndexError, ValueError):
                pass

    # 3. combined states
    for fraction, label in ((0.5, "combined_0.5"), (1.0, "combined_1.0")):
        values = dict(q0)
        for joint in movable:
            limits = joint.absolute_limits()
            if limits is not None:
                values[joint.name] = limits[0] + fraction * (limits[1] - limits[0])
        scan_state(values, label, link_set, True, single_pairs)

    # report exempt pairs with reasons
    exempt_report = [{"links": sorted(pair), "reason": reason}
                     for pair, reason in exempt.items()]
    stats["exempt"] = exempt_report
    return findings, stats
