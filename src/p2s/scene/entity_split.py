"""Phase 14 P1: geometric entity split materialisation.

Phase 13 recorded evidence-gated split *proposals* for elongated casework
entities (measured 3D-component evidence + upright longest horizontal extent +
category eligibility) but withheld the geometry because the authored mesh had
to be re-cut.  Phase 14 materialises the accepted proposals:

* the source object's visual mesh is sliced in the runtime world frame along
  the proposal's split axis at the proposal's part edges (exact planar clipping
  with capped cross-sections, pure numpy — no external geometry kernels);
* each part becomes an independent delivered object ``<parent>_p<i>`` with its
  own closed visual mesh, collision box, facts/fit metadata and program
  provenance, integrated into a regenerated ``scene.xml`` and ``plan.json``;
* the parent object is retired in the materialised run (its geometry exists
  only as the union of its parts), and a per-scene ``entity_split_log.json``
  records the slicing evidence (parts, edges, volumes, closure verdicts).

Everything is deterministic, GT-free at runtime and zero model calls.
"""

from __future__ import annotations

import json
import math
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

from p2s.physics_export.mesh_integrity import inspect_file
from p2s.scene.entity_merge import parse_n_components
from p2s.measurement.semantic_assign import largest_horizontal_axis

DEFAULT_EPS = 1e-9


# --------------------------------------------------------------------------
# geometry helpers: planar clip + cap (pure numpy)
# --------------------------------------------------------------------------

def _tri_area(a: np.ndarray, b: np.ndarray, c: np.ndarray) -> float:
    return float(0.5 * np.linalg.norm(np.cross(b - a, c - a)))


def _weld(vertices: np.ndarray, faces: np.ndarray, tol: float = 1e-7
          ) -> tuple[np.ndarray, np.ndarray]:
    """Weld coincident vertices (round coordinates) and drop degenerate faces."""
    keys = {}
    out_idx = np.empty(len(vertices), dtype=int)
    out_vertices = []
    for i, v in enumerate(vertices):
        key = tuple(np.round(v / tol).astype(np.int64).tolist())
        if key not in keys:
            keys[key] = len(out_vertices)
            out_vertices.append(v)
        out_idx[i] = keys[key]
    welded = faces.copy()
    welded = out_idx[welded]
    keep = []
    for f in welded:
        if len(set(f.tolist())) < 3:
            continue
        if _tri_area(out_vertices[f[0]], out_vertices[f[1]],
                     out_vertices[f[2]]) < 1e-12:
            continue
        keep.append(f)
    return (np.asarray(out_vertices, dtype=float),
            np.asarray(keep, dtype=int).reshape(-1, 3))


def _triangulate_polygon_2d(points: np.ndarray) -> list[tuple[int, int, int]]:
    """Ear-clipping triangulation of a simple 2-D polygon (CCW or CW)."""
    n = len(points)
    if n < 3:
        return []
    if n == 3:
        return [(0, 1, 2)]
    area = 0.5 * float(np.sum(points[:, 0] * np.roll(points[:, 1], -1)
                              - np.roll(points[:, 0], -1) * points[:, 1]))
    order = list(range(n))
    if area < 0:
        order.reverse()
        pts = points[order]
    else:
        pts = points
    idx = list(range(n))

    def is_convex(i, j, k):
        return ((pts[j, 0] - pts[i, 0]) * (pts[k, 1] - pts[i, 1])
                - (pts[j, 1] - pts[i, 1]) * (pts[k, 0] - pts[i, 0])) > 1e-14

    def point_in_tri(p, a, b, c):
        d1 = (p[0] - b[0]) * (a[1] - b[1]) - (a[0] - b[0]) * (p[1] - b[1])
        d2 = (p[0] - c[0]) * (b[1] - c[1]) - (b[0] - c[0]) * (p[1] - c[1])
        d3 = (p[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (p[1] - a[1])
        neg = (d1 < -1e-12) or (d2 < -1e-12) or (d3 < -1e-12)
        pos = (d1 > 1e-12) or (d2 > 1e-12) or (d3 > 1e-12)
        return not (neg and pos)

    triangles: list[tuple[int, int, int]] = []
    guard = 0
    while len(idx) > 3 and guard < 10000:
        guard += 1
        clipped = False
        m = len(idx)
        for k in range(m):
            i0, i1, i2 = idx[(k - 1) % m], idx[k], idx[(k + 1) % m]
            if not is_convex(i0, i1, i2):
                continue
            other = [j for j in idx if j not in (i0, i1, i2)]
            if any(point_in_tri(pts[j], pts[i0], pts[i1], pts[i2])
                   for j in other):
                continue
            triangles.append((order[i0], order[i1], order[i2]))
            idx.pop(k)
            clipped = True
            break
        if not clipped:
            # fallback: centroid fan over remaining polygon
            for k in range(1, len(idx) - 1):
                triangles.append((order[idx[0]], order[idx[k]],
                                  order[idx[k + 1]]))
            idx = []
            break
    if len(idx) == 3:
        triangles.append((order[idx[0]], order[idx[1]], order[idx[2]]))
    return triangles


def _components(faces: np.ndarray) -> list[np.ndarray]:
    """Face index groups of connected shells (shared-vertex connectivity)."""
    faces = np.asarray(faces, dtype=int)
    if len(faces) == 0:
        return []
    parent = list(range(len(faces)))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    by_vertex: dict[int, int] = {}
    for fi, face in enumerate(faces):
        for v in face:
            key = int(v)
            if key in by_vertex:
                union(fi, by_vertex[key])
            else:
                by_vertex[key] = fi
    groups: dict[int, list[int]] = {}
    for fi in range(len(faces)):
        groups.setdefault(find(fi), []).append(fi)
    return [np.asarray(idx, dtype=int) for idx in groups.values()]


def _concat_parts(parts: list[tuple[np.ndarray, np.ndarray]]
                  ) -> tuple[np.ndarray, np.ndarray]:
    """Concatenate mesh pieces keeping each shell's vertices separate.

    Exact geometric duplicate triangles (identical corner coordinates) across
    pieces are dropped so coincident caps never become duplicate faces.
    """
    parts = [(v, f) for v, f in parts if len(f)]
    if not parts:
        return np.zeros((0, 3)), np.zeros((0, 3), dtype=int)
    seen: set[tuple[Any, ...]] = set()
    verts, faces, offset = [], [], 0
    for v, f in parts:
        keep = []
        for tri in f:
            key = tuple(sorted(
                tuple(np.round(v[i] / 1e-6).astype(np.int64).tolist())
                for i in tri))
            if key in seen:
                continue
            seen.add(key)
            keep.append(tri)
        if not keep:
            continue
        verts.append(v)
        faces.append(np.asarray(keep, dtype=int) + offset)
        offset += len(v)
    if not faces:
        return np.zeros((0, 3)), np.zeros((0, 3), dtype=int)
    return np.vstack(verts), np.vstack(faces)


def nudge_internal_edges(coords: Sequence[np.ndarray], edges: Sequence[float],
                         *, clearance: float = 5e-4,
                         shift: float = 2e-3) -> list[float]:
    """Move internal split planes away from existing vertex coordinate planes.

    A cut plane coincident with a mesh wall produces coplanar caps and
    degenerate faces; shifting it by a few millimetres (<< standard cabinet
    module tolerances) keeps the split well-defined.
    """
    edges = [float(e) for e in edges]
    all_coords = np.unique(np.concatenate(
        [np.asarray(c, dtype=float).ravel() for c in coords])) if coords else \
        np.zeros(0)
    for i in range(1, len(edges) - 1):
        e = edges[i]
        if len(all_coords) == 0:
            continue
        dist = float(np.min(np.abs(all_coords - e)))
        if dist < clearance:
            lo = edges[i - 1]
            hi = edges[i + 1]
            cand = e + shift
            if cand >= hi - 1e-3:
                cand = e - shift
            if lo + 1e-3 < cand < hi - 1e-3:
                edges[i] = cand
    return edges


def _slice_single(vertices: np.ndarray, faces: np.ndarray, *, axis: int,
                  coord: float, keep_positive: bool = True,
                  eps: float = DEFAULT_EPS) -> tuple[np.ndarray, np.ndarray]:
    """Clip one connected shell by the plane and cap the cross-section."""
    sign = 1.0 if keep_positive else -1.0
    d = sign * (np.asarray(vertices, dtype=float)[:, axis] - float(coord))
    out_vertices: list[np.ndarray] = []
    out_faces: list[tuple[int, int, int]] = []
    segments: list[tuple[np.ndarray, np.ndarray]] = []

    def add_vertex(p: np.ndarray) -> int:
        out_vertices.append(p)
        return len(out_vertices) - 1

    for face in faces:
        tri = [int(i) for i in face]
        tri_d = [float(d[i]) for i in tri]
        inside = [x >= -eps for x in tri_d]
        if all(inside):
            out_faces.append(tuple(add_vertex(vertices[i]) for i in tri))
            continue
        if not any(inside):
            continue
        # Sutherland-Hodgman against d >= 0
        poly: list[np.ndarray] = []
        for k in range(3):
            a, b = tri[k], tri[(k + 1) % 3]
            da, db = tri_d[k], tri_d[(k + 1) % 3]
            if da >= -eps:
                poly.append(np.asarray(vertices[a], dtype=float))
            if (da > eps and db < -eps) or (da < -eps and db > eps):
                t = da / (da - db)
                p = np.asarray(vertices[a], dtype=float) + t * (
                    np.asarray(vertices[b], dtype=float)
                    - np.asarray(vertices[a], dtype=float))
                p = p.copy()
                p[axis] = float(coord)
                poly.append(p)
        # deduplicate consecutive near-identical points
        clean: list[np.ndarray] = []
        for p in poly:
            if not clean or float(np.linalg.norm(p - clean[-1])) > 1e-9:
                clean.append(p)
        if len(clean) > 1 and float(np.linalg.norm(clean[0] - clean[-1])) <= 1e-9:
            clean.pop()
        if len(clean) >= 3:
            base = add_vertex(clean[0])
            for k in range(1, len(clean) - 1):
                i1 = add_vertex(clean[k])
                i2 = add_vertex(clean[k + 1])
                if _tri_area(clean[0], clean[k], clean[k + 1]) > 1e-14:
                    out_faces.append((base, i1, i2))
        # cut segment: the on-plane points of this clipped triangle (handles
        # vertices lying exactly on the plane as well as crossing edges)
        on_pts = [p for p in clean if abs(float(p[axis]) - float(coord)) <= 1e-7]
        if len(on_pts) >= 2:
            best_pair, best_dist = None, 0.0
            for ia in range(len(on_pts)):
                for ib in range(ia + 1, len(on_pts)):
                    dist = float(np.linalg.norm(on_pts[ia] - on_pts[ib]))
                    if dist > best_dist:
                        best_dist = dist
                        best_pair = (on_pts[ia], on_pts[ib])
            if best_pair is not None and best_dist > 1e-9:
                segments.append(best_pair)

    # cap cross-section: trace closed loops from the cut segments
    if segments:
        # snap endpoints to a grid and build an undirected graph
        def key(p: np.ndarray) -> tuple[int, int, int]:
            q = np.round(np.asarray(p, dtype=float) / 1e-6).astype(np.int64)
            return (int(q[0]), int(q[1]), int(q[2]))

        node_pos: dict[tuple[int, int, int], np.ndarray] = {}
        adj: dict[tuple[int, int, int], set[tuple[int, int, int]]] = {}
        seen_edges = set()
        for a, b in segments:
            ka, kb = key(a), key(b)
            if ka == kb:
                continue
            edge = (ka, kb) if ka < kb else (kb, ka)
            if edge in seen_edges:
                continue
            seen_edges.add(edge)
            node_pos[ka] = a
            node_pos[kb] = b
            adj.setdefault(ka, set()).add(kb)
            adj.setdefault(kb, set()).add(ka)
        visited_edges = set()
        other_axes = [ax for ax in range(3) if ax != axis]
        u_ax, v_ax = other_axes[0], other_axes[1]
        want_sign = -1.0 if keep_positive else 1.0
        for start in list(adj):
            for nxt in list(adj[start]):
                edge = (start, nxt) if start < nxt else (nxt, start)
                if edge in visited_edges:
                    continue
                loop = [start]
                prev, cur = start, nxt
                visited_edges.add(edge)
                while cur != start and len(loop) <= len(adj) + 2:
                    loop.append(cur)
                    candidates = [n for n in adj.get(cur, set())
                                  if n != prev
                                  and ((cur, n) if cur < n else (n, cur))
                                  not in visited_edges]
                    if not candidates:
                        break
                    nxt2 = candidates[0]
                    visited_edges.add((cur, nxt2) if cur < nxt2 else (nxt2, cur))
                    prev, cur = cur, nxt2
                if len(loop) < 3 or cur != start:
                    continue
                pts = np.stack([node_pos[k] for k in loop])
                pts2 = pts[:, [u_ax, v_ax]]
                tris = _triangulate_polygon_2d(pts2)
                # _triangulate_polygon_2d returns CCW in (u, v), whose normal
                # is +axis; flip for the -axis facing cap (keep_positive).
                if want_sign < 0:
                    tris = [(t[0], t[2], t[1]) for t in tris]
                for t in tris:
                    a_i = add_vertex(pts[t[0]])
                    b_i = add_vertex(pts[t[1]])
                    c_i = add_vertex(pts[t[2]])
                    if _tri_area(pts[t[0]], pts[t[1]], pts[t[2]]) > 1e-14:
                        out_faces.append((a_i, b_i, c_i))

    if not out_faces:
        return np.zeros((0, 3)), np.zeros((0, 3), dtype=int)
    return _weld(np.asarray(out_vertices, dtype=float),
                 np.asarray(out_faces, dtype=int))


def slice_mesh(vertices: np.ndarray, faces: np.ndarray, *, axis: int,
               coord: float, keep_positive: bool = True,
               eps: float = DEFAULT_EPS) -> tuple[np.ndarray, np.ndarray]:
    """Clip a triangle mesh by the plane ``vertices[:, axis] = coord``.

    Each connected shell is clipped and capped independently (its cross-section
    loops are simple), then the pieces are concatenated with separate vertex
    sets — coincident shells never merge into a non-manifold single surface.
    """
    vertices = np.asarray(vertices, dtype=float)
    faces = np.asarray(faces, dtype=int)
    parts: list[tuple[np.ndarray, np.ndarray]] = []
    for comp in _components(faces):
        v, f = _slice_single(vertices, faces[comp], axis=axis, coord=coord,
                             keep_positive=keep_positive, eps=eps)
        if len(f):
            parts.append((v, f))
    return _concat_parts(parts)


def slice_mesh_slabs(vertices: np.ndarray, faces: np.ndarray, *, axis: int,
                     edges: Sequence[float]) -> list[tuple[np.ndarray, np.ndarray]]:
    """Slice a mesh into slabs between ``edges`` along world ``axis``.

    Only internal edges are cut (the first/last slab keep geometry beyond the
    outer edges untouched so an AABB that is tighter than the visual mesh
    never clips the outer parts).
    """
    edges = [float(v) for v in edges]
    k = len(edges) - 1
    slabs: list[tuple[np.ndarray, np.ndarray]] = []
    for i in range(k):
        v, f = vertices, faces
        if i > 0:
            v, f = slice_mesh(v, f, axis=axis, coord=edges[i],
                              keep_positive=True)
        if i < k - 1:
            v, f = slice_mesh(v, f, axis=axis, coord=edges[i + 1],
                              keep_positive=False)
        slabs.append((v, f))
    return slabs


# --------------------------------------------------------------------------
# object placement helpers
# --------------------------------------------------------------------------

def object_world_transform(obj_dir: Path) -> tuple[np.ndarray, np.ndarray,
                                                   np.ndarray, np.ndarray,
                                                   str, str]:
    """Return (R0, pos0, Rf, xyz, body_pos_text, body_quat_text)."""
    from scipy.spatial.transform import Rotation

    root = ET.parse(obj_dir / "object.xml").getroot()
    body = root.find("./worldbody/body")
    if body is None:
        raise ValueError(f"object.xml has no world body: {obj_dir}")
    pos0 = np.asarray([float(v) for v in
                       (body.get("pos") or "0 0 0").split()], dtype=float)
    qtext = body.get("quat") or "1 0 0 0"
    qw, qx, qy, qz = (float(v) for v in qtext.split())
    R0 = Rotation.from_quat([qx, qy, qz, qw]).as_matrix()
    fit = json.loads((obj_dir / "fit.json").read_text(encoding="utf-8")) or {}
    pose = fit.get("pose") or {}
    rpy = pose.get("rpy") or [0.0, 0.0, 0.0]
    xyz = np.asarray(pose.get("xyz") or [0.0, 0.0, 0.0], dtype=float)
    Rf = Rotation.from_euler("xyz", [float(v) for v in rpy]).as_matrix()
    return R0, pos0, Rf, xyz, body.get("pos") or "0 0 0", qtext


def visual_mesh_paths(obj_dir: Path) -> list[str]:
    root = ET.parse(obj_dir / "object.xml").getroot()
    files = []
    for node in root.findall("./asset/mesh"):
        file = node.get("file") or ""
        if file.startswith("visual/"):
            files.append(file)
    return files


def _to_world(v: np.ndarray, R0: np.ndarray, pos0: np.ndarray,
              Rf: np.ndarray, xyz: np.ndarray) -> np.ndarray:
    return (v @ R0.T + pos0) @ Rf.T + xyz


def _to_local(w: np.ndarray, R0: np.ndarray, pos0: np.ndarray,
              Rf: np.ndarray, xyz: np.ndarray) -> np.ndarray:
    return ((w - xyz) @ Rf - pos0) @ R0


def _body_inertial(obj_dir: Path) -> float:
    root = ET.parse(obj_dir / "object.xml").getroot()
    node = root.find("./worldbody/body/inertial")
    if node is not None and node.get("mass"):
        try:
            return max(float(node.get("mass")), 1e-3)
        except ValueError:
            pass
    return 10.0


def _write_obj(path: Path, vertices: np.ndarray, faces: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for v in vertices:
        lines.append(f"v {v[0]:.8f} {v[1]:.8f} {v[2]:.8f}")
    for f in faces:
        lines.append(f"f {int(f[0]) + 1} {int(f[1]) + 1} {int(f[2]) + 1}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _child_xml(child_id: str, body_pos: str, body_quat: str,
               box_center: list[float], box_half: list[float],
               mass: float) -> str:
    hx, hy, hz = (max(float(v), 1e-4) for v in box_half)
    ax, ay, az = 2.0 * hx, 2.0 * hy, 2.0 * hz
    ix = mass / 12.0 * (ay ** 2 + az ** 2)
    iy = mass / 12.0 * (ax ** 2 + az ** 2)
    iz = mass / 12.0 * (ax ** 2 + ay ** 2)
    cx, cy, cz = (float(v) for v in box_center)
    quat_attr = "" if body_quat == "1 0 0 0" else f' quat="{body_quat}"'
    return (
        f'<mujoco model="{child_id}">\n'
        '  <compiler angle="radian" meshdir="meshes" autolimits="true"/>\n'
        '  <asset>\n'
        '    <mesh name="v_part" file="visual/part.obj"/>\n'
        '  </asset>\n'
        '  <worldbody>\n'
        f'    <body name="part" pos="{body_pos}"{quat_attr}>\n'
        '      <freejoint name="part_free"/>\n'
        f'      <inertial pos="{cx:.6f} {cy:.6f} {cz:.6f}" mass="{mass:.6f}" '
        f'fullinertia="{ix:.6f} {iy:.6f} {iz:.6f} 0 0 0"/>\n'
        '      <geom name="v_part" type="mesh" mesh="v_part" contype="0" '
        'conaffinity="0" group="2" mass="0"/>\n'
        f'      <geom name="c_part" type="box" pos="{cx:.6f} {cy:.6f} '
        f'{cz:.6f}" size="{hx:.6f} {hy:.6f} {hz:.6f}" group="3" '
        'contype="1" conaffinity="1" friction="0.5 0.005 0.0001"/>\n'
        '    </body>\n'
        '  </worldbody>\n'
        '</mujoco>\n'
    )


def materialize_object_split(run_dir: Path, object_id: str,
                             decision: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Materialise one accepted split decision into child objects in place."""
    import trimesh

    from p2s.scene.assembly import integrate

    run_dir = Path(run_dir)
    obj_dir = run_dir / "objects" / object_id
    if not obj_dir.is_dir():
        return []
    parts = list(decision.get("parts") or [])
    if len(parts) < 2:
        return []
    axis = int((decision.get("evidence") or {}).get("long_horizontal_axis", 0))
    edges = [float(parts[0]["min"][axis])]
    for part in parts:
        edges.append(float(part["max"][axis]))
    R0, pos0, Rf, xyz, body_pos, body_quat = object_world_transform(obj_dir)
    mesh_files = visual_mesh_paths(obj_dir)
    if not mesh_files:
        raise ValueError(f"no visual mesh for {object_id}")
    # transform every referenced visual mesh into world, slice per mesh
    parent_mass = _body_inertial(obj_dir)
    world_meshes: list[tuple[str, np.ndarray, np.ndarray]] = []
    for rel in mesh_files:
        mesh = trimesh.load(obj_dir / "meshes" / rel, force="mesh",
                            process=False)
        wv = _to_world(np.asarray(mesh.vertices, dtype=float), R0, pos0, Rf, xyz)
        world_meshes.append((rel, wv, np.asarray(mesh.faces, dtype=int)))
    edges = nudge_internal_edges(
        [wv[:, axis] for _, wv, _ in world_meshes], edges)
    slab_meshes: list[list[tuple[np.ndarray, np.ndarray, np.ndarray]]] = [
        [] for _ in parts]
    for rel, wv, wf in world_meshes:
        slabs = slice_mesh_slabs(wv, wf, axis=axis, edges=edges)
        for i, (sv, sf) in enumerate(slabs):
            if len(sf):
                slab_meshes[i].append((sv, sf, np.asarray(rel)))
    plan_path = run_dir / "scene" / "plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8")) or {}
    plan_objects = list(plan.get("objects") or [])
    parent_entry = next((e for e in plan_objects
                         if str(e.get("object_id")) == object_id), {})
    category = str(parent_entry.get("category") or (decision.get("evidence")
                                                    or {}).get("category") or "")
    records: list[dict[str, Any]] = []
    plan_objects = [e for e in plan_objects
                    if str(e.get("object_id")) != object_id]
    child_ids: list[str] = []
    for i, part in enumerate(parts):
        child_id = f"{object_id}_p{i}"
        child_ids.append(child_id)
        child_dir = run_dir / "objects" / child_id
        if child_dir.exists():
            shutil.rmtree(child_dir)
        (child_dir / "meshes" / "visual").mkdir(parents=True, exist_ok=True)
        chunks = slab_meshes[i]
        if not chunks:
            raise ValueError(
                f"split slab {i} of {object_id} contains no geometry")
        # concatenate per-shell slabs (already welded inside each shell,
        # kept separate across shells) and transform back to the local frame
        wv, wf = _concat_parts([(c[0], c[1]) for c in chunks])
        lv = _to_local(wv, R0, pos0, Rf, xyz)
        _write_obj(child_dir / "meshes" / "visual" / "part.obj", lv, wf)
        # local box of the part mesh
        local_lo = lv.min(axis=0)
        local_hi = lv.max(axis=0)
        local_center = ((local_lo + local_hi) / 2.0).tolist()
        local_half = (np.maximum((local_hi - local_lo) / 2.0, 1e-4)).tolist()
        world_box = {
            "min": np.asarray(part["min"], dtype=float).tolist(),
            "max": np.asarray(part["max"], dtype=float).tolist(),
            "center": np.asarray(part["center"], dtype=float).tolist(),
            "size": np.asarray(part["size"], dtype=float).tolist(),
        }
        # closure verdict on the written part mesh
        closure = inspect_file(child_dir / "meshes" / "visual" / "part.obj")
        closed = bool(closure.closed)
        # child metadata
        object_json = json.loads((obj_dir / "object.json").read_text(
            encoding="utf-8")) if (obj_dir / "object.json").exists() else {}
        object_json.update({"object_id": child_id,
                            "split_from": object_id, "split_index": i,
                            "n_parts": len(parts),
                            "provenance": "phase14_entity_split_materialized"})
        if category and not object_json.get("category_name"):
            object_json["category_name"] = category
        (child_dir / "object.json").write_text(
            json.dumps(object_json, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8")
        facts = json.loads((obj_dir / "facts.json").read_text(
            encoding="utf-8")) if (obj_dir / "facts.json").exists() else {}
        facts["object_id"] = child_id
        facts["bbox"] = world_box
        facts["split"] = {
            "from": object_id, "part_index": i, "n_parts": len(parts),
            "axis": axis, "edges": edges,
            "closed_part_mesh": closed,
            "components_evidence": parse_n_components(facts),
        }
        facts.setdefault("notes", []).append(
            f"phase14 geometric split materialisation from {object_id} "
            f"(part {i + 1}/{len(parts)})")
        (child_dir / "facts.json").write_text(
            json.dumps(facts, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8")
        fit = json.loads((obj_dir / "fit.json").read_text(
            encoding="utf-8")) if (obj_dir / "fit.json").exists() else {}
        fit.setdefault("placement_refine", {})["phase14_split_from"] = {
            "parent": object_id, "part_index": i, "n_parts": len(parts),
            "edges": edges, "axis": axis}
        (child_dir / "fit.json").write_text(
            json.dumps(fit, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8")
        if (obj_dir / "program.py").exists():
            shutil.copyfile(obj_dir / "program.py", child_dir / "program.py")
        (child_dir / "object.xml").write_text(
            _child_xml(child_id, body_pos, body_quat, local_center,
                       local_half, parent_mass / len(parts)),
            encoding="utf-8")
        new_entry = dict(parent_entry)
        new_entry.update({"object_id": child_id, "split_from": object_id,
                          "split_index": i, "n_parts": len(parts)})
        plan_objects.append(new_entry)
        records.append({
            "object_id": object_id, "child_id": child_id, "part_index": i,
            "n_parts": len(parts), "axis": axis, "edges": edges,
            "world_box": world_box, "local_box": {
                "min": local_lo.tolist(), "max": local_hi.tolist()},
            "closed_part_mesh": closed,
            "applied": True, "materialized": True,
            "mesh": str(child_dir / "meshes" / "visual" / "part.obj"),
        })
    # rewrite plan: replace parent with children; remap references to parent
    all_ids = {str(e.get("object_id")) for e in plan_objects}
    for entry in plan_objects:
        deps = [str(d) for d in (entry.get("dependencies") or [])]
        if object_id in deps:
            mapped: list[str] = []
            for d in deps:
                if d == object_id:
                    mapped.extend([c for c in child_ids if c in all_ids])
                else:
                    mapped.append(d)
            entry["dependencies"] = mapped
    plan["objects"] = plan_objects
    plan.setdefault("split_materialization", []).append({
        "parent": object_id, "children": child_ids,
        "axis": axis, "edges": edges})
    plan_path.write_text(json.dumps(plan, indent=2, ensure_ascii=False,
                                    default=float) + "\n", encoding="utf-8")
    # retire parent object dir
    shutil.rmtree(obj_dir)
    # clean appearance params references to the parent
    params_path = run_dir / "appearance_params.json"
    if params_path.exists():
        try:
            params = json.loads(params_path.read_text(encoding="utf-8")) or {}
        except ValueError:
            params = {}
        mats = params.get("materials") or {}
        if isinstance(mats, dict):
            params["materials"] = {k: v for k, v in mats.items()
                                   if not str(k).startswith(object_id + "__")}
        parts_rec = [p for p in (params.get("parts") or [])
                     if str(p.get("object_id")) != object_id]
        params["parts"] = parts_rec
        params.setdefault("split_materialization", []).append({
            "parent": object_id, "children": child_ids})
        params_path.write_text(json.dumps(params, indent=2, ensure_ascii=False,
                                          default=float) + "\n", encoding="utf-8")
    integrate(run_dir)
    return records


def materialize_splits(run_dir: str | Path, *,
                       decisions: list[Mapping[str, Any]] | None = None
                       ) -> dict[str, Any]:
    """Materialise all accepted split decisions in a run directory.

    If ``decisions`` is None, reads ``scene/entity_report.json`` and takes the
    accepted split proposals.  Writes ``scene/entity_split_log.json`` and
    updates ``scene/entity_report.json`` decisions with ``applied=true``.
    Returns the per-run log.
    """
    run_dir = Path(run_dir)
    report_path = run_dir / "scene" / "entity_report.json"
    report = json.loads(report_path.read_text(encoding="utf-8")) if \
        report_path.exists() else {}
    if decisions is None:
        decisions = [d for d in (report.get("split_decisions") or [])
                     if d.get("accepted")]
    records: list[dict[str, Any]] = []
    for decision in decisions:
        oid = str(decision.get("object_id"))
        if not (run_dir / "objects" / oid).is_dir():
            # already materialized (children exist) - skip idempotently
            continue
        try:
            recs = materialize_object_split(run_dir, oid, decision)
        except Exception as exc:  # a failed split must not break the run
            records.append({"object_id": oid, "applied": False,
                            "materialized": False,
                            "error": f"{type(exc).__name__}: {exc}"})
            continue
        records.extend(recs)
        for d in report.get("split_decisions") or []:
            if str(d.get("object_id")) == oid:
                d["applied"] = bool(recs)
                d["materialized"] = bool(recs)
                d["materialized_children"] = [
                    f"{oid}_p{i}" for i in range(len(recs))]
                d["withheld_reason"] = None
    materialized_objects = sorted({r["object_id"] for r in records
                                   if r.get("materialized")})
    log = {
        "stage": "phase14_entity_split_materialization",
        "run_dir": str(run_dir),
        "n_proposals": len(list(decisions)),
        "n_materialized_objects": len(materialized_objects),
        "materialized_objects": materialized_objects,
        "n_children": sum(1 for r in records if r.get("materialized")),
        "records": records,
    }
    log_path = run_dir / "scene" / "entity_split_log.json"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(json.dumps(log, indent=2, ensure_ascii=False,
                                   default=float) + "\n", encoding="utf-8")
    if report:
        report["split_materialization"] = {
            "n_materialized_objects": len(materialized_objects),
            "materialized_objects": materialized_objects,
            "log": str(log_path),
        }
        report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False,
                                          default=float) + "\n",
                               encoding="utf-8")
    return log
