"""Execute a DSL program on the tensor side (P1 step 3).

`run_program` executes ``program.py`` with an optional mapping of fitted
constants: `p.param` returns the supplied differentiable scalar when present.
`evaluate` turns the resulting :class:`AssetSpec` into a :class:`TwinScene`
of per-Link meshes in link-local coordinates plus each Link's world pose at
``q0``.

Topology is fixed: a nominal numeric execution is performed first (see
:class:`TwinProgram`), which populates the triangulation cache used by the
primitive kernels for every later parameter set.
"""

from __future__ import annotations

import math
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

import torch

from p2s.dsl.api import parameter_values
from p2s.dsl.spec import AssetSpec
from p2s.dsl.twin.kernels import (
    BATCHERS,
    _first_tensor,
    _iter_tensors,
    _ref_of,
    _as_scalar,
    _stack,
    build_primitive,
    build_primitives,
    rotation_matrix,
    transform_points,
)

DEFAULT_RES: dict[str, int] = {
    "cylinder_segments": 64,
    "sphere_segments": 48,
    "sphere_rings": 24,
    "revolve_segments": 64,
    "rounded_box_subdiv": 8,
}


# --------------------------------------------------------------------------
# program execution
# --------------------------------------------------------------------------

def _read_source(program: str | Path) -> tuple[str, str]:
    if isinstance(program, Path):
        return program.read_text(encoding="utf-8"), str(program)
    text = str(program)
    if "\n" not in text:
        path = Path(text)
        if path.exists():
            return path.read_text(encoding="utf-8"), str(path)
    return text, "<program>"


_CODE_CACHE: dict[int, Any] = {}
_NAMESPACES: dict[tuple, dict[str, Any]] = {}


def _compiled(source: str, filename: str):
    """Compile a program once; every fit evaluation re-executes it."""
    key = hash((filename, source))
    code = _CODE_CACHE.get(key)
    if code is None:
        code = compile(source, filename, "exec")
        _CODE_CACHE[key] = code
    return code


def run_program(program: str | Path,
                values: Mapping[str, Any] | None = None) -> AssetSpec:
    """Execute a program and return its spec.

    Program files end with ``p.build()``; the spec is the namespace's ``p``.
    """
    source, filename = _read_source(program)
    # Reuse one namespace per program so module-level caches in authored
    # programs survive repeated fit evaluations (the top-level code still
    # re-runs and rebinds its names).
    import os
    if os.environ.get("P2S_FRESH_NAMESPACE"):
        namespace = {"__name__": "p2s_program", "__file__": filename}
    else:
        namespace = _NAMESPACES.setdefault(
            (filename, id(_compiled(source, filename))),
            {"__name__": "p2s_program", "__file__": filename})
    inserted = False
    if filename != "<program>":
        parent = str(Path(filename).resolve().parent)
        if parent not in sys.path:
            sys.path.insert(0, parent)
            inserted = True
    try:
        with parameter_values(values):
            exec(_compiled(source, filename), namespace)
    finally:
        if inserted:
            try:
                sys.path.remove(parent)
            except ValueError:
                pass
    if "p" not in namespace:
        raise ValueError(f"program {filename} did not define `p`")
    return namespace["p"].spec


# --------------------------------------------------------------------------
# scene representation
# --------------------------------------------------------------------------

@dataclass
class TwinLink:
    name: str
    verts: torch.Tensor          # (V, 3) in link-local coordinates
    faces: torch.Tensor          # (F, 3)
    pose: torch.Tensor           # (4, 4) link-local -> world at q0

    def world_verts(self) -> torch.Tensor:
        rot = self.pose[:3, :3]
        trans = self.pose[:3, 3]
        return self.verts @ rot.transpose(0, 1) + trans

    def to(self, device: torch.device | str) -> "TwinLink":
        return TwinLink(self.name, self.verts.to(device), self.faces.to(device),
                        self.pose.to(device))


@dataclass
class TwinScene:
    links: list[TwinLink]
    values: dict[str, Any] = field(default_factory=dict)
    object_pose: torch.Tensor | None = None

    @property
    def names(self) -> list[str]:
        return [link.name for link in self.links]

    def world_verts(self) -> torch.Tensor:
        return torch.cat([link.world_verts() for link in self.links], dim=0)

    def vertices(self) -> torch.Tensor:
        return torch.cat([link.verts for link in self.links], dim=0)

    def faces(self) -> torch.Tensor:
        out = []
        offset = 0
        for link in self.links:
            out.append(link.faces + offset)
            offset += link.verts.shape[0]
        return torch.cat(out, dim=0)

    def link_ids(self) -> torch.Tensor:
        ids = []
        for index, link in enumerate(self.links):
            ids.append(torch.full((link.verts.shape[0],), index, dtype=torch.long,
                                  device=link.verts.device))
        return torch.cat(ids, dim=0)

    def bbox(self) -> tuple[torch.Tensor, torch.Tensor]:
        verts = self.world_verts()
        return verts.min(dim=0).values, verts.max(dim=0).values

    def to(self, device: torch.device | str) -> "TwinScene":
        return TwinScene([link.to(device) for link in self.links],
                         dict(self.values),
                         self.object_pose.to(device) if self.object_pose is not None else None)

    @property
    def device(self) -> torch.device:
        return self.links[0].verts.device if self.links else torch.device("cpu")


# --------------------------------------------------------------------------
# homogeneous transforms
# --------------------------------------------------------------------------

def _homogeneous(rot: torch.Tensor, trans: torch.Tensor) -> torch.Tensor:
    zero = torch.zeros_like(trans[0])
    one = torch.ones_like(trans[0])
    top = torch.cat([rot, trans[:, None]], dim=1)
    bottom = torch.stack([zero, zero, zero, one])[None]
    return torch.cat([top, bottom], dim=0)


def _translation(xyz: Sequence[Any], ref) -> torch.Tensor:
    v = _stack(xyz, ref)
    return _homogeneous(torch.eye(3, dtype=ref[0], device=ref[1]), v)


def _axis_angle(axis: Sequence[Any], angle: Any, ref) -> torch.Tensor:
    a = _stack(axis, ref)
    a = a / torch.linalg.vector_norm(a).clamp_min(1e-12)
    theta = _as_scalar(angle, ref)
    k = torch.stack([
        torch.stack([_as_scalar(0.0, ref), -a[2], a[1]]),
        torch.stack([a[2], _as_scalar(0.0, ref), -a[0]]),
        torch.stack([-a[1], a[0], _as_scalar(0.0, ref)]),
    ])
    eye = torch.eye(3, dtype=ref[0], device=ref[1])
    return eye + torch.sin(theta) * k + (1.0 - torch.cos(theta)) * (k @ k)


def _joint_motion(joint, ref) -> torch.Tensor:
    eye4 = torch.eye(4, dtype=ref[0], device=ref[1])
    if joint.type in ("revolute", "continuous") and abs(float(joint.q0)) > 0:
        rot = _axis_angle(joint.axis, float(joint.q0), ref)
        return _homogeneous(rot, torch.zeros(3, dtype=ref[0], device=ref[1]))
    if joint.type == "prismatic" and abs(float(joint.q0)) > 0:
        axis = _stack(joint.axis, ref)
        axis = axis / torch.linalg.vector_norm(axis).clamp_min(1e-12)
        return _translation(axis * float(joint.q0), ref)
    return eye4


def link_world_poses(spec: AssetSpec, ref) -> dict[str, torch.Tensor]:
    """World transform of every Link at q0, following the joint tree."""
    by_child = {joint.child: joint for joint in spec.joints}
    cache: dict[str, torch.Tensor] = {}

    def pose_of(name: str, depth: int = 0) -> torch.Tensor:
        if depth > len(spec.links) + 1:
            raise ValueError(f"joint cycle while placing link {name!r}")
        if name in cache:
            return cache[name]
        joint = by_child.get(name)
        if joint is None:
            out = torch.eye(4, dtype=ref[0], device=ref[1])
        else:
            parent = pose_of(joint.parent, depth + 1)
            origin = _translation(joint.origin_xyz, ref) @ _homogeneous(
                rotation_matrix(joint.origin_rpy, ref),
                torch.zeros(3, dtype=ref[0], device=ref[1]))
            out = parent @ origin @ _joint_motion(joint, ref)
        cache[name] = out
        return out

    return {link.name: pose_of(link.name) for link in spec.links}


# --------------------------------------------------------------------------
# evaluation
# --------------------------------------------------------------------------

def _zero_rpy(rpy: Sequence[Any]) -> bool:
    """True when a solid pose needs no rotation (the common case)."""
    for value in rpy:
        if isinstance(value, torch.Tensor):
            if bool((value.detach() != 0).any()):
                return False
        elif float(value) != 0.0:
            return False
    return True


def _joints_static(spec: AssetSpec) -> bool:
    """True when no joint field is a fitted tensor (poses are reusable)."""
    return all(
        _first_tensor([joint.origin_xyz, joint.origin_rpy, joint.axis,
                       joint.q0]) is None
        for joint in spec.joints)


def _solid_params(solid, base: Path | None,
                  ref: tuple[torch.dtype, torch.device]) -> dict[str, Any]:
    params = dict(solid.params)
    if solid.primitive == "mesh_file":
        if base is not None:
            path = Path(str(params["path"]))
            if not path.is_absolute():
                params["path"] = str((base / path).resolve())
        params["_dtype_probe"] = torch.zeros((), dtype=ref[0], device=ref[1])
    return params


def evaluate(program: str | Path | AssetSpec,
             values: Mapping[str, Any] | None = None,
             res: Mapping[str, int] | None = None,
             object_xyz: Sequence[Any] = (0.0, 0.0, 0.0),
             object_rpy: Sequence[Any] = (0.0, 0.0, 0.0),
             topology_prefix: str | None = None,
             base_dir: str | Path | None = None,
             link_poses: dict[str, torch.Tensor] | None = None) -> TwinScene:
    spec = program if isinstance(program, AssetSpec) else run_program(program, values)
    values = dict(values or {})
    base = Path(base_dir) if base_dir is not None else None
    ref = _ref_of(values, object_xyz, object_rpy)
    res = {**DEFAULT_RES, **dict(res or {})}

    if link_poses is not None and not _joints_static(spec):
        # A program may derive joint origins from fitted constants; those
        # poses cannot come from the nominal trace.
        link_poses = None
    if link_poses is None:
        link_poses = link_world_poses(spec, ref)
    obj_pose = _translation(object_xyz, ref) @ _homogeneous(
        rotation_matrix(object_rpy, ref),
        torch.zeros(3, dtype=ref[0], device=ref[1]))

    links: list[TwinLink] = []
    for link_index, link in enumerate(spec.links):
        params_by_solid = [_solid_params(solid, base, ref) for solid in link.solids]
        built: list[Any] = [None] * len(link.solids)
        groups: dict[str, list[int]] = {}
        for solid_index, solid in enumerate(link.solids):
            if solid.primitive in BATCHERS:
                groups.setdefault(solid.primitive, []).append(solid_index)
        for primitive, indices in groups.items():
            outputs = build_primitives(
                primitive, [params_by_solid[i] for i in indices], res)
            for index, output in zip(indices, outputs):
                built[index] = output
        for solid_index, solid in enumerate(link.solids):
            if built[solid_index] is None:
                solid_res = dict(res)
                if topology_prefix is not None:
                    solid_res["topology_key"] = (topology_prefix, link_index,
                                                 solid_index)
                built[solid_index] = build_primitive(
                    solid.primitive, params_by_solid[solid_index], solid_res)

        verts_parts: list[torch.Tensor] = []
        faces_parts: list[torch.Tensor] = []
        offset = 0
        for solid, (verts, faces) in zip(link.solids, built):
            verts = verts.to(dtype=ref[0], device=ref[1])
            faces = faces.to(device=ref[1])
            if _zero_rpy(solid.pose.rpy):
                verts = verts + _stack(solid.pose.xyz, ref)
            else:
                verts = transform_points(verts, solid.pose.xyz, solid.pose.rpy)
            verts_parts.append(verts)
            faces_parts.append(faces + offset)
            offset += verts.shape[0]
        if not verts_parts:
            raise ValueError(f"link {link.name!r} has no solids")
        links.append(TwinLink(
            name=link.name,
            verts=torch.cat(verts_parts, dim=0),
            faces=torch.cat(faces_parts, dim=0),
            pose=obj_pose @ link_poses[link.name],
        ))
    return TwinScene(links, values, obj_pose)


class TwinProgram:
    """Repeated tensor evaluation of one program with a fixed topology.

    The constructor executes the program once with its declared (numeric)
    constants, so every cap triangulation is fixed before fitting perturbs
    the values.
    """

    def __init__(self, program: str | Path,
                 res: Mapping[str, int] | None = None):
        self.source = program
        self.res = dict(res or {})
        text, filename = _read_source(program)
        import hashlib
        self.topology_prefix = filename if filename != "<program>" else \
            hashlib.sha1(text.encode("utf-8")).hexdigest()
        self.base_dir = Path(filename).resolve().parent if filename != "<program>" else None
        nominal = run_program(program, None)
        evaluate(nominal, None, self.res,
                 topology_prefix=self.topology_prefix,
                 base_dir=self.base_dir)  # populate topology cache
        # The joint tree is part of the fixed topology; the poses are cached
        # per dtype/device and reused (evaluate recomputes them when a joint
        # field itself carries a fitted tensor).
        self._nominal_spec = nominal
        self._pose_cache: dict[tuple, dict[str, torch.Tensor]] = {}

    def _link_poses(self, ref) -> dict[str, torch.Tensor]:
        key = (ref[0], ref[1])
        poses = self._pose_cache.get(key)
        if poses is None:
            poses = link_world_poses(self._nominal_spec, ref)
            self._pose_cache[key] = poses
        return poses

    def evaluate(self, values: Mapping[str, Any] | None = None,
                 object_xyz: Sequence[Any] = (0.0, 0.0, 0.0),
                 object_rpy: Sequence[Any] = (0.0, 0.0, 0.0)) -> TwinScene:
        ref = _ref_of(values, object_xyz, object_rpy)
        return evaluate(self.source, values, self.res, object_xyz, object_rpy,
                        topology_prefix=self.topology_prefix,
                        base_dir=self.base_dir,
                        link_poses=self._link_poses(ref))
