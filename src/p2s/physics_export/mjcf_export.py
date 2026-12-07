"""MJCF export: object.xml + scene.xml + physics.json (T7)."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from p2s.dsl.spec import AssetSpec, Joint
from p2s.physics_export import colliders as col
from p2s.physics_export import massprops as mp
from p2s.physics_export import priors as priors_mod
from p2s.physics_export.transforms import quat_to_string, rpy_to_quat

TIMESTEP = 0.002
ROOT_HEIGHT_M = 0.001


def _fmt(values) -> str:
    return " ".join(f"{float(v):.12g}" for v in values)


def _behavior_for(spec: AssetSpec, joint: Joint) -> str | None:
    override = (spec.physics_override or {}).get("joints", {}).get(joint.name, {})
    return override.get("behavior")


def joint_attrs(spec: AssetSpec, joint: Joint, priors: dict[str, Any]) -> dict[str, Any]:
    props = priors_mod.joint_props(priors, joint.type, _behavior_for(spec, joint))
    override = (spec.physics_override or {}).get("joints", {}).get(joint.name, {})
    if override.get("damping") is not None:
        props["damping"] = float(override["damping"])
        props["damping_source"] = "urdf_dynamics"
    if override.get("frictionloss") is not None:
        props["frictionloss"] = float(override["frictionloss"])
        props["frictionloss_source"] = "urdf_dynamics"
    limits = joint.absolute_limits()
    springref = joint.q0
    mode = props.get("springref_mode", "none")
    if mode == "midpoint" and limits is not None:
        springref = 0.5 * (limits[0] + limits[1])
    elif mode == "q0":
        springref = joint.q0
    if override.get("stiffness") is not None:
        props["stiffness"] = float(override["stiffness"])
    if override.get("springref") is not None:
        springref = float(override["springref"])
    if override.get("solimp_friction"):
        props["solimp_friction"] = [float(v) for v in override["solimp_friction"]]
    props.update({"range": limits, "springref": springref,
                  "behavior": _behavior_for(spec, joint)})
    return props


def collect_excludes(spec: AssetSpec) -> list[list[str]]:
    """Every link pair not directly joined is excluded from collision."""
    names = [link.name for link in spec.links]
    adjacent = {frozenset((joint.parent, joint.child)) for joint in spec.joints}
    pairs = set()
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if frozenset((a, b)) in adjacent:
                continue
            pairs.add(tuple(sorted((a, b))))
    for pair in spec.contact_exclusions:
        if len(pair) == 2 and pair[0] != pair[1]:
            pairs.add(tuple(sorted((pair[0], pair[1]))))
    return [list(pair) for pair in sorted(pairs)]


def _mesh_relpath(path: str, out_dir: Path) -> str:
    """Path relative to the MJCF meshdir (``meshes``)."""
    p = Path(path)
    if not p.is_absolute():
        text = p.as_posix()
        if text.startswith("meshes/"):
            return text[len("meshes/"):]
        candidate = p if p.exists() else out_dir / p
        if not candidate.exists():
            if "meshes/" in text:
                return text.split("meshes/", 1)[1]
            return text
        p = candidate
    try:
        return p.resolve().relative_to((out_dir / "meshes").resolve()).as_posix()
    except ValueError:
        return p.as_posix()


def collider_geom_xml(name: str, collider: col.Collider, out_dir: Path) -> str:
    quat = quat_to_string(rpy_to_quat(collider.pose.rpy))
    pos = _fmt(collider.pose.xyz)
    if collider.type == "box":
        size = [float(v) / 2 for v in collider.params["size"]]
        return (f'      <geom name="{name}" type="box" size="{_fmt(size)}" '
                f'pos="{pos}" quat="{quat}" group="3"/>')
    if collider.type == "cylinder":
        half = float(collider.params["height"]) / 2
        return (f'      <geom name="{name}" type="cylinder" '
                f'size="{float(collider.params["radius"]):.12g} {half:.12g}" '
                f'pos="{pos}" quat="{quat}" group="3"/>')
    if collider.type == "sphere":
        return (f'      <geom name="{name}" type="sphere" '
                f'size="{float(collider.params["radius"]):.12g}" '
                f'pos="{pos}" quat="{quat}" group="3"/>')
    rel = _mesh_relpath(collider.path or "", out_dir)
    mesh_name = name + "_mesh"
    return (f'      <geom name="{name}" type="mesh" mesh="{mesh_name}" '
            f'pos="{pos}" quat="{quat}" group="3"/>')


def _mesh_assets(spec: AssetSpec, colliders: dict[str, list[col.Collider]],
                 out_dir: Path) -> tuple[list[str], list[str]]:
    assets, geoms = [], []
    for link in spec.links:
        visual = f"meshes/visual/{link.name}.obj"
        assets.append(f'    <mesh name="v_{link.name}" file="visual/{link.name}.obj"/>')
        geoms.append(f'      <geom name="v_{link.name}" type="mesh" mesh="v_{link.name}" '
                     f'contype="0" conaffinity="0" group="2" mass="0"/>')
        for index, collider in enumerate(colliders.get(link.name, [])):
            if collider.type == "mesh":
                rel = _mesh_relpath(collider.path or "", out_dir)
                assets.append(f'    <mesh name="c_{link.name}_{index}" '
                              f'file="{rel}"/>')
    return assets, geoms


def _body_xml(spec: AssetSpec, link_name: str, joints_by_child: dict[str, Joint],
              colliders: dict[str, list[col.Collider]], props: dict[str, mp.MassProps],
              priors: dict[str, Any], out_dir: Path, indent: int,
              anchored: bool) -> str:
    pad = "  " * indent
    link = spec.link_by_name(link_name)
    mass = props[link_name]
    # The joint that drives this body lives inside this body in MJCF; the body
    # frame itself is placed at the joint origin.
    parent_joint = joints_by_child.get(link_name)
    if parent_joint is not None:
        quat = quat_to_string(rpy_to_quat(parent_joint.origin_rpy))
        head = (f'{pad}<body name="{link_name}" '
                f'pos="{_fmt(parent_joint.origin_xyz)}" quat="{quat}">')
    else:
        head = f'{pad}<body name="{link_name}">'
    lines = [head]
    if parent_joint is not None:
        lines.extend(_joint_xml(spec, parent_joint, priors, indent + 1))
    lines.append(f'{pad}  <inertial pos="{_fmt(mass.com)}" mass="{mass.mass:.12g}" '
                 f'fullinertia="{_fmt(mass.inertia6())}"/>')
    friction_mu, _friction_source = priors_mod.friction_for(priors, link.material)
    friction_attr = f'friction="{friction_mu:.6g} 0.005 0.0001"' 
    lines.append(f'{pad}  <geom name="v_{link_name}" type="mesh" mesh="v_{link_name}" '
                 f'contype="0" conaffinity="0" group="2" mass="0"/>')
    for index, collider in enumerate(colliders.get(link_name, [])):
        quat = quat_to_string(rpy_to_quat(collider.pose.rpy))
        pos = _fmt(collider.pose.xyz)
        name = f"c_{link_name}_{index}"
        if collider.type == "box":
            size = [float(v) / 2 for v in collider.params["size"]]
            lines.append(f'{pad}  <geom name="{name}" type="box" size="{_fmt(size)}" '
                         f'pos="{pos}" quat="{quat}" group="3" {friction_attr}/>')
        elif collider.type == "cylinder":
            half = float(collider.params["height"]) / 2
            lines.append(f'{pad}  <geom name="{name}" type="cylinder" '
                         f'size="{float(collider.params["radius"]):.12g} {half:.12g}" '
                         f'pos="{pos}" quat="{quat}" group="3" {friction_attr}/>')
        elif collider.type == "sphere":
            lines.append(f'{pad}  <geom name="{name}" type="sphere" '
                         f'size="{float(collider.params["radius"]):.12g}" '
                         f'pos="{pos}" quat="{quat}" group="3" {friction_attr}/>')
        else:
            lines.append(f'{pad}  <geom name="{name}" type="mesh" '
                         f'mesh="c_{link_name}_{index}" pos="{pos}" quat="{quat}" '
                         f'group="3" {friction_attr}/>')

    for joint in spec.children_of(link_name):
        lines.append(_body_xml(spec, joint.child, joints_by_child, colliders, props,
                               priors, out_dir, indent + 1, anchored).rstrip("\n"))
    lines.append(f"{pad}</body>")
    return "\n".join(lines)


def _joint_xml(spec: AssetSpec, joint: Joint, priors: dict[str, Any], indent: int) -> list[str]:
    pad = "  " * indent
    if joint.type == "fixed":
        return []
    attrs = joint_attrs(spec, joint, priors)
    jtype = "hinge" if joint.type in ("revolute", "continuous") else "slide"
    parts = [f'name="{joint.name}"', f'type="{jtype}"', f'axis="{_fmt(joint.axis)}"',
             f'pos="0 0 0"', f'ref="{joint.q0:.12g}"',
             f'damping="{attrs["damping"]:.12g}"',
             f'frictionloss="{attrs["frictionloss"]:.12g}"',
             f'armature="{attrs["armature"]:.12g}"',
             f'stiffness="{attrs["stiffness"]:.12g}"',
             f'springref="{attrs["springref"]:.12g}"']
    if attrs["range"] is not None:
        parts.append(f'range="{_fmt(attrs["range"])}"')
    if attrs.get("solimp_friction"):
        parts.append(f'solimpfriction="{_fmt(attrs["solimp_friction"])}"')
    return [f"{pad}<joint " + " ".join(parts) + "/>"]


def write_mjcf(spec: AssetSpec, out_dir: str | Path,
               colliders: dict[str, list[col.Collider]],
               massprops: dict[str, mp.MassProps], priors: dict[str, Any],
               anchored: bool = False, floor_friction: float = 0.6) -> Path:
    out_dir = Path(out_dir)
    mesh_assets, _ = _mesh_assets(spec, None or {}, out_dir)  # visual meshes only
    # collision mesh assets
    for link in spec.links:
        for index, collider in enumerate(colliders.get(link.name, [])):
            if collider.type == "mesh":
                rel = _mesh_relpath(collider.path or "", out_dir)
                mesh_assets.append(f'    <mesh name="c_{link.name}_{index}" file="{rel}"/>')

    joints_by_child: dict[str, Joint] = {joint.child: joint for joint in spec.joints}

    body_lines = []
    for link in spec.links:
        if link.parent_joint is not None:
            continue
        root_pos = "0 0 0" if anchored else f"0 0 {ROOT_HEIGHT_M}"
        chunk = _body_xml(spec, link.name, joints_by_child, colliders, massprops,
                          priors, out_dir, indent=2, anchored=anchored)
        # inject root pos + freejoint after the <body ...> line
        first_newline = chunk.index("\n")
        head = chunk[:first_newline].rstrip()
        tail = chunk[first_newline + 1:]
        head = head[:-1] + f' pos="{root_pos}">'
        body_lines.append(head)
        if not anchored:
            body_lines.append(f'      <freejoint name="{link.name}_free"/>')
        body_lines.append(tail)

    equality = []
    for joint in spec.joints:
        if joint.mimic:
            master = spec.joint_by_name(joint.mimic.joint)
            # MuJoCo evaluates joint equality on (qpos - ref).  With ref=q0
            # this shifts the constant: q1 = b + m*q2 becomes
            # (q1-q0_1) = (b + m*q0_2 - q0_1) + m*(q2-q0_2).
            offset = joint.mimic.offset + joint.mimic.multiplier * master.q0 - joint.q0
            override = (spec.physics_override or {}).get("joints", {}).get(joint.name, {})
            solver = override.get("mimic_solver") or {}
            extra = ""
            if solver.get("solref"):
                extra += f' solref="{_fmt(solver["solref"])}"'
            if solver.get("solimp"):
                extra += f' solimp="{_fmt(solver["solimp"])}"'
            equality.append(
                f'    <joint joint1="{joint.name}" joint2="{joint.mimic.joint}" '
                f'polycoef="{offset:.12g} {joint.mimic.multiplier:.12g} 0 0 0"{extra}/>')

    excludes = collect_excludes(spec)
    contact = [f'    <exclude body1="{a}" body2="{b}"/>' for a, b in excludes]

    xml = ['<mujoco model="' + spec.asset_id + '">',
           '  <compiler angle="radian" meshdir="meshes" autolimits="true"/>',
           '  <asset>'] + mesh_assets + ['  </asset>', '  <worldbody>']
    xml += body_lines
    xml += ['  </worldbody>']
    if equality:
        xml += ['  <equality>'] + equality + ['  </equality>']
    if contact:
        xml += ['  <contact>'] + contact + ['  </contact>']
    xml.append('</mujoco>')
    path = out_dir / "object.xml"
    path.write_text("\n".join(xml) + "\n", encoding="utf-8")
    write_scene(spec, out_dir, floor_friction=floor_friction)
    return path


def write_scene(spec: AssetSpec, out_dir: str | Path,
                floor_friction: float = 0.6) -> Path:
    out_dir = Path(out_dir)
    tilt_deg = float((spec.scene or {}).get("floor_tilt_deg", 0.0))
    tilt = math.radians(tilt_deg)
    quat = quat_to_string(rpy_to_quat((tilt, 0.0, 0.0)))
    xml = f"""<mujoco model="{spec.asset_id}_scene">
  <include file="object.xml"/>
  <option timestep="{TIMESTEP}" gravity="0 0 -9.81"/>
  <worldbody>
    <light name="key" pos="0 0 3" dir="0 0 -1" directional="true"/>
    <geom name="floor" type="plane" size="2 2 0.1" pos="0 0 0" quat="{quat}"
          contype="1" conaffinity="1" condim="3"
          friction="{floor_friction:.6g} 0.005 0.0001"/>
  </worldbody>
</mujoco>
"""
    path = out_dir / "scene.xml"
    path.write_text(xml, encoding="utf-8")
    return path


def write_physics_json(spec: AssetSpec, out_dir: str | Path,
                       colliders: dict[str, list[col.Collider]],
                       massprops: dict[str, mp.MassProps], priors: dict[str, Any],
                       excludes: list[list[str]]) -> Path:
    links: dict[str, Any] = {}
    for link in spec.links:
        props = massprops[link.name]
        density, density_source = priors_mod.density_for(priors, link.material)
        links[link.name] = {
            "source_name": link.name,
            "mass": props.mass,
            "center_of_mass": [float(v) for v in props.com],
            "inertia": dict(zip(("ixx", "iyy", "izz", "ixy", "ixz", "iyz"),
                                [float(v) for v in props.inertia6()])),
            "density_kg_m3": density,
            "density_source": density_source,
            "mass_source": props.source,
            "colliders": [{"path": str(c.path or ""), "type": c.type,
                           "params": c.params,
                           "pose": {"xyz": list(c.pose.xyz), "rpy": list(c.pose.rpy)}}
                          for c in colliders.get(link.name, [])],
        }
    joints: dict[str, Any] = {}
    for joint in spec.joints:
        attrs = joint_attrs(spec, joint, priors)
        joints[joint.name] = {
            "type": joint.type, "parent": joint.parent, "child": joint.child,
            "axis": list(joint.axis), "limits": list(joint.limits) if joint.limits else None,
            "q0": joint.q0, "damping": attrs["damping"],
            "friction": attrs["frictionloss"], "stiffness": attrs["stiffness"],
            "springref": attrs["springref"], "behavior": attrs["behavior"],
            "damping_source": attrs["damping_source"],
            "friction_source": attrs["frictionloss_source"],
            "mimic": ({"joint": joint.mimic.joint,
                       "multiplier": joint.mimic.multiplier,
                       "offset": joint.mimic.offset} if joint.mimic else None),
            "solimp_friction": attrs.get("solimp_friction"),
            "mimic_solver": (spec.physics_override or {}).get("joints", {})
                            .get(joint.name, {}).get("mimic_solver"),
        }
    payload = {
        "schema_version": 1,
        "object_id": spec.asset_id,
        "authority": "estimated_not_measured",
        "frame": "canonical_urdf_link_local_z_up",
        "units": {"length": "m", "mass": "kg", "inertia": "kg*m^2"},
        "assumptions": {
            "decomposition": priors["decomposition"],
            "priors_source": priors.get("source", ""),
            "priors_samples": priors.get("samples", 0),
        },
        "links": links,
        "joints": joints,
        "collision_exclusions": excludes,
    }
    path = Path(out_dir) / "physics.json"
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")
    return path
