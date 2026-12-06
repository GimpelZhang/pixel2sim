"""Mass properties for links built from colliders (T7)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import trimesh

from p2s.physics_export import colliders as col
from p2s.physics_export.transforms import rotation_matrix


@dataclass
class MassProps:
    mass: float
    com: np.ndarray
    inertia: np.ndarray            # 3x3 about COM, body frame
    source: str = "computed"
    collider_aabb: tuple[np.ndarray, np.ndarray] | None = None

    def inertia6(self) -> tuple[float, float, float, float, float, float]:
        i = self.inertia
        return (float(i[0, 0]), float(i[1, 1]), float(i[2, 2]),
                float(i[0, 1]), float(i[0, 2]), float(i[1, 2]))


def _collider_mesh(collider: col.Collider, base_dir: Path) -> trimesh.Trimesh | None:
    if collider.mesh is not None:
        return collider.mesh
    if collider.path:
        path = Path(collider.path)
        if not path.is_absolute():
            path = base_dir / path
        if path.exists():
            try:
                mesh = trimesh.load(path, force="mesh")
                if isinstance(mesh, trimesh.Trimesh):
                    mesh.merge_vertices()
                return mesh
            except Exception:
                return None
    return None


def collider_volume(collider: col.Collider, base_dir: Path) -> float:
    if collider.type == "box":
        sx, sy, sz = collider.params["size"]
        return float(sx * sy * sz)
    if collider.type == "cylinder":
        return float(np.pi * float(collider.params["radius"]) ** 2
                     * float(collider.params["height"]))
    if collider.type == "sphere":
        return float(4.0 / 3.0 * np.pi * float(collider.params["radius"]) ** 3)
    mesh = _collider_mesh(collider, base_dir)
    if mesh is None:
        return 0.0
    if mesh.is_watertight:
        return abs(float(mesh.volume))
    from p2s.physics_export.mesh_integrity import safe_convex_hull
    return abs(float(safe_convex_hull(mesh).volume))


def _primitive_inertia(collider: col.Collider, mass: float) -> tuple[np.ndarray, np.ndarray]:
    if collider.type == "box":
        sx, sy, sz = [float(v) for v in collider.params["size"]]
        inertia = np.diag([mass / 12.0 * (sy ** 2 + sz ** 2),
                           mass / 12.0 * (sx ** 2 + sz ** 2),
                           mass / 12.0 * (sx ** 2 + sy ** 2)])
    elif collider.type == "cylinder":
        r = float(collider.params["radius"])
        h = float(collider.params["height"])
        ixy = mass * (3 * r * r + h * h) / 12.0
        inertia = np.diag([ixy, ixy, mass * r * r / 2.0])
    else:  # sphere
        r = float(collider.params["radius"])
        i = 2.0 / 5.0 * mass * r * r
        inertia = np.diag([i, i, i])
    rot = rotation_matrix(collider.pose.rpy)
    inertia = rot @ inertia @ rot.T
    com = np.asarray(collider.pose.xyz, dtype=float)
    return com, inertia


def compute_mass_props(colliders: list[col.Collider], density: float,
                       base_dir: str | Path, source: str = "density*volume") -> MassProps:
    base_dir = Path(base_dir)
    masses: list[float] = []
    coms: list[np.ndarray] = []
    inertias: list[np.ndarray] = []
    for collider in colliders:
        volume = collider_volume(collider, base_dir)
        mass = density * volume
        if mass <= 0:
            continue
        if collider.type in ("box", "cylinder", "sphere"):
            com, inertia = _primitive_inertia(collider, mass)
        else:
            mesh = _collider_mesh(collider, base_dir)
            if mesh is None:
                continue
            mesh.density = density
            props = mesh.mass_properties
            mass = float(props["mass"])
            com = np.asarray(props["center_mass"], dtype=float)
            inertia = np.asarray(props["inertia"], dtype=float)
        masses.append(mass)
        coms.append(com)
        inertias.append(inertia)

    if not masses:
        return MassProps(0.0, np.zeros(3), np.zeros((3, 3)), "empty")

    total = float(sum(masses))
    com = np.sum([m * c for m, c in zip(masses, coms)], axis=0) / total
    inertia = np.zeros((3, 3))
    for mass, c, i in zip(masses, coms, inertias):
        d = c - com
        inertia += i + mass * (np.dot(d, d) * np.eye(3) - np.outer(d, d))
    return MassProps(total, com, inertia, source)


def props_from_override(link_override: dict[str, Any] | None) -> MassProps | None:
    if not link_override:
        return None
    inertia_data = link_override.get("inertia") or {}
    if link_override.get("mass") is None or not inertia_data:
        return None
    ixx = float(inertia_data.get("ixx", 0.0))
    iyy = float(inertia_data.get("iyy", 0.0))
    izz = float(inertia_data.get("izz", 0.0))
    ixy = float(inertia_data.get("ixy", 0.0))
    ixz = float(inertia_data.get("ixz", 0.0))
    iyz = float(inertia_data.get("iyz", 0.0))
    tensor = np.array([[ixx, ixy, ixz], [ixy, iyy, iyz], [ixz, iyz, izz]], dtype=float)
    return MassProps(float(link_override["mass"]),
                     np.asarray(link_override.get("com", (0, 0, 0)), dtype=float),
                     tensor, "urdf_inertial")


def collider_aabb(colliders: list[col.Collider], base_dir: str | Path) -> tuple[np.ndarray, np.ndarray] | None:
    base_dir = Path(base_dir)
    mins, maxs = [], []
    for collider in colliders:
        if collider.type == "box":
            half = np.asarray(collider.params["size"], dtype=float) / 2
            pts = np.array([[sx * half[0], sy * half[1], sz * half[2]]
                            for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)])
            rot = rotation_matrix(collider.pose.rpy)
            pts = pts @ rot.T + np.asarray(collider.pose.xyz)
            mins.append(pts.min(axis=0))
            maxs.append(pts.max(axis=0))
        elif collider.type in ("cylinder", "sphere", "mesh"):
            mesh = _collider_mesh(collider, base_dir)
            if mesh is None and collider.type in ("cylinder", "sphere"):
                r = float(collider.params["radius"])
                c = np.asarray(collider.pose.xyz, dtype=float)
                mins.append(c - r)
                maxs.append(c + r)
                continue
            if mesh is None:
                continue
            rot = rotation_matrix(collider.pose.rpy)
            pts = np.asarray(mesh.vertices) @ rot.T + np.asarray(collider.pose.xyz)
            mins.append(pts.min(axis=0))
            maxs.append(pts.max(axis=0))
    if not mins:
        return None
    return np.min(mins, axis=0), np.max(maxs, axis=0)


def check_inertia(props: MassProps, aabb: tuple[np.ndarray, np.ndarray] | None,
                  tol: float = 1e-6) -> dict[str, Any]:
    issues: list[str] = []
    if not np.isfinite(props.mass) or props.mass <= 0:
        issues.append("mass_not_positive")
    eigenvalues = np.linalg.eigvalsh(props.inertia)
    if np.any(~np.isfinite(eigenvalues)) or np.any(eigenvalues <= 0):
        issues.append("principal_moments_not_positive")
    else:
        a, b, c = sorted(float(x) for x in eigenvalues)
        if c > a + b + 1e-9:
            issues.append("triangle_inequality_violated")
    if aabb is not None:
        lo, hi = aabb
        if np.any(props.com < lo - tol) or np.any(props.com > hi + tol):
            issues.append("com_outside_collider_bbox")
    return {"ok": not issues, "issues": issues,
            "mass": props.mass,
            "principal_moments": [float(x) for x in eigenvalues]}
