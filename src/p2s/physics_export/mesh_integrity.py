"""Mesh closure inspection and repair (T5, paper A.4.4 / E.7).

Closure criterion (paper E.7): every edge belongs to exactly two faces, those
two faces are oppositely oriented, every vertex neighbourhood is manifold, and
there are no zero-area or duplicate triangles.

Repair order from paper A.4.4, applied per mesh shell (never across links):

  A. unify winding; drop degenerate faces
  B. drop zero-length edges / zero-area faces / duplicate triangles, then A
  C. merge vertices closer than diag * 1e-6, then A
  D. centred thickening of an open thin shell (diag * 1e-3, capped at 1 mm)
  E. convex-hull fallback (marked ``geometry_changed``)

Self-intersection count is reported only and is computed as ``None`` when
python-fcl is unavailable (it is not part of the Phase 1 environment).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

import numpy as np
import trimesh


# --------------------------------------------------------------------------
# report
# --------------------------------------------------------------------------

@dataclass
class IntegrityReport:
    closed: bool
    edge_two_faces: bool
    consistent_winding: bool
    manifold_vertices: bool
    no_zero_area: bool
    no_duplicate_faces: bool
    shells: int
    boundary_edges: int
    nonmanifold_edges: int
    degenerate_faces: int
    duplicate_faces: int
    nonmanifold_vertices: int
    volume: float
    self_intersections: int | None = None
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items() if k != "details"}


class _UnionFind:
    def __init__(self, n: int):
        self.parent = np.arange(n)

    def find(self, a: int) -> int:
        while self.parent[a] != a:
            self.parent[a] = self.parent[self.parent[a]]
            a = int(self.parent[a])
        return int(a)

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def _face_edges(faces: np.ndarray) -> np.ndarray:
    return np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]], axis=0)


def _edge_map(faces: np.ndarray) -> dict[tuple[int, int], list[tuple[int, int, int]]]:
    """edge -> [(face_id, directed_u, directed_v), ...]"""
    edges = _face_edges(faces)
    face_ids = np.tile(np.arange(len(faces)), 3)
    out: dict[tuple[int, int], list[tuple[int, int, int]]] = {}
    for (u, v), fid in zip(edges, face_ids):
        key = (int(u), int(v)) if u <= v else (int(v), int(u))
        out.setdefault(key, []).append((int(fid), int(u), int(v)))
    return out


def _triangle_areas(vertices: np.ndarray, faces: np.ndarray) -> np.ndarray:
    tri = vertices[faces]
    cross = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    return 0.5 * np.linalg.norm(cross, axis=1)


def _manifold_stats(edge_map: dict[tuple[int, int], list[tuple[int, int, int]]],
                    n_vertices: int) -> tuple[bool, int]:
    """Link condition per vertex: incident faces form one component."""
    incident: dict[int, list[tuple[int, int]]] = {}
    for (u, v), uses in edge_map.items():
        if len(uses) != 2:
            continue
        f1, f2 = uses[0][0], uses[1][0]
        for vertex in (u, v):
            incident.setdefault(vertex, []).append((f1, f2))
    bad = 0
    for vertex, pairs in incident.items():
        parent: dict[int, int] = {}

        def find(x: int) -> int:
            parent.setdefault(x, x)
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(a: int, b: int) -> None:
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[rb] = ra

        for f1, f2 in pairs:
            union(f1, f2)
        roots = {find(f) for f in parent}
        if len(roots) > 1:
            bad += 1
    return bad == 0, bad


def inspect(mesh: trimesh.Trimesh) -> IntegrityReport:
    vertices = np.asarray(mesh.vertices, dtype=float)
    faces = np.asarray(mesh.faces, dtype=np.int64)
    if len(faces) == 0:
        return IntegrityReport(False, False, False, False, False, False, 0, 0, 0,
                               0, 0, 0, 0.0, None, {"empty": True})
    diag = float(np.linalg.norm(vertices.max(axis=0) - vertices.min(axis=0)))
    area_eps = max(1e-12 * diag * diag, 1e-16)

    edge_map = _edge_map(faces)
    bad_edge_counts = [len(v) for v in edge_map.values() if len(v) != 2]
    boundary = sum(1 for v in edge_map.values() if len(v) == 1)
    nonmanifold_edges = sum(1 for v in edge_map.values() if len(v) > 2)
    edge_two_faces = not bad_edge_counts

    consistent = True
    for uses in edge_map.values():
        if len(uses) != 2:
            continue
        (_, u1, v1), (_, u2, v2) = uses
        if u1 != v2 or v1 != u2:
            consistent = False
            break
    consistent = consistent and edge_two_faces

    areas = _triangle_areas(vertices, faces)
    degenerate_faces = int(np.count_nonzero(areas <= area_eps))
    no_zero_area = degenerate_faces == 0

    canonical = np.sort(faces, axis=1)
    unique_rows, counts = np.unique(canonical, axis=0, return_counts=True)
    duplicate_faces = int(np.count_nonzero(counts > 1))
    no_duplicate = duplicate_faces == 0

    manifold_vertices, bad_vertices = _manifold_stats(edge_map, len(vertices))

    # Face-shell count via union-find on shared edges.
    uf = _UnionFind(len(faces))
    for uses in edge_map.values():
        for i in range(1, len(uses)):
            uf.union(uses[0][0], uses[i][0])
    shells = len({uf.find(i) for i in range(len(faces))})

    volume = float(mesh.volume) if len(mesh.faces) else 0.0
    report = IntegrityReport(
        closed=bool(edge_two_faces and consistent and manifold_vertices
                    and no_zero_area and no_duplicate),
        edge_two_faces=bool(edge_two_faces),
        consistent_winding=bool(consistent),
        manifold_vertices=bool(manifold_vertices),
        no_zero_area=bool(no_zero_area),
        no_duplicate_faces=bool(no_duplicate),
        shells=int(shells),
        boundary_edges=int(boundary),
        nonmanifold_edges=int(nonmanifold_edges),
        degenerate_faces=degenerate_faces,
        duplicate_faces=duplicate_faces,
        nonmanifold_vertices=int(bad_vertices),
        volume=round(volume, 12),
        self_intersections=None,
        details={"diagonal_m": diag, "area_epsilon": area_eps,
                 "self_intersections": "not computed (python-fcl unavailable)"},
    )
    return report


# --------------------------------------------------------------------------
# repair steps
# --------------------------------------------------------------------------

@dataclass
class RepairLog:
    steps: list[dict[str, Any]] = field(default_factory=list)
    geometry_changed: bool = False
    closed: bool = False
    before: IntegrityReport | None = None
    after: IntegrityReport | None = None
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "steps": self.steps, "geometry_changed": self.geometry_changed,
            "closed": self.closed, "notes": self.notes,
            "before": self.before.to_dict() if self.before else None,
            "after": self.after.to_dict() if self.after else None,
        }


def _remove_degenerate_faces(mesh: trimesh.Trimesh) -> int:
    areas = _triangle_areas(np.asarray(mesh.vertices), np.asarray(mesh.faces))
    diag = float(np.linalg.norm(mesh.vertices.max(axis=0) - mesh.vertices.min(axis=0))) \
        if len(mesh.vertices) else 0.0
    keep = areas > max(1e-12 * diag * diag, 1e-16)
    removed = int(np.count_nonzero(~keep))
    if removed:
        mesh.update_faces(keep)
    return removed


def _remove_duplicate_faces(mesh: trimesh.Trimesh) -> int:
    if len(mesh.faces) == 0:
        return 0
    canonical = np.sort(np.asarray(mesh.faces), axis=1)
    _, first = np.unique(canonical, axis=0, return_index=True)
    keep = np.zeros(len(mesh.faces), dtype=bool)
    keep[first] = True
    removed = int(np.count_nonzero(~keep))
    if removed:
        mesh.update_faces(keep)
    return removed


def _step_a(mesh: trimesh.Trimesh) -> dict[str, Any]:
    before = len(mesh.faces)
    removed = _remove_degenerate_faces(mesh)
    trimesh.repair.fix_winding(mesh)
    return {"action": "A: unify winding, drop degenerate faces",
            "faces_before": before, "faces_after": len(mesh.faces),
            "degenerate_removed": removed}


def _step_b(mesh: trimesh.Trimesh) -> dict[str, Any]:
    before = (len(mesh.vertices), len(mesh.faces))
    diag = float(np.linalg.norm(mesh.vertices.max(axis=0) - mesh.vertices.min(axis=0)))
    eps = max(1e-12 * diag, 1e-12)
    edges = _face_edges(np.asarray(mesh.faces))
    lengths = np.linalg.norm(mesh.vertices[edges[:, 0]] - mesh.vertices[edges[:, 1]], axis=1)
    bad_faces = np.unique(np.tile(np.arange(len(mesh.faces)), 3)[lengths <= eps])
    if len(bad_faces):
        keep = np.ones(len(mesh.faces), dtype=bool)
        keep[bad_faces] = False
        mesh.update_faces(keep)
    _remove_duplicate_faces(mesh)
    _remove_degenerate_faces(mesh)
    _step_a(mesh)
    mesh.remove_unreferenced_vertices()
    return {"action": "B: drop zero-length edges/faces/duplicates, then A",
            "vertices_before": before[0], "faces_before": before[1],
            "vertices_after": len(mesh.vertices), "faces_after": len(mesh.faces)}


def _merge_close_vertices(mesh: trimesh.Trimesh, tol: float) -> int:
    if tol <= 0:
        return 0
    vertices = np.asarray(mesh.vertices)
    keys = np.round(vertices / tol).astype(np.int64)
    _, first, inverse = np.unique(keys, axis=0, return_index=True, return_inverse=True)
    if len(first) == len(vertices):
        return 0
    new_vertices = vertices[first]
    new_faces = inverse[np.asarray(mesh.faces)]
    valid = ((new_faces[:, 0] != new_faces[:, 1])
             & (new_faces[:, 1] != new_faces[:, 2])
             & (new_faces[:, 0] != new_faces[:, 2]))
    mesh.vertices = new_vertices
    mesh.faces = new_faces[valid]
    return len(vertices) - len(new_vertices)


def _step_c(mesh: trimesh.Trimesh) -> dict[str, Any]:
    if len(mesh.vertices) == 0 or len(mesh.faces) == 0:
        return {"action": "C: skipped (empty shell)", "vertices_merged": 0,
                "vertices_after": len(mesh.vertices), "faces_after": len(mesh.faces)}
    diag = float(np.linalg.norm(mesh.vertices.max(axis=0) - mesh.vertices.min(axis=0)))
    merged = _merge_close_vertices(mesh, diag * 1e-6)
    _step_a(mesh)
    mesh.remove_unreferenced_vertices()
    return {"action": "C: merge near-coincident vertices (<= diag*1e-6), then A",
            "vertices_merged": merged, "vertices_after": len(mesh.vertices),
            "faces_after": len(mesh.faces)}


def _solidify(mesh: trimesh.Trimesh, thickness: float) -> trimesh.Trimesh:
    """Centred thickening of an open triangle shell with boundary stitching."""
    trimesh.repair.fix_winding(mesh)
    vertices = np.asarray(mesh.vertices, dtype=float)
    faces = np.asarray(mesh.faces, dtype=np.int64)
    normals = np.asarray(mesh.vertex_normals, dtype=float)
    half = thickness / 2.0
    front = vertices + normals * half
    back = vertices - normals * half
    n = len(vertices)
    combined = np.vstack([front, back])
    new_faces = [faces, faces[:, ::-1] + n]

    # Boundary edges: exactly one incident face.  Stitch front and back.
    edge_uses: dict[tuple[int, int], list[tuple[int, int, int]]] = {}
    for fid, (a, b, c) in enumerate(faces):
        for u, v in ((a, b), (b, c), (c, a)):
            key = (int(u), int(v)) if u <= v else (int(v), int(u))
            edge_uses.setdefault(key, []).append((int(fid), int(u), int(v)))
    stitches = []
    for uses in edge_uses.values():
        if len(uses) != 1:
            continue
        _, u, v = uses[0]  # directed edge of the single incident face
        stitches.append([u, v, v + n])
        stitches.append([u, v + n, u + n])
    if stitches:
        new_faces.append(np.asarray(stitches, dtype=np.int64))
    solid = trimesh.Trimesh(vertices=combined,
                            faces=np.vstack(new_faces), process=True)
    solid.fix_normals()
    return solid


def _step_d(mesh: trimesh.Trimesh) -> tuple[trimesh.Trimesh, dict[str, Any]]:
    diag = float(np.linalg.norm(mesh.vertices.max(axis=0) - mesh.vertices.min(axis=0)))
    thickness = min(diag * 1e-3, 1e-3)
    solid = _solidify(mesh, thickness)
    return solid, {"action": "D: centred thickening of open shell",
                   "thickness_m": thickness}


def _step_e(mesh: trimesh.Trimesh) -> tuple[trimesh.Trimesh, dict[str, Any]]:
    hull = mesh.convex_hull
    return hull, {"action": "E: convex-hull replacement (geometry changed)"}


def repair(mesh: trimesh.Trimesh) -> tuple[trimesh.Trimesh, RepairLog]:
    """Repair each shell independently; never merge across input shells."""
    log = RepairLog()
    log.before = inspect(mesh)
    if log.before.closed:
        log.after = log.before
        log.closed = True
        return mesh, log

    parts = mesh.split(only_watertight=False, repair=False)
    if len(parts) == 0:
        parts = [mesh]
    repaired_parts: list[trimesh.Trimesh] = []
    for index, part in enumerate(parts):
        current = trimesh.Trimesh(vertices=np.asarray(part.vertices),
                                  faces=np.asarray(part.faces), process=False)
        shell_log: list[dict[str, Any]] = []
        for step_name, step in (("A", _step_a), ("B", _step_b), ("C", _step_c)):
            step(current)
            if len(current.faces) == 0:
                shell_log.append({"step": step_name, "closed": False,
                                  "dropped": "shell had no faces left"})
                break
            report = inspect(current)
            shell_log.append({"step": step_name, "closed": report.closed})
            if report.closed:
                break
        else:
            report = inspect(current)
            if not report.closed:
                current, info = _step_d(current)
                info["shell"] = index
                shell_log.append({**info, "closed": inspect(current).closed})
                log.geometry_changed = True
                report = inspect(current)
            if not report.closed:
                current, info = _step_e(current)
                info["shell"] = index
                shell_log.append({**info, "closed": inspect(current).closed})
                log.geometry_changed = True
        log.steps.extend([{"shell": index, **entry} for entry in shell_log])
        repaired_parts.append(current)

    result = trimesh.util.concatenate(repaired_parts) if len(repaired_parts) > 1 else repaired_parts[0]
    result.remove_unreferenced_vertices()
    log.after = inspect(result)
    log.closed = log.after.closed
    if not log.closed:
        log.notes.append("closure_check_failed: repair did not reach a closed mesh")
    if log.geometry_changed:
        log.notes.append("geometry_changed: vertices were modified by step D/E")
    return result, log


def load_mesh(path: str | Path) -> trimesh.Trimesh:
    """Load a mesh and merge exactly-coincident vertices.

    OBJ exporters split vertices per face normal/UV, which would make a
    topologically perfect cube look like 12 disconnected triangles.  Merging
    coincident vertices restores the intended edge topology without moving any
    geometry; repair step C then handles genuinely near-coincident vertices.
    """
    mesh = trimesh.load(path, force="mesh")
    if isinstance(mesh, trimesh.Trimesh):
        mesh.merge_vertices(merge_norm=True, merge_tex=True)
    return mesh


def inspect_file(path: str | Path) -> IntegrityReport:
    return inspect(load_mesh(path))
