"""AssetSpec: the single intermediate representation of p2s (T3).

This module must stay importable with only the Python standard library,
because Blender's bundled Python imports it directly (`import bpy` is allowed
only in `blender_impl.py`).

Coordinate and unit conventions (plan section 4):
  * right-handed, +Z up, -Y front, metres, radians;
  * pose rpy = extrinsic XYZ (Rz(yaw) @ Ry(pitch) @ Rx(roll));
  * rotations are only converted at glTF import/export boundaries.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

JOINT_TYPES = ("fixed", "revolute", "continuous", "prismatic")
PARAM_SOURCES = ("measured", "assumed")

#: Primitive registry: required params, optional defaults and range checks.
PRIMITIVES: dict[str, dict[str, Any]] = {
    "box": {"required": ("size",)},
    "rounded_box": {"required": ("size", "radius")},
    "cylinder": {"required": ("radius", "height")},
    "sphere": {"required": ("radius",)},
    "extrude": {"required": ("profile", "height"),
                "defaults": {"holes": [], "cap": True}},
    "revolve": {"required": ("profile",),
                "defaults": {"angle_deg": 360.0}},
    "loft": {"required": ("profiles",)},
    "tube": {"required": ("path", "radius"),
             "defaults": {"segments": 24, "closed": False}},
    "mesh_file": {"required": ("path",)},
}


class SpecError(ValueError):
    """Raised when an AssetSpec violates the schema."""


def _is_symbolic(value: Any) -> bool:
    """A scalar tensor from the Phase 2 twin evaluator (no torch import here)."""
    return hasattr(value, "detach") and hasattr(value, "shape") and not isinstance(
        value, (str, bytes))


def _vec(value: Sequence[float], n: int, name: str) -> tuple[Any, ...]:
    items = list(value)
    if len(items) != n:
        raise SpecError(f"{name} needs {n} numbers, got {len(items)}")
    out: list[Any] = []
    for v in items:
        if _is_symbolic(v):
            out.append(v)
        else:
            try:
                out.append(float(v))
            except (TypeError, ValueError) as exc:
                raise SpecError(f"{name} must be numeric, got {value!r}") from exc
    return tuple(out)


def _positive(value: Any, name: str, allow_zero: bool = False) -> Any:
    if _is_symbolic(value):
        # Range checks on fitted values happen on the numeric path only; the
        # optimizer keeps tensors inside their declared bounds.
        return value
    value = float(value)
    if value < 0 or (value == 0 and not allow_zero):
        raise SpecError(f"{name} must be {'non-negative' if allow_zero else 'positive'}, "
                        f"got {value}")
    return value


@dataclass(order=True)
class Pose:
    xyz: tuple[float, float, float] = (0.0, 0.0, 0.0)
    rpy: tuple[float, float, float] = (0.0, 0.0, 0.0)

    def __post_init__(self) -> None:
        self.xyz = _vec(self.xyz, 3, "pose.xyz")
        self.rpy = _vec(self.rpy, 3, "pose.rpy")

    def to_dict(self) -> dict[str, list[float]]:
        return {"xyz": list(self.xyz), "rpy": list(self.rpy)}

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "Pose":
        data = data or {}
        return cls(tuple(data.get("xyz", (0, 0, 0))), tuple(data.get("rpy", (0, 0, 0))))


@dataclass
class Solid:
    primitive: str
    params: dict[str, Any]
    pose: Pose = field(default_factory=Pose)
    material: str | None = None

    def validate(self) -> None:
        if self.primitive not in PRIMITIVES:
            raise SpecError(f"unknown primitive {self.primitive!r}; "
                            f"known: {sorted(PRIMITIVES)}")
        spec = PRIMITIVES[self.primitive]
        params = {**spec.get("defaults", {}), **self.params}
        missing = [k for k in spec["required"] if k not in params]
        if missing:
            raise SpecError(f"{self.primitive} missing params {missing}")
        self.params = params
        p = params
        if self.primitive == "box":
            self._size(p["size"])
        elif self.primitive == "rounded_box":
            size = self._size(p["size"])
            radius = _positive(p["radius"], "rounded_box.radius", allow_zero=True)
            if not (_is_symbolic(radius) or any(_is_symbolic(v) for v in size)):
                if radius > min(size) / 2 + 1e-12:
                    raise SpecError("rounded_box.radius exceeds half the smallest size")
        elif self.primitive == "cylinder":
            _positive(p["radius"], "cylinder.radius")
            _positive(p["height"], "cylinder.height")
        elif self.primitive == "sphere":
            _positive(p["radius"], "sphere.radius")
        elif self.primitive == "extrude":
            self._polygon(p["profile"], "extrude.profile")
            for hole in p.get("holes", []):
                self._polygon(hole, "extrude.holes[]")
            _positive(p["height"], "extrude.height")
        elif self.primitive == "revolve":
            prof = p["profile"]
            if len(prof) < 2:
                raise SpecError("revolve.profile needs at least 2 points")
            for pt in prof:
                _vec(pt, 2, "revolve.profile[]")
                if not _is_symbolic(pt[0]) and float(pt[0]) < 0:
                    raise SpecError("revolve.profile radius must be non-negative")
            angle = p.get("angle_deg", 360.0)
            if not _is_symbolic(angle) and not 0 < float(angle) <= 360:
                raise SpecError("revolve.angle_deg must be in (0, 360]")
        elif self.primitive == "loft":
            if len(p["profiles"]) < 2:
                raise SpecError("loft.profiles needs at least 2 sections")
            for sec in p["profiles"]:
                self._polygon(sec, "loft.profiles[]")
        elif self.primitive == "tube":
            if len(p["path"]) < 2:
                raise SpecError("tube.path needs at least 2 points")
            for pt in p["path"]:
                _vec(pt, 3, "tube.path[]")
            _positive(p["radius"], "tube.radius")
            if int(p.get("segments", 24)) < 3:
                raise SpecError("tube.segments must be >= 3")
        elif self.primitive == "mesh_file":
            path = p["path"]
            if not isinstance(path, str) or not path:
                raise SpecError("mesh_file.path must be a non-empty string")

    @staticmethod
    def _size(size: Any) -> tuple[float, ...]:
        out = _vec(size, 3, "size")
        for v in out:
            _positive(v, "size")
        return out

    @staticmethod
    def _polygon(points: Any, name: str) -> None:
        if not isinstance(points, (list, tuple)) or len(points) < 3:
            raise SpecError(f"{name} needs at least 3 points")
        for pt in points:
            _vec(pt, 2, name + "[]")

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"primitive": self.primitive,
                                "params": _jsonable(self.params),
                                "pose": self.pose.to_dict()}
        if self.material is not None:
            data["material"] = self.material
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Solid":
        return cls(primitive=str(data["primitive"]),
                   params=dict(data.get("params") or {}),
                   pose=Pose.from_dict(data.get("pose")),
                   material=data.get("material"))


@dataclass
class Mimic:
    joint: str
    multiplier: float = 1.0
    offset: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {"joint": self.joint, "multiplier": self.multiplier,
                "offset": self.offset}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Mimic":
        return cls(joint=str(data["joint"]),
                   multiplier=float(data.get("multiplier", 1.0)),
                   offset=float(data.get("offset", 0.0)))


@dataclass
class Link:
    name: str
    parent_joint: str | None = None
    solids: list[Solid] = field(default_factory=list)
    material: str | None = None
    collision_override: list[Solid] | None = None

    def validate(self) -> None:
        if not self.name:
            raise SpecError("link name must not be empty")
        if not self.solids:
            raise SpecError(f"link {self.name!r} has no solids")
        for solid in self.solids:
            solid.validate()
        for solid in self.collision_override or []:
            solid.validate()

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"name": self.name,
                                "solids": [s.to_dict() for s in self.solids]}
        if self.parent_joint is not None:
            data["parent_joint"] = self.parent_joint
        if self.material is not None:
            data["material"] = self.material
        if self.collision_override is not None:
            data["collision_override"] = [s.to_dict() for s in self.collision_override]
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Link":
        return cls(name=str(data["name"]),
                   parent_joint=data.get("parent_joint"),
                   solids=[Solid.from_dict(s) for s in data.get("solids", [])],
                   material=data.get("material"),
                   collision_override=([Solid.from_dict(s) for s in data["collision_override"]]
                                       if data.get("collision_override") is not None else None))


@dataclass
class Joint:
    name: str
    type: str
    parent: str
    child: str
    origin_xyz: tuple[float, float, float] = (0.0, 0.0, 0.0)
    origin_rpy: tuple[float, float, float] = (0.0, 0.0, 0.0)
    axis: tuple[float, float, float] = (1.0, 0.0, 0.0)
    limits: tuple[float, float] | None = None
    q0: float = 0.0
    mimic: Mimic | None = None
    contact_exempt: list[dict[str, str]] = field(default_factory=list)

    def validate(self, link_names: set[str], joint_names: set[str]) -> None:
        if not self.name:
            raise SpecError("joint name must not be empty")
        if self.type not in JOINT_TYPES:
            raise SpecError(f"joint {self.name!r}: type must be one of {JOINT_TYPES}")
        if self.parent not in link_names:
            raise SpecError(f"joint {self.name!r}: unknown parent {self.parent!r}")
        if self.child not in link_names:
            raise SpecError(f"joint {self.name!r}: unknown child {self.child!r}")
        if self.parent == self.child:
            raise SpecError(f"joint {self.name!r}: parent == child")
        self.origin_xyz = _vec(self.origin_xyz, 3, f"{self.name}.origin_xyz")
        self.origin_rpy = _vec(self.origin_rpy, 3, f"{self.name}.origin_rpy")
        self.axis = _vec(self.axis, 3, f"{self.name}.axis")
        if self.type != "fixed" and math.isclose(math.sqrt(sum(a * a for a in self.axis)), 0.0):
            raise SpecError(f"joint {self.name!r}: axis must be non-zero")
        self.q0 = float(self.q0)
        if self.limits is not None:
            lo, hi = _vec(self.limits, 2, f"{self.name}.limits")
            if lo > hi:
                raise SpecError(f"joint {self.name!r}: limits [{lo}, {hi}] are reversed")
            self.limits = (lo, hi)
            if not (lo - 1e-9 <= self.q0 <= hi + 1e-9):
                raise SpecError(f"joint {self.name!r}: q0={self.q0} outside limits {self.limits}")
        elif self.type in ("revolute", "prismatic"):
            raise SpecError(f"joint {self.name!r}: {self.type} needs limits")
        if self.mimic is not None:
            if self.mimic.joint not in joint_names:
                raise SpecError(f"joint {self.name!r}: mimic target {self.mimic.joint!r} unknown")
            if self.mimic.joint == self.name:
                raise SpecError(f"joint {self.name!r}: mimic of itself")
        for other in self.contact_exempt:
            if not isinstance(other, dict) or "link" not in other:
                raise SpecError(f"joint {self.name!r}: contact_exempt entries need "
                                f"{{'link': ..., 'reason': ...}}")
            if other["link"] not in link_names:
                raise SpecError(f"joint {self.name!r}: contact_exempt {other['link']!r} unknown")
            if other["link"] == self.child:
                raise SpecError(f"joint {self.name!r}: cannot exempt its own child link")

    def absolute_limits(self) -> tuple[float, float] | None:
        if self.limits is not None:
            return self.limits
        if self.type == "continuous":
            return (-math.pi, math.pi)
        return None

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "name": self.name, "type": self.type, "parent": self.parent,
            "child": self.child, "origin_xyz": list(self.origin_xyz),
            "origin_rpy": list(self.origin_rpy), "axis": list(self.axis),
            "q0": self.q0,
        }
        if self.limits is not None:
            data["limits"] = list(self.limits)
        if self.mimic is not None:
            data["mimic"] = self.mimic.to_dict()
        if self.contact_exempt:
            data["contact_exempt"] = [dict(x) for x in self.contact_exempt]
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Joint":
        limits = data.get("limits")
        return cls(
            name=str(data["name"]), type=str(data["type"]),
            parent=str(data["parent"]), child=str(data["child"]),
            origin_xyz=tuple(data.get("origin_xyz", (0, 0, 0))),
            origin_rpy=tuple(data.get("origin_rpy", (0, 0, 0))),
            axis=tuple(data.get("axis", (1, 0, 0))),
            limits=tuple(limits) if limits is not None else None,
            q0=float(data.get("q0", 0.0)),
            mimic=Mimic.from_dict(data["mimic"]) if data.get("mimic") else None,
            contact_exempt=list(data.get("contact_exempt") or []),        )


@dataclass
class AssetSpec:
    asset_id: str
    links: list[Link] = field(default_factory=list)
    joints: list[Joint] = field(default_factory=list)
    materials: dict[str, Any] = field(default_factory=dict)
    params: dict[str, dict[str, Any]] = field(default_factory=dict)
    frame: dict[str, Any] = field(default_factory=lambda: {
        "handedness": "right", "up_axis": "+z", "front_axis": "-y",
        "units": "m", "rotation_rpy_convention": "extrinsic XYZ: Rz(yaw) @ Ry(pitch) @ Rx(roll)",
    })
    physics_override: dict[str, Any] | None = None
    contact_exclusions: list[list[str]] = field(default_factory=list)
    scene: dict[str, Any] = field(default_factory=dict)
    source: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> "AssetSpec":
        if not self.asset_id:
            raise SpecError("asset_id must not be empty")
        names = [link.name for link in self.links]
        if len(names) != len(set(names)):
            raise SpecError(f"duplicate link names: {names}")
        link_names = set(names)
        joint_names = [joint.name for joint in self.joints]
        if len(joint_names) != len(set(joint_names)):
            raise SpecError(f"duplicate joint names: {joint_names}")
        joints_set = set(joint_names)
        children: dict[str, str] = {}
        for joint in self.joints:
            joint.validate(link_names, joints_set)
            if joint.child in children:
                raise SpecError(f"link {joint.child!r} is child of two joints "
                                f"({children[joint.child]!r}, {joint.name!r})")
            children[joint.child] = joint.name
        for link in self.links:
            link.validate()
            link.parent_joint = children.get(link.name)
        for name, meta in self.params.items():
            if meta.get("source") not in PARAM_SOURCES:
                raise SpecError(f"param {name!r}: source must be one of {PARAM_SOURCES}")
        roots = [link.name for link in self.links if link.parent_joint is None]
        if not roots:
            raise SpecError("spec has no root link")
        self.frame.setdefault("up_axis", "+z")
        self.frame.setdefault("front_axis", "-y")
        self.frame.setdefault("units", "m")
        return self

    def link_by_name(self, name: str) -> Link:
        for link in self.links:
            if link.name == name:
                return link
        raise KeyError(name)

    def joint_by_name(self, name: str) -> Joint:
        for joint in self.joints:
            if joint.name == name:
                return joint
        raise KeyError(name)

    def children_of(self, link_name: str) -> list[Joint]:
        return [j for j in self.joints if j.parent == link_name]

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "asset_id": self.asset_id,
            "frame": self.frame,
            "links": [link.to_dict() for link in self.links],
            "joints": [joint.to_dict() for joint in self.joints],
            "materials": _jsonable(self.materials),
            "params": _jsonable(self.params),
        }
        if self.physics_override is not None:
            data["physics_override"] = _jsonable(self.physics_override)
        if self.contact_exclusions:
            data["contact_exclusions"] = [list(pair) for pair in self.contact_exclusions]
        if self.scene:
            data["scene"] = _jsonable(self.scene)
        if self.source:
            data["source"] = _jsonable(self.source)
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AssetSpec":
        spec = cls(
            asset_id=str(data["asset_id"]),
            links=[Link.from_dict(x) for x in data.get("links", [])],
            joints=[Joint.from_dict(x) for x in data.get("joints", [])],
            materials=dict(data.get("materials") or {}),
            params=dict(data.get("params") or {}),
            physics_override=data.get("physics_override"),
            contact_exclusions=[list(p) for p in data.get("contact_exclusions") or []],
            scene=dict(data.get("scene") or {}),
            source=dict(data.get("source") or {}),
        )
        if data.get("frame"):
            spec.frame = dict(data["frame"])
        return spec

    def to_json(self, path: str | Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False) + "\n",
                        encoding="utf-8")
        return path

    @classmethod
    def from_json(cls, path: str | Path) -> "AssetSpec":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def load_spec(path: str | Path) -> AssetSpec:
    return AssetSpec.from_json(path)


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, Path):
        return str(value)
    if _is_symbolic(value):
        return float(value.detach().cpu())
    return value


def iter_solid_paths(spec: AssetSpec) -> Iterable[tuple[str, str]]:
    """Yield (link_name, mesh path) for every mesh_file solid."""
    for link in spec.links:
        for solid in link.solids + list(link.collision_override or []):
            if solid.primitive == "mesh_file":
                yield link.name, str(solid.params["path"])
