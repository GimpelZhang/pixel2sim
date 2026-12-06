"""URDF export and forward-kinematics cross-check (T7)."""

from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from p2s.dsl.spec import AssetSpec, Joint
from p2s.physics_export import colliders as col
from p2s.physics_export import massprops as mp
from p2s.physics_export.transforms import rotation_matrix

FK_TOL_M = 1e-6


def _fmt(values) -> str:
    return " ".join(f"{float(v):.12g}" for v in values)


def _limit_urdf(joint: Joint) -> tuple[float, float] | None:
    limits = joint.absolute_limits()
    if limits is None:
        return None
    return (limits[0] - joint.q0, limits[1] - joint.q0)


def write_urdf(spec: AssetSpec, out_dir: str | Path,
               colliders: dict[str, list[col.Collider]],
               massprops: dict[str, mp.MassProps]) -> Path:
    out_dir = Path(out_dir)
    lines = ['<?xml version="1.0" encoding="utf-8"?>',
             f'<robot name="{spec.asset_id}">',
             '  <mujoco><compiler fusestatic="false"/></mujoco>']

    for link in spec.links:
        props = massprops[link.name]
        ixx, iyy, izz, ixy, ixz, iyz = props.inertia6()
        lines += [f'  <link name="{link.name}">',
                  '    <inertial>',
                  f'      <origin xyz="{_fmt(props.com)}" rpy="0 0 0"/>',
                  f'      <mass value="{props.mass:.12g}"/>',
                  f'      <inertia ixx="{ixx:.12g}" ixy="{ixy:.12g}" ixz="{ixz:.12g}" '
                  f'iyy="{iyy:.12g}" iyz="{iyz:.12g}" izz="{izz:.12g}"/>',
                  '    </inertial>',
                  '    <visual>',
                  '      <origin xyz="0 0 0" rpy="0 0 0"/>',
                  '      <geometry>',
                  f'        <mesh filename="meshes/visual/{link.name}.obj"/>',
                  '      </geometry>',
                  '    </visual>']
        for index, collider in enumerate(colliders.get(link.name, [])):
            lines.append(f'    <collision name="{link.name}_hull_{index}">')
            lines.append(f'      <origin xyz="{_fmt(collider.pose.xyz)}" '
                         f'rpy="{_fmt(collider.pose.rpy)}"/>')
            lines.append('      <geometry>')
            if collider.type == "box":
                lines.append(f'        <box size="{_fmt(collider.params["size"])}"/>')
            elif collider.type == "cylinder":
                lines.append(f'        <cylinder radius="{float(collider.params["radius"]):.12g}" '
                             f'length="{float(collider.params["height"]):.12g}"/>')
            elif collider.type == "sphere":
                lines.append(f'        <sphere radius="{float(collider.params["radius"]):.12g}"/>')
            else:
                path = collider.path or ""
                if Path(path).is_absolute():
                    try:
                        path = Path(path).resolve().relative_to(out_dir.resolve()).as_posix()
                    except ValueError:
                        pass
                lines.append(f'        <mesh filename="{path}"/>')
            lines.append('      </geometry>')
            lines.append('    </collision>')
        lines.append('  </link>')

    for joint in spec.joints:
        lines.append(f'  <joint name="{joint.name}" type="{joint.type}">')
        lines.append(f'    <parent link="{joint.parent}"/>')
        lines.append(f'    <child link="{joint.child}"/>')
        lines.append(f'    <origin xyz="{_fmt(joint.origin_xyz)}" '
                     f'rpy="{_fmt(joint.origin_rpy)}"/>')
        if joint.type != "fixed":
            lines.append(f'    <axis xyz="{_fmt(joint.axis)}"/>')
        limits = _limit_urdf(joint)
        if limits is not None and joint.type != "continuous":
            lines.append(f'    <limit lower="{limits[0]:.12g}" upper="{limits[1]:.12g}" '
                         f'effort="100" velocity="10"/>')
        if joint.type in ("revolute", "continuous", "prismatic"):
            attrs = (spec.physics_override or {}).get("joints", {}).get(joint.name, {})
            damping = attrs.get("damping")
            friction = attrs.get("frictionloss")
            if damping is not None or friction is not None:
                lines.append(f'    <dynamics damping="{float(damping or 0):.12g}" '
                             f'friction="{float(friction or 0):.12g}"/>')
        if joint.mimic:
            # q_child_urdf = m*q_master_urdf + b_urdf, with q_urdf = q - q0.
            master = spec.joint_by_name(joint.mimic.joint)
            b_urdf = (joint.mimic.offset + joint.mimic.multiplier * master.q0
                      - joint.q0)
            lines.append(f'    <mimic joint="{joint.mimic.joint}" '
                         f'multiplier="{joint.mimic.multiplier:.12g}" '
                         f'offset="{b_urdf:.12g}"/>')
        lines.append('  </joint>')

    lines.append('</robot>')
    path = out_dir / "object.urdf"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


# --------------------------------------------------------------------------
# FK from the written URDF
# --------------------------------------------------------------------------

@dataclass
class ParsedJoint:
    name: str
    type: str
    parent: str
    child: str
    xyz: tuple[float, float, float]
    rpy: tuple[float, float, float]
    axis: tuple[float, float, float]
    limits: tuple[float, float] | None
    mimic: dict[str, float] | None


@dataclass
class ParsedUrdf:
    links: list[str] = field(default_factory=list)
    joints: dict[str, ParsedJoint] = field(default_factory=dict)
    children: dict[str, list[str]] = field(default_factory=dict)  # parent -> joint names


def parse_urdf(path: str | Path) -> ParsedUrdf:
    root = ET.fromstring(Path(path).read_text(encoding="utf-8"))
    parsed = ParsedUrdf(links=[l.get("name") for l in root.findall("link")])
    for joint in root.findall("joint"):
        origin = joint.find("origin")
        axis = joint.find("axis")
        limit = joint.find("limit")
        mimic = joint.find("mimic")
        pj = ParsedJoint(
            name=joint.get("name"),
            type=joint.get("type"),
            parent=joint.find("parent").get("link"),
            child=joint.find("child").get("link"),
            xyz=tuple(float(v) for v in (origin.get("xyz") if origin is not None
                                         else "0 0 0").split()),
            rpy=tuple(float(v) for v in (origin.get("rpy") if origin is not None
                                         else "0 0 0").split()),
            axis=tuple(float(v) for v in (axis.get("xyz") if axis is not None
                                          else "1 0 0").split()),
            limits=((float(limit.get("lower", 0)), float(limit.get("upper", 0)))
                    if limit is not None else None),
            mimic=({"joint": mimic.get("joint"),
                    "multiplier": float(mimic.get("multiplier", 1)),
                    "offset": float(mimic.get("offset", 0))}
                   if mimic is not None else None),
        )
        parsed.joints[pj.name] = pj
        parsed.children.setdefault(pj.parent, []).append(pj.name)
    return parsed


def _joint_transform(pj: ParsedJoint, q_urdf: float) -> np.ndarray:
    m = np.eye(4)
    m[:3, :3] = rotation_matrix(pj.rpy)
    m[:3, 3] = np.asarray(pj.xyz, dtype=float)
    axis = np.asarray(pj.axis, dtype=float)
    norm = np.linalg.norm(axis)
    if norm > 0:
        axis = axis / norm
    if pj.type in ("revolute", "continuous"):
        k = axis
        kx = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
        rot = np.eye(3) + math.sin(q_urdf) * kx + (1 - math.cos(q_urdf)) * (kx @ kx)
        motion = np.eye(4)
        motion[:3, :3] = rot
    elif pj.type == "prismatic":
        motion = np.eye(4)
        motion[:3, 3] = axis * q_urdf
    else:
        motion = np.eye(4)
    return m @ motion


def resolve_absolute(spec: AssetSpec, q_abs: dict[str, float]) -> dict[str, float]:
    """Fill mimic joints from their masters; returns absolute joint positions."""
    out = dict(q_abs)
    for joint in spec.joints:
        if joint.mimic is None:
            out.setdefault(joint.name, joint.q0)
    for _ in range(len(spec.joints) + 1):
        changed = False
        for joint in spec.joints:
            if joint.mimic and joint.mimic.joint in out:
                value = joint.mimic.multiplier * out[joint.mimic.joint] + joint.mimic.offset
                if out.get(joint.name) != value:
                    out[joint.name] = value
                    changed = True
        if not changed:
            break
    return out


def urdf_fk(parsed: ParsedUrdf, spec: AssetSpec, q_abs: dict[str, float]) -> dict[str, np.ndarray]:
    q_abs = resolve_absolute(spec, q_abs)
    q0 = {joint.name: joint.q0 for joint in spec.joints}
    transforms: dict[str, np.ndarray] = {}
    roots = [link for link in parsed.links if link not in
             {pj.child for pj in parsed.joints.values()}]
    for root in roots:
        transforms[root] = np.eye(4)
    stack = list(roots)
    while stack:
        parent = stack.pop()
        for joint_name in parsed.children.get(parent, []):
            pj = parsed.joints[joint_name]
            q_uref = q_abs.get(pj.name, q0.get(pj.name, 0.0))
            q_urdf = q_uref - q0.get(pj.name, 0.0)
            transforms[pj.child] = transforms[parent] @ _joint_transform(pj, q_urdf)
            stack.append(pj.child)
    return transforms


# --------------------------------------------------------------------------
# FK from the written MJCF
# --------------------------------------------------------------------------

def _mjcf_fk_model(model, data, spec: AssetSpec, q_abs: dict[str, float]):
    import mujoco

    q_abs = resolve_absolute(spec, q_abs)
    # Neutral floating base so both models share a root frame.
    for j in range(model.njnt):
        if model.jnt_type[j] == mujoco.mjtJoint.mjJNT_FREE:
            adr = model.jnt_qposadr[j]
            data.qpos[adr:adr + 7] = [0, 0, 0, 1, 0, 0, 0]
    for name, value in q_abs.items():
        jid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, name)
        if jid < 0:
            continue
        adr = model.jnt_qposadr[jid]
        if int(model.jnt_type[jid]) in (int(mujoco.mjtJoint.mjJNT_HINGE),
                                        int(mujoco.mjtJoint.mjJNT_SLIDE)):
            data.qpos[adr] = value
    mujoco.mj_forward(model, data)

    out = {}
    for link in spec.links:
        bid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, link.name)
        if bid < 0:
            raise RuntimeError(f"body {link.name!r} missing from compiled MJCF "
                               f"(fixed-joint body fused?)")
        t = np.eye(4)
        t[:3, :3] = data.xmat[bid].reshape(3, 3)
        t[:3, 3] = data.xpos[bid]
        out[link.name] = t
    return out


def mjcf_fk(mjcf_path: str | Path, spec: AssetSpec, q_abs: dict[str, float]):
    import mujoco

    model = mujoco.MjModel.from_xml_path(str(mjcf_path))
    data = mujoco.MjData(model)
    return _mjcf_fk_model(model, data, spec, q_abs), model


def _relative(transform: np.ndarray, root: np.ndarray) -> np.ndarray:
    return np.linalg.inv(root) @ transform


def compare_fk(mjcf_path: str | Path, urdf_path: str | Path, spec: AssetSpec,
               points: int = 11) -> dict[str, Any]:
    import mujoco

    parsed = parse_urdf(urdf_path)
    model = mujoco.MjModel.from_xml_path(str(mjcf_path))
    data = mujoco.MjData(model)
    root_name = next(link.name for link in spec.links if link.parent_joint is None)
    max_pos = 0.0
    max_rot = 0.0
    failures = []
    samples = 0
    skipped_mimic = []
    for joint in spec.joints:
        if joint.type == "fixed":
            continue
        if joint.mimic is not None:
            skipped_mimic.append(joint.name)
            continue
        limits = joint.absolute_limits()
        if limits is None:
            continue
        values = np.linspace(limits[0], limits[1], points)
        for value in values:
            q_abs = {other.name: other.q0 for other in spec.joints}
            q_abs[joint.name] = float(value)
            mj = _mjcf_fk_model(model, data, spec, q_abs)
            ur = urdf_fk(parsed, spec, q_abs)
            root_mj = mj[root_name]
            root_ur = ur[root_name]
            for link in spec.links:
                t_mj = _relative(mj[link.name], root_mj)
                t_ur = _relative(ur[link.name], root_ur)
                pos_err = float(np.linalg.norm(t_mj[:3, 3] - t_ur[:3, 3]))
                rot_delta = t_mj[:3, :3].T @ t_ur[:3, :3]
                cos_angle = np.clip((np.trace(rot_delta) - 1.0) / 2.0, -1.0, 1.0)
                rot_err = float(math.acos(cos_angle))
                samples += 1
                max_pos = max(max_pos, pos_err)
                max_rot = max(max_rot, rot_err)
                if pos_err > FK_TOL_M:
                    failures.append({"joint": joint.name, "value": float(value),
                                     "link": link.name,
                                     "position_error_m": pos_err})
    return {
        "ok": not failures,
        "max_position_error_m": max_pos,
        "max_rotation_error_rad": max_rot,
        "tolerance_m": FK_TOL_M,
        "samples": samples,
        "skipped_mimic_joints": skipped_mimic,
        "failures": failures[:20],
    }
