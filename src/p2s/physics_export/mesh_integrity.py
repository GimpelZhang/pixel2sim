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
from scipy import sparse
from scipy.sparse import csgraph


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


def _edge_stats(faces: np.ndarray) -> tuple[bool, int, int, bool]:
    """(edge_two_faces, boundary_edges, nonmanifold_edges, consistent_winding)."""
    vertices = int(faces.max()) + 1 if len(faces) else 1
    edges = _face_edges(faces)
    u, v = edges[:, 0].astype(np.int64), edges[:, 1].astype(np.int64)
    und = np.minimum(u, v) * vertices + np.maximum(u, v)
    _, inverse, counts = np.unique(und, return_inverse=True, return_counts=True)
    edge_two = bool(np.all(counts == 2))
    boundary = int(np.count_nonzero(counts == 1))
    nonmanifold = int(np.count_nonzero(counts > 2))
    forward = (u < v).astype(np.float64)
    fwd = np.bincount(inverse, weights=forward, minlength=len(counts))
    consistent = edge_two and bool(np.all(fwd == 1))
    return edge_two, boundary, nonmanifold, consistent


def _triangle_areas(vertices: np.ndarray, faces: np.ndarray) -> np.ndarray:
    tri = vertices[faces]
    cross = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    return 0.5 * np.linalg.norm(cross, axis=1)


def _manifold_vertices(mesh: trimesh.Trimesh) -> tuple[bool, int]:
    """Corner-graph link condition: each vertex's incident faces form one fan."""
    faces = np.asarray(mesh.faces)
    if len(faces) == 0:
        return True, 0
    adjacency = np.asarray(mesh.face_adjacency)
    edge_pairs = np.asarray(mesh.face_adjacency_edges)
    if len(adjacency) == 0:
        return True, 0
    f1 = adjacency[:, 0]
    f2 = adjacency[:, 1]
    u = edge_pairs[:, 0]
    v = edge_pairs[:, 1]

    def corner(face, vertex):
        return 3 * face + np.argmax(faces[face] == vertex[:, None], axis=1)

    a = corner(f1, u)
    b = corner(f2, u)
    c = corner(f1, v)
    d = corner(f2, v)
    rows = np.concatenate([a, b, c, d])
    cols = np.concatenate([b, a, d, c])
    n_corners = 3 * len(faces)
    graph = sparse.coo_matrix((np.ones(len(rows)), (rows, cols)),
                              shape=(n_corners, n_corners)).tocsr()
    n_components, labels = csgraph.connected_components(graph, directed=False)
    corner_vertex = faces.reshape(-1).astype(np.int64)
    pairs = corner_vertex * n_components + labels
    unique_pairs = np.unique(pairs)
    per_vertex = np.bincount(unique_pairs // n_components)
    bad = int(np.count_nonzero(per_vertex > 1))
    return bad == 0, bad


def _shell_count(mesh: trimesh.Trimesh) -> int:
    faces = np.asarray(mesh.faces)
    if len(faces) == 0:
        return 0
    adjacency = np.asarray(mesh.face_adjacency)
    if len(adjacency) == 0:
        return len(faces)
    graph = sparse.coo_matrix((np.ones(len(adjacency)),
                               (adjacency[:, 0], adjacency[:, 1])),
                              shape=(len(faces), len(faces))).tocsr()
    return int(csgraph.connected_components(graph, directed=False)[0])


def inspect(mesh: trimesh.Trimesh) -> IntegrityReport:
    vertices = np.asarray(mesh.vertices, dtype=float)
    faces = np.asarray(mesh.faces, dtype=np.int64)
    if len(faces) == 0:
        return IntegrityReport(False, False, False, False, False, False, 0, 0, 0,
                               0, 0, 0, 0.0, None, {"empty": True})
    diag = float(np.linalg.norm(vertices.max(axis=0) - vertices.min(axis=0)))
    area_eps = max(1e-12 * diag * diag, 1e-16)

    edge_two, boundary, nonmanifold_edges, consistent = _edge_stats(faces)

    areas = _triangle_areas(vertices, faces)
    degenerate_faces = int(np.count_nonzero(areas <= area_eps))
    no_zero_area = degenerate_faces == 0

    canonical = np.sort(faces, axis=1)
    unique_rows, counts = np.unique(canonical, axis=0, return_counts=True)
    duplicate_faces = int(np.count_nonzero(counts > 1))
    no_duplicate = duplicate_faces == 0

    manifold_ok, bad_vertices = _manifold_vertices(mesh)
    shells = _shell_count(mesh)
    volume = float(mesh.volume) if len(faces) else 0.0
    return IntegrityReport(
        closed=bool(edge_two and consistent and manifold_ok
                    and no_zero_area and no_duplicate),
        edge_two_faces=bool(edge_two),
        consistent_winding=bool(consistent),
        manifold_vertices=bool(manifold_ok),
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
    hull = safe_convex_hull(mesh)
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
        if inspect(current).closed:
            repaired_parts.append(current)
            log.steps.append({"shell": index, "step": "already-closed", "closed": True})
            continue
        if len(current.faces) > 50_000:
            # Huge open shell: the A->D path (networkx winding walk, solidify
            # copies) is minutes long.  The plan's E fallback is the pragmatic
            # choice here; it is reported as geometry_changed.
            current = safe_convex_hull(current)
            log.geometry_changed = True
            log.steps.append({"shell": index, "step": "E",
                              "closed": inspect(current).closed,
                              "action": "E: convex hull for a >50k-face open shell"})
            repaired_parts.append(current)
            continue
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

    if len(repaired_parts) > 1:
        # Concatenate without vertex merging: hulls that touch must not share
        # vertices, or the combined mesh would look non-manifold.
        offsets = np.cumsum([0] + [len(p.vertices) for p in repaired_parts])
        vertices = np.vstack([np.asarray(p.vertices) for p in repaired_parts])
        faces = np.vstack([np.asarray(p.faces) + offsets[i]
                           for i, p in enumerate(repaired_parts)])
        result = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    else:
        result = repaired_parts[0]
    result.remove_unreferenced_vertices()
    # Apply the same welding the loader will apply on reload: shells that
    # touch geometrically become one component and must be manifold together.
    result = _weld_within_components(result)
    log.after = inspect(result)
    if not log.after.closed and len(result.faces):
        hull = safe_convex_hull(result)
        if len(hull.faces):
            result = hull
            log.after = inspect(result)
            log.geometry_changed = True
            log.notes.append("E(last): whole-link convex hull after shell welding")
    log.closed = log.after.closed
    if not log.closed:
        log.notes.append("closure_check_failed: repair did not reach a closed mesh")
    if log.geometry_changed:
        log.notes.append("geometry_changed: vertices were modified by step D/E")
    return result, log


def safe_convex_hull(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    """Convex hull, or a thin bounding box for degenerate (flat) meshes."""
    try:
        hull = mesh.convex_hull
        if hull is not None and len(hull.faces):
            return hull
    except Exception:
        pass
    bounds = np.asarray(mesh.bounds, dtype=float)
    extents = np.maximum(bounds[1] - bounds[0], 1e-3)
    box = trimesh.creation.box(extents=extents)
    box.apply_translation((bounds[0] + bounds[1]) / 2.0)
    return box


def _weld_within_components(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    """Split into face-connected shells first, then weld inside each shell.

    A Link may contain several solids that touch or share a point; each solid
    must be closed on its own and they never share vertices.  Welding globally
    merges coincident vertices across shells and manufactures non-manifold
    junctions (p2s_design, 2026-12-08), so the split comes first.  The early
    "already clean" shortcut was only safe for a single shell.
    """
    if len(mesh.faces) == 0:
        return mesh
    parts = mesh.split(only_watertight=False, repair=False)
    if not parts:
        parts = [mesh]
    welded = []
    for part in parts:
        part.merge_vertices()
        welded.append(part)
    if len(welded) == 1:
        return welded[0]
    offsets = np.cumsum([0] + [len(part.vertices) for part in welded[:-1]])
    vertices = np.vstack([np.asarray(part.vertices) for part in welded])
    faces = np.vstack([np.asarray(part.faces) + offsets[i]
                       for i, part in enumerate(welded)])
    return trimesh.Trimesh(vertices=vertices, faces=faces, process=False)


def load_mesh(path: str | Path, weld: bool = True) -> trimesh.Trimesh:
    # process=False first: trimesh's default processing merges vertices
    # globally, which fuses coincident points across separate solids before
    # the per-shell weld can see them.
    loaded = trimesh.load(path, force="mesh", process=False)
    if not isinstance(loaded, trimesh.Trimesh):
        raise ValueError(f"expected a mesh, got {type(loaded)} from {path}")
    # Drop texture/material visuals: repair and topology work need geometry
    # only, and splitting a textured mesh deep-copies every image.
    mesh = trimesh.Trimesh(vertices=np.asarray(loaded.vertices),
                           faces=np.asarray(loaded.faces), process=False)
    return _weld_within_components(mesh) if weld else mesh


def inspect_file(path: str | Path) -> IntegrityReport:
    return inspect(load_mesh(path))
