"""Differentiable primitive kernels for the Phase 2 tensor side (P1).

Every builder has the signature ``build(params, res) -> (verts, faces)``:

* ``params`` holds floats or scalar tensors (including nested lists/tuples for
  profiles and paths);
* ``res`` holds the fixed mesh resolution (segment counts etc.) and must not
  depend on the fitted values;
* ``verts`` is ``(V, 3)`` and ``faces`` is ``(F, 3)``, both torch tensors.

Topology is fixed by ``res`` alone.  Where a primitive needs a triangulation
that depends on the polygon shape (extrude caps), the triangulation is chosen
once from nominal numeric values (see :func:`reset_topology_cache`) and then
reused for every parameter set, so gradients never flow through index choices.

All primitives are built in their canonical orientation (+Z axis for
cylinder/revolve/tube), matching `blender_impl.py`.
"""

from __future__ import annotations

import math
from typing import Any, Iterable, Sequence

import numpy as np
import torch

# --------------------------------------------------------------------------
# tensor helpers
# --------------------------------------------------------------------------


def _iter_tensors(value: Any) -> Iterable[torch.Tensor]:
    if isinstance(value, torch.Tensor):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _iter_tensors(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _iter_tensors(item)


def _ref_of(*values: Any) -> tuple[torch.dtype, torch.device]:
    for value in values:
        for t in _iter_tensors(value):
            return t.dtype, t.device
    return torch.float64, torch.device("cpu")


_SCALAR_CACHE: dict[tuple, torch.Tensor] = {}


def _as_scalar(value: Any, ref: tuple[torch.dtype, torch.device]) -> torch.Tensor:
    if (isinstance(value, torch.Tensor) and value.dtype == ref[0]
            and value.device == ref[1]):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        key = (type(value), value, ref[0], ref[1])
        tensor = _SCALAR_CACHE.get(key)
        if tensor is None:
            tensor = torch.as_tensor(value, dtype=ref[0], device=ref[1])
            _SCALAR_CACHE[key] = tensor
        return tensor
    return torch.as_tensor(value, dtype=ref[0], device=ref[1])


def _stack(values: Sequence[Any], ref: tuple[torch.dtype, torch.device]) -> torch.Tensor:
    return torch.stack([_as_scalar(v, ref) for v in values])


def _points2(points: Sequence[Sequence[Any]],
             ref: tuple[torch.dtype, torch.device]) -> torch.Tensor:
    # Column-wise stacking: one torch.stack per coordinate instead of one per
    # point (the vectorised programs hand back long lists of scalar views).
    if points and all(len(pt) == 2 for pt in points):
        return torch.stack([torch.stack([_as_scalar(pt[0], ref) for pt in points]),
                            torch.stack([_as_scalar(pt[1], ref) for pt in points])],
                           dim=1)
    return torch.stack([_stack(pt, ref) for pt in points])


def _points3(points: Sequence[Sequence[Any]],
             ref: tuple[torch.dtype, torch.device]) -> torch.Tensor:
    if points and all(len(pt) == 3 for pt in points):
        return torch.stack([torch.stack([_as_scalar(pt[k], ref) for pt in points])
                            for k in range(3)], dim=1)
    return torch.stack([_stack(pt, ref) for pt in points])


def _detach_np(value: Any) -> np.ndarray:
    if isinstance(value, torch.Tensor):
        return value.detach().cpu().double().numpy()
    if isinstance(value, (list, tuple)):
        return np.asarray([_detach_np(v) for v in value], dtype=float)
    return np.asarray(value, dtype=float)


def _is_axis_radius(value: Any) -> bool:
    if isinstance(value, torch.Tensor):
        return abs(float(value.detach().cpu())) < 1e-9
    return abs(float(value)) < 1e-9


def _faces(quads: Sequence[Sequence[int]]) -> torch.Tensor:
    """Triangulate a list of quads/polygons with a fixed fan."""
    tris: list[list[int]] = []
    for poly in quads:
        for i in range(1, len(poly) - 1):
            tris.append([poly[0], poly[i], poly[i + 1]])
    return torch.tensor(tris, dtype=torch.long)


def _canonical_winding(verts: torch.Tensor, faces: torch.Tensor,
                       direction: torch.Tensor) -> torch.Tensor:
    """Flip each triangle whose normal does not point along ``direction``."""
    a = verts[faces[:, 0]]
    b = verts[faces[:, 1]]
    c = verts[faces[:, 2]]
    normals = torch.cross(b - a, c - a, dim=1)
    flip = (normals @ direction) < 0
    out = faces.clone()
    out[flip] = out[flip][:, [0, 2, 1]]
    return out


# --------------------------------------------------------------------------
# pose
# --------------------------------------------------------------------------

def rotation_matrix(rpy: Sequence[Any],
                    ref: tuple[torch.dtype, torch.device] | None = None) -> torch.Tensor:
    """Rz(yaw) @ Ry(pitch) @ Rx(roll), matching the DSL convention."""
    ref = ref or _ref_of(*rpy)
    roll, pitch, yaw = (_as_scalar(v, ref) for v in rpy)
    cr, sr = torch.cos(roll), torch.sin(roll)
    cp, sp = torch.cos(pitch), torch.sin(pitch)
    cy, sy = torch.cos(yaw), torch.sin(yaw)
    zero = _as_scalar(0.0, ref)
    one = _as_scalar(1.0, ref)
    rx = torch.stack([torch.stack([one, zero, zero]),
                      torch.stack([zero, cr, -sr]),
                      torch.stack([zero, sr, cr])])
    ry = torch.stack([torch.stack([cp, zero, sp]),
                      torch.stack([zero, one, zero]),
                      torch.stack([-sp, zero, cp])])
    rz = torch.stack([torch.stack([cy, -sy, zero]),
                      torch.stack([sy, cy, zero]),
                      torch.stack([zero, zero, one])])
    return rz @ ry @ rx


def transform_points(verts: torch.Tensor, xyz: Sequence[Any], rpy: Sequence[Any]) -> torch.Tensor:
    ref = (verts.dtype, verts.device)
    rot = rotation_matrix(rpy, ref)
    trans = _stack(xyz, ref)
    return verts @ rot.transpose(0, 1) + trans


def apply_pose(verts: torch.Tensor, xyz: Sequence[Any], rpy: Sequence[Any]) -> torch.Tensor:
    return transform_points(verts, xyz, rpy)


# --------------------------------------------------------------------------
# box
# --------------------------------------------------------------------------

def build_box(params: dict[str, Any], res: dict[str, Any] | None = None):
    ref = _ref_of(params["size"])
    half = _stack(params["size"], ref) / 2.0
    sx, sy, sz = half[0], half[1], half[2]
    zero, one = _as_scalar(0.0, ref), _as_scalar(1.0, ref)
    verts = torch.stack([
        torch.stack([-sx, -sy, -sz]), torch.stack([sx, -sy, -sz]),
        torch.stack([sx, sy, -sz]), torch.stack([-sx, sy, -sz]),
        torch.stack([-sx, -sy, sz]), torch.stack([sx, -sy, sz]),
        torch.stack([sx, sy, sz]), torch.stack([-sx, sy, sz]),
    ])
    quads = [[0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4],
             [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]]
    del zero, one
    return verts, _faces(quads)


# --------------------------------------------------------------------------
# rounded box (exact Minkowski-sum surface, cube-grid parameterization)
# --------------------------------------------------------------------------

_TOPO_CACHE: dict[tuple, Any] = {}


def reset_topology_cache() -> None:
    """Clear triangulation choices cached from nominal numeric values."""
    _TOPO_CACHE.clear()


def _rounded_box_grid(subdiv: int):
    """Unique vertices and faces of a cube surface, welded at the edges."""
    key = ("rounded_box_grid", subdiv)
    if key in _TOPO_CACHE:
        return _TOPO_CACHE[key]
    verts: list[tuple[float, float, float]] = []
    index: dict[tuple, int] = {}

    def vid(u: tuple[float, float, float]) -> int:
        k = tuple(round(v, 12) for v in u)
        if k not in index:
            index[k] = len(verts)
            verts.append(u)
        return index[k]

    quads: list[list[int]] = []
    grid = []
    for i in range(subdiv + 1):
        grid.append(-1.0 + 2.0 * i / subdiv)
    for axis in range(3):
        b, c = (axis + 1) % 3, (axis + 2) % 3
        for sign in (-1.0, 1.0):
            ids = [[0] * (subdiv + 1) for _ in range(subdiv + 1)]
            for i in range(subdiv + 1):
                for j in range(subdiv + 1):
                    u = [0.0, 0.0, 0.0]
                    u[axis] = sign
                    u[b] = grid[i]
                    u[c] = grid[j]
                    ids[i][j] = vid((u[0], u[1], u[2]))
            for i in range(subdiv):
                for j in range(subdiv):
                    quad = [ids[i][j], ids[i + 1][j], ids[i + 1][j + 1], ids[i][j + 1]]
                    if sign < 0:
                        quad = quad[::-1]
                    quads.append(quad)
    out = (torch.tensor(verts, dtype=torch.float64), _faces(quads))
    _TOPO_CACHE[key] = out
    return out


def build_rounded_box(params: dict[str, Any], res: dict[str, Any] | None = None):
    res = res or {}
    subdiv = int(res.get("rounded_box_subdiv", 8))
    ref = _ref_of(params["size"], params["radius"])
    half = _stack(params["size"], ref) / 2.0
    radius = _as_scalar(params["radius"], ref)

    base_verts, base_faces = _rounded_box_grid(subdiv)
    base_verts = base_verts.to(dtype=ref[0], device=ref[1])
    base_faces = base_faces.to(base_verts.device)

    # q(u) = clamp(u*half, -b, b) + r * normalize(u*half - clamp(...)),
    # b = half - r.  On the cube surface this is exactly the rounded box.
    b = (half - radius).clamp_min(0.0)
    p = base_verts * half
    c = torch.maximum(torch.minimum(p, b), -b)
    v = p - c
    norm = torch.linalg.vector_norm(v, dim=1, keepdim=True).clamp_min(1e-12)
    verts = c + radius * (v / norm)
    return verts, base_faces


# --------------------------------------------------------------------------
# cylinder
# --------------------------------------------------------------------------

def build_cylinder(params: dict[str, Any], res: dict[str, Any] | None = None):
    res = res or {}
    segments = int(res.get("cylinder_segments", 64))
    ref = _ref_of(params["radius"], params["height"])
    radius = _as_scalar(params["radius"], ref)
    half_h = _as_scalar(params["height"], ref) / 2.0
    zero = _as_scalar(0.0, ref)

    angles = torch.arange(segments, dtype=ref[0], device=ref[1]) * (2 * math.pi / segments)
    cos, sin = torch.cos(angles), torch.sin(angles)
    ones = torch.ones_like(cos)
    bot = torch.stack([radius * cos, radius * sin, -half_h * ones], dim=1)
    top = torch.stack([radius * cos, radius * sin, half_h * ones], dim=1)
    bottom_center = torch.stack([zero, zero, -half_h])
    top_center = torch.stack([zero, zero, half_h])
    verts = torch.cat([bottom_center[None], top_center[None], bot, top], dim=0)

    bc, tc, b0, t0 = 0, 1, 2, 2 + segments
    quads = []
    for k in range(segments):
        k2 = (k + 1) % segments
        quads.append([b0 + k, b0 + k2, t0 + k2, t0 + k])
        quads.append([bc, b0 + k2, b0 + k])      # bottom, normal -z
        quads.append([tc, t0 + k, t0 + k2])      # top, normal +z
    return verts, _faces(quads)


# --------------------------------------------------------------------------
# sphere
# --------------------------------------------------------------------------

def build_sphere(params: dict[str, Any], res: dict[str, Any] | None = None):
    res = res or {}
    segments = int(res.get("sphere_segments", 48))
    rings = int(res.get("sphere_rings", 24))
    if rings < 2:
        raise ValueError("sphere needs at least 2 rings")
    ref = _ref_of(params["radius"])
    radius = _as_scalar(params["radius"], ref)

    ring_verts = []
    for i in range(1, rings):
        phi = math.pi * i / rings
        sp, cp = math.sin(phi), math.cos(phi)
        for j in range(segments):
            theta = 2 * math.pi * j / segments
            ring_verts.append([radius * sp * math.cos(theta),
                               radius * sp * math.sin(theta),
                               radius * cp])
    verts = torch.stack([_stack(v, ref) for v in ring_verts])
    top = torch.stack([_as_scalar(0.0, ref), _as_scalar(0.0, ref), radius])
    bottom = torch.stack([_as_scalar(0.0, ref), _as_scalar(0.0, ref), -radius])
    verts = torch.cat([top[None], bottom[None], verts], dim=0)

    top_id, bot_id, r0 = 0, 1, 2
    quads = []
    # top cap
    for j in range(segments):
        j2 = (j + 1) % segments
        quads.append([top_id, r0 + j, r0 + j2])
    # middle
    for i in range(rings - 2):
        a = r0 + i * segments
        b = r0 + (i + 1) * segments
        for j in range(segments):
            j2 = (j + 1) % segments
            quads.append([a + j, b + j, b + j2, a + j2])
    # bottom cap
    last = r0 + (rings - 2) * segments
    for j in range(segments):
        j2 = (j + 1) % segments
        quads.append([bot_id, last + j2, last + j])
    return verts, _faces(quads)


# --------------------------------------------------------------------------
# cap triangulation (extrude / loft), chosen once from nominal values
# --------------------------------------------------------------------------

def _point_in_polygon(pt: np.ndarray, poly: np.ndarray) -> bool:
    x, y = float(pt[0]), float(pt[1])
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if ((y1 > y) != (y2 > y)):
            xin = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < xin:
                inside = not inside
    return inside


def _shape_key(rings: Sequence[np.ndarray]) -> tuple:
    arr = np.concatenate([np.asarray(r, dtype=float).ravel() for r in rings])
    return tuple(float(v) for v in np.round(arr, 9).tolist())


def _signed_area(poly: np.ndarray) -> float:
    x, y = poly[:, 0], poly[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def _seg_cross(a, b, c, d) -> bool:
    def orient(p, q, r):
        return np.sign((q[0] - p[0]) * (r[1] - p[1])
                       - (q[1] - p[1]) * (r[0] - p[0]))
    o1, o2 = orient(a, b, c), orient(a, b, d)
    o3, o4 = orient(c, d, a), orient(c, d, b)
    return bool(o1 * o2 < 0 and o3 * o4 < 0)


def _bridge_ok(outer: np.ndarray, hole: np.ndarray, i: int, j: int) -> bool:
    a, b = outer[i], hole[j]
    n_o, n_h = len(outer), len(hole)
    for k in range(n_o):
        if k in ((i - 1) % n_o, i):
            continue
        if _seg_cross(a, b, outer[k], outer[(k + 1) % n_o]):
            return False
    for k in range(n_h):
        if k in ((j - 1) % n_h, j):
            continue
        if _seg_cross(a, b, hole[k], hole[(k + 1) % n_h]):
            return False
    return True


def _merge_hole(outer: np.ndarray, hole: np.ndarray) -> np.ndarray:
    """Splice a hole into the outer contour through the shortest valid bridge."""
    if _signed_area(outer) < 0:
        outer = outer[::-1]
    if _signed_area(hole) > 0:
        hole = hole[::-1]
    best = None
    for j in range(len(hole)):
        for i in range(len(outer)):
            if not _bridge_ok(outer, hole, i, j):
                continue
            distance = float(np.hypot(*(outer[i] - hole[j])))
            if best is None or distance < best[0]:
                best = (distance, i, j)
    if best is None:
        raise ValueError("cannot bridge a hole to the outer contour")
    _, i, j = best
    rolled = np.roll(hole, -j, axis=0)
    merged = np.concatenate([outer[:i + 1], rolled, rolled[:1], outer[i:]])
    return merged


def _earclip(poly: np.ndarray) -> np.ndarray:
    """Ear clipping for a simple polygon (either winding).

    The polygon is normalized to counter-clockwise first and the triangle
    indices are mapped back to the caller's vertex order (clockwise loft
    sections used to fail with no triangles, p2s_design 2026-12-08).
    """
    poly = np.asarray(poly, dtype=float)
    reverse = _signed_area(poly) < 0
    if reverse:
        poly = poly[::-1]
    n = len(poly)
    indices = list(range(n))
    triangles: list[list[int]] = []
    guard = 0
    while len(indices) > 3 and guard < 4 * n * n:
        guard += 1
        found = False
        m = len(indices)
        for k in range(m):
            ia, ib, ic = indices[k - 1], indices[k], indices[(k + 1) % m]
            a, b, c = poly[ia], poly[ib], poly[ic]
            cross = ((b[0] - a[0]) * (c[1] - a[1])
                     - (b[1] - a[1]) * (c[0] - a[0]))
            if cross <= 1e-18:  # reflex or degenerate
                continue
            centroid = (a + b + c) / 3.0
            if not _point_in_polygon(centroid, poly):
                continue
            blocked = False
            for other in indices:
                if other in (ia, ib, ic):
                    continue
                if _point_in_triangle(poly[other], a, b, c):
                    blocked = True
                    break
            if blocked:
                continue
            triangles.append([ia, ib, ic])
            indices.pop(k)
            found = True
            break
        if not found:
            break
    if len(indices) == 3:
        triangles.append(indices)
    if not triangles:
        raise ValueError("ear clipping produced no triangles")
    tris = np.asarray(triangles, dtype=np.int64)
    if reverse:
        tris = (n - 1) - tris
    return tris


def _point_in_triangle(p, a, b, c) -> bool:
    def sign(p1, p2, p3):
        return (p1[0] - p3[0]) * (p2[1] - p3[1]) - (p2[0] - p3[0]) * (p1[1] - p3[1])
    d1, d2, d3 = sign(p, a, b), sign(p, b, c), sign(p, c, a)
    has_neg = d1 < 0 or d2 < 0 or d3 < 0
    has_pos = d1 > 0 or d2 > 0 or d3 > 0
    return not (has_neg and has_pos) and abs(d1) > 1e-18 and abs(d2) > 1e-18 \
        and abs(d3) > 1e-18


def _cap_triangles(rings: Sequence[np.ndarray], key: tuple) -> torch.Tensor:
    """Triangulate a polygon with holes by bridging and ear clipping.

    The previous Delaunay + interior-sampling filter could leave boundary
    edges between the outer contour and a hole (the comb/syringe caps were not
    closed and the export repaired them to a convex hull).  Bridging each hole
    into the outer contour and ear clipping the resulting simple polygon gives
    a closed cap (p2s_design, 2026-12-08).
    """
    if key in _TOPO_CACHE:
        return _TOPO_CACHE[key]
    outer = np.asarray(rings[0], dtype=float)
    holes = [np.asarray(h, dtype=float) for h in rings[1:]]
    if len(outer) < 3:
        raise ValueError("cap needs at least 3 points")
    if len(outer) == 3 and not holes:
        tris = np.array([[0, 1, 2]], dtype=np.int64)
    else:
        # Work in an index space of the concatenated rings so the output can be
        # mapped back to the kernel's vertex order.
        offset = 0
        merged = outer.copy()
        origin = list(range(len(outer)))
        offset = len(outer)
        for hole in holes:
            hole_idx = list(range(offset, offset + len(hole)))
            offset += len(hole)
            # Merge in index space by tracking the merged contour's indices.
            merged_pts, merged_idx = _merge_hole_indexed(merged, origin, hole,
                                                        hole_idx)
            merged, origin = merged_pts, merged_idx
        local = _earclip(merged)
        tris = np.asarray([[origin[i] for i in tri] for tri in local],
                          dtype=np.int64)
    out = torch.tensor(tris, dtype=torch.long)
    _TOPO_CACHE[key] = out
    return out


def _merge_hole_indexed(outer, outer_idx, hole, hole_idx):
    if _signed_area(outer) < 0:
        outer = outer[::-1]
        outer_idx = outer_idx[::-1]
    if _signed_area(hole) > 0:
        hole = hole[::-1]
        hole_idx = hole_idx[::-1]
    best = None
    for j in range(len(hole)):
        for i in range(len(outer)):
            if not _bridge_ok(outer, hole, i, j):
                continue
            distance = float(np.hypot(*(outer[i] - hole[j])))
            if best is None or distance < best[0]:
                best = (distance, i, j)
    if best is None:
        raise ValueError("cannot bridge a hole to the outer contour")
    _, i, j = best
    hole_pts = np.roll(hole, -j, axis=0)
    hole_ids = (list(hole_idx[j:]) + list(hole_idx[:j])) if j else list(hole_idx)
    merged_pts = np.concatenate([outer[:i + 1], hole_pts, hole_pts[:1], outer[i:]])
    merged_idx = (list(outer_idx[:i + 1]) + hole_ids + [hole_ids[0]]
                  + list(outer_idx[i:]))
    return merged_pts, merged_idx


def _orient_cap(verts: torch.Tensor, faces: torch.Tensor,
                direction: torch.Tensor) -> torch.Tensor:
    return _canonical_winding(verts, faces, direction)


# --------------------------------------------------------------------------
# extrude
# --------------------------------------------------------------------------

def _ring_area(ring) -> float:
    if all(isinstance(c, torch.Tensor) for pt in ring for c in pt):
        # one device round-trip per ring instead of one per coordinate
        pts = torch.stack([torch.stack([c.reshape(()) for c in pt]) for pt in ring])
        x, y = pts[:, 0], pts[:, 1]
        return 0.5 * float(torch.sum(x * torch.roll(y, -1)
                                     - torch.roll(x, -1) * y))
    pts = np.asarray([[float(_detach_np(c)) for c in pt] for pt in ring], dtype=float)
    return _signed_area(pts)


def _normalize_rings(rings_xy):
    """Outer counter-clockwise, holes clockwise (outward normals)."""
    out = []
    for index, ring in enumerate(rings_xy):
        area = _ring_area(ring)
        want_positive = index == 0
        if (area > 0) != want_positive:
            ring = list(ring)[::-1]
        out.append(ring)
    return out


def build_extrude(params: dict[str, Any], res: dict[str, Any] | None = None):
    ref = _ref_of(params["profile"], params.get("holes") or [], params["height"])
    height = _as_scalar(params["height"], ref)
    rings_xy = _normalize_rings([params["profile"], *list(params.get("holes") or [])])
    ring_pts = [_points2(r, ref) for r in rings_xy]
    cap = bool(params.get("cap", True))

    counts = tuple(len(r) for r in rings_xy)
    bottom_parts, top_parts, side_quads = [], [], []
    offset = 0
    offsets = []
    for pts in ring_pts:
        offsets.append(offset)
        z0 = torch.zeros((len(pts), 1), dtype=ref[0], device=ref[1])
        z1 = torch.ones((len(pts), 1), dtype=ref[0], device=ref[1]) * height
        bottom_parts.append(torch.cat([pts, z0], dim=1))
        top_parts.append(torch.cat([pts, z1], dim=1))
        offset += len(pts)
    bottom = torch.cat(bottom_parts, dim=0)
    top = torch.cat(top_parts, dim=0)
    verts = torch.cat([bottom, top], dim=0)
    n_total = bottom.shape[0]

    # side walls
    for ring_index, off in enumerate(offsets):
        count = counts[ring_index]
        for i in range(count):
            j = (i + 1) % count
            a, b = off + i, off + j
            # Rings are normalized (outer CCW, holes CW) so one winding order
            # gives outward normals for both.
            side_quads.append([a, b, n_total + b, n_total + a])
    side_faces = _faces(side_quads).to(verts.device)

    face_parts = [side_faces]
    if cap:
        nominal = [np.asarray([_detach_np(c) for c in r], dtype=float)[:, :2]
                   for r in rings_xy]
        ident = (res or {}).get("topology_key")
        key = ("extrude_cap", counts, ident if ident is not None
               else _shape_key(nominal))
        tri = _cap_triangles(nominal, key)
        tri_t = tri.to(verts.device)
        bottom_faces = tri_t.clone()
        top_faces = tri_t + n_total
        down = torch.tensor([0.0, 0.0, -1.0], dtype=ref[0], device=ref[1])
        up = torch.tensor([0.0, 0.0, 1.0], dtype=ref[0], device=ref[1])
        bottom_faces = _orient_cap(verts, bottom_faces, down)
        top_faces = _orient_cap(verts, top_faces, up)
        face_parts.extend([bottom_faces, top_faces])
    return verts, torch.cat(face_parts, dim=0)


# --------------------------------------------------------------------------
# revolve
# --------------------------------------------------------------------------

def build_revolve(params: dict[str, Any], res: dict[str, Any] | None = None):
    res = res or {}
    segments = int(res.get("revolve_segments", 64))
    profile = params["profile"]
    ref = _ref_of(profile, params.get("angle_deg", 360.0))
    angle_deg = params.get("angle_deg", 360.0)
    angle = _as_scalar(angle_deg, ref) * (math.pi / 180.0)
    closed = abs(float(_detach_np(angle_deg))) % 360.0 < 1e-9
    count = segments if closed else segments + 1

    rings: list[torch.Tensor] = []
    axis_flags: list[bool] = []
    for r, z in profile:
        axis = _is_axis_radius(r)
        axis_flags.append(axis)
        zt = _as_scalar(z, ref)
        if axis:
            rings.append(torch.stack([_as_scalar(0.0, ref), _as_scalar(0.0, ref), zt])[None])
        else:
            rt = _as_scalar(r, ref)
            thetas = torch.arange(count, dtype=ref[0], device=ref[1])
            thetas = thetas * (angle / segments)
            # keep z differentiable
            ring = torch.stack([rt * torch.cos(thetas), rt * torch.sin(thetas),
                                zt * torch.ones_like(thetas)], dim=1)
            rings.append(ring)
    verts = torch.cat(rings, dim=0)
    offsets = []
    off = 0
    for ring in rings:
        offsets.append(off)
        off += ring.shape[0]

    quads: list[list[int]] = []
    n = len(profile)
    for i in range(n):
        j = (i + 1) % n
        a_off, b_off = offsets[i], offsets[j]
        a_axis, b_axis = axis_flags[i], axis_flags[j]
        for k in range(segments):
            k2 = (k + 1) % count if closed else k + 1
            if k2 >= count:
                continue
            a1 = a_off if a_axis else a_off + k
            a2 = a_off if a_axis else a_off + k2
            b1 = b_off if b_axis else b_off + k
            b2 = b_off if b_axis else b_off + k2
            poly = []
            for v in (a1, a2, b2, b1):
                if v not in poly:
                    poly.append(v)
            if len(poly) >= 3:
                quads.append(poly)
    faces = _faces(quads).to(verts.device)

    if not closed:
        # Cap both open ends with the profile polygon in the (r, z) plane.
        prof = np.asarray([[_detach_np(r), _detach_np(z)] for r, z in profile], dtype=float)
        ident = (res or {}).get("topology_key")
        key = ("revolve_cap", len(profile), segments,
               ident if ident is not None else _shape_key([prof]))
        tri = _cap_triangles([prof], key).to(verts.device)
        # Map (r, z) triangle indices to ring vertices at theta=0 / theta=end.
        def map_cap(theta_value: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
            cap_verts = []
            for r, z in profile:
                rt, zt = _as_scalar(r, ref), _as_scalar(z, ref)
                cap_verts.append(torch.stack([rt * torch.cos(theta_value),
                                              rt * torch.sin(theta_value), zt]))
            return torch.stack(cap_verts), tri
        theta0 = _as_scalar(0.0, ref)
        theta1 = angle
        v0, f0 = map_cap(theta0)
        v1, f1 = map_cap(theta1)
        verts = torch.cat([verts, v0, v1], dim=0)
        base = verts.shape[0] - 2 * len(profile)
        f0 = f0 + base
        f1 = f1 + base + len(profile)
        # Outward normals: -e_theta at start, +e_theta at end.
        d0 = torch.stack([torch.sin(theta0), -torch.cos(theta0), _as_scalar(0.0, ref)])
        d1 = torch.stack([-torch.sin(theta1), torch.cos(theta1), _as_scalar(0.0, ref)])
        f0 = _orient_cap(verts, f0, d0)
        f1 = _orient_cap(verts, f1, d1)
        faces = torch.cat([faces, f0, f1], dim=0)
    return verts, faces


# --------------------------------------------------------------------------
# loft
# --------------------------------------------------------------------------

def build_loft(params: dict[str, Any], res: dict[str, Any] | None = None):
    profiles = list(params["profiles"])
    # All sections must share one winding; reversing only some of them would
    # twist the ring correspondence, so mixed windings are rejected with a
    # clear message and clockwise sections are reversed together.
    signs = {_ring_area(sec) >= 0 for sec in profiles}
    if len(signs) > 1:
        raise ValueError(
            "loft: all sections must use the same winding direction; reverse "
            "the clockwise sections instead of mixing orientations")
    if profiles and _ring_area(profiles[0]) < 0:
        profiles = [list(sec)[::-1] for sec in profiles]
    counts = {len(sec) for sec in profiles}
    if len(counts) != 1:
        raise ValueError("loft: all sections need the same vertex count")
    n = counts.pop()
    ref = _ref_of(profiles, params.get("z_positions") or [])
    zs = params.get("z_positions")
    if zs is None:
        zs = [float(i) / max(1, len(profiles) - 1) for i in range(len(profiles))]

    ring_tensors = []
    for sec, z in zip(profiles, zs):
        xy = _points2(sec, ref)
        zt = _as_scalar(z, ref)
        ring_tensors.append(torch.cat([xy, zt * torch.ones((n, 1), dtype=ref[0],
                                                           device=ref[1])], dim=1))
    verts = torch.cat(ring_tensors, dim=0)
    quads: list[list[int]] = []
    for r in range(len(ring_tensors) - 1):
        a, b = r * n, (r + 1) * n
        for i in range(n):
            j = (i + 1) % n
            quads.append([a + i, a + j, b + j, b + i])
    faces = _faces(quads).to(verts.device)

    # caps; each end uses its own nominal section for triangulation.  With a
    # fixed topology key the triangulation is cached, so the per-point
    # device->host conversion of the sections is skipped after the first run.
    ident = (res or {}).get("topology_key")
    key = ("loft_cap", n, len(profiles))
    bot_key = key + (0, ident)
    top_key = key + (1, ident)
    if ident is not None and bot_key in _TOPO_CACHE and top_key in _TOPO_CACHE:
        bottom_faces = _TOPO_CACHE[bot_key].to(verts.device)
        top_base = (len(ring_tensors) - 1) * n
        top_faces = _TOPO_CACHE[top_key].to(verts.device) + top_base
    else:
        nominal = [np.asarray([[_detach_np(c) for c in pt] for pt in sec],
                              dtype=float) for sec in profiles]
        if ident is None:
            bot_key = key + (0, _shape_key(nominal[:1]))
            top_key = key + (1, _shape_key(nominal[-1:]))
        bottom_faces = _cap_triangles(nominal[:1], bot_key).to(verts.device)
        top_base = (len(ring_tensors) - 1) * n
        top_faces = _cap_triangles(nominal[-1:], top_key).to(verts.device) + top_base
    down = torch.tensor([0.0, 0.0, -1.0], dtype=ref[0], device=ref[1])
    up = torch.tensor([0.0, 0.0, 1.0], dtype=ref[0], device=ref[1])
    bottom_faces = _orient_cap(verts, bottom_faces, down)
    top_faces = _orient_cap(verts, top_faces, up)
    faces = torch.cat([faces, bottom_faces, top_faces], dim=0)
    return verts, faces


# --------------------------------------------------------------------------
# tube
# --------------------------------------------------------------------------

def build_tube(params: dict[str, Any], res: dict[str, Any] | None = None):
    path = params["path"]
    segments = int(params.get("segments", 24))
    closed = bool(params.get("closed", False))
    ref = _ref_of(path, params["radius"])
    pts = _points3(path, ref)
    radius = _as_scalar(params["radius"], ref)
    n = pts.shape[0]
    if n < 2:
        raise ValueError("tube.path needs at least 2 points")
    if segments < 3:
        raise ValueError("tube.segments must be >= 3")

    def norm(v: torch.Tensor, eps: float = 1e-12) -> torch.Tensor:
        return v / torch.linalg.vector_norm(v, dim=-1, keepdim=True).clamp_min(eps)

    # tangents
    tangents = []
    for i in range(n):
        if closed:
            prev, nxt = pts[(i - 1) % n], pts[(i + 1) % n]
        else:
            prev, nxt = pts[max(i - 1, 0)], pts[min(i + 1, n - 1)]
        tangents.append(norm(nxt - prev))
    tangents_t = torch.stack(tangents)

    # initial frame uses a nominal, value-independent reference choice
    nominal_path = np.asarray([[_detach_np(c) for c in p] for p in path], dtype=float)
    t0_np = nominal_path[1] - nominal_path[0]
    t0_np = t0_np / max(np.linalg.norm(t0_np), 1e-12)
    ref_vec = np.array([0.0, 0.0, 1.0])
    if abs(float(np.dot(t0_np, ref_vec))) > 0.9:
        ref_vec = np.array([1.0, 0.0, 0.0])
    ref_t = torch.tensor(ref_vec, dtype=ref[0], device=ref[1])

    normals = [norm(torch.cross(tangents_t[0], ref_t))]
    for i in range(1, n):
        t_prev, t_cur = tangents_t[i - 1], tangents_t[i]
        axis = torch.cross(t_prev, t_cur)
        sin = torch.linalg.vector_norm(axis)
        cos = torch.dot(t_prev, t_cur).clamp(-1.0, 1.0)
        axis_hat = axis / sin.clamp_min(1e-12)
        n_prev = normals[-1]
        rotated = (n_prev * cos
                   + torch.cross(axis_hat, n_prev) * sin
                   + axis_hat * torch.dot(axis_hat, n_prev) * (1.0 - cos))
        normals.append(norm(torch.where(sin < 1e-9, n_prev, rotated)))
    binormals = [norm(torch.cross(tangents_t[i], normals[i])) for i in range(n)]

    ring_verts = []
    for center, normal, binormal in zip(pts, normals, binormals):
        thetas = torch.arange(segments, dtype=ref[0], device=ref[1]) * (2 * math.pi / segments)
        ring = center[None] + radius * (torch.cos(thetas)[:, None] * normal[None]
                                        + torch.sin(thetas)[:, None] * binormal[None])
        ring_verts.append(ring)
    verts = torch.cat(ring_verts, dim=0)

    pairs = [(i, i + 1) for i in range(n - 1)]
    if closed:
        pairs.append((n - 1, 0))
    quads: list[list[int]] = []
    for a, b in pairs:
        a0, b0 = a * segments, b * segments
        for k in range(segments):
            k2 = (k + 1) % segments
            quads.append([a0 + k, a0 + k2, b0 + k2, b0 + k])
    faces = _faces(quads).to(verts.device)
    if not closed:
        # end caps as fans around the path endpoints
        quads = []
        start_center = pts[0]
        end_center = pts[-1]
        vc = torch.stack([start_center, end_center])
        verts = torch.cat([verts, vc], dim=0)
        start_id, end_id = verts.shape[0] - 2, verts.shape[0] - 1
        start_quads, end_quads = [], []
        for k in range(segments):
            k2 = (k + 1) % segments
            start_quads.append([start_id, k2, k])
            end_base = (n - 1) * segments
            end_quads.append([end_id, end_base + k, end_base + k2])
        start_faces = _canonical_winding(verts, _faces(start_quads).to(verts.device),
                                         -tangents_t[0])
        end_faces = _canonical_winding(verts, _faces(end_quads).to(verts.device),
                                       tangents_t[-1])
        faces = torch.cat([faces, start_faces, end_faces], dim=0)
    return verts, faces


# --------------------------------------------------------------------------
# mesh file (fixed occluder, no gradients)
# --------------------------------------------------------------------------

_MESH_CACHE: dict[str, tuple[np.ndarray, np.ndarray]] = {}


def _load_mesh_file(path: str) -> tuple[np.ndarray, np.ndarray]:
    if path not in _MESH_CACHE:
        import trimesh

        mesh = trimesh.load(path, force="mesh", process=True)
        if mesh.is_empty or len(mesh.faces) == 0:
            raise ValueError(f"mesh_file {path}: no faces loaded")
        verts = np.asarray(mesh.vertices, dtype=float)
        faces = np.asarray(mesh.faces, dtype=np.int64)
        _MESH_CACHE[path] = (verts, faces)
    return _MESH_CACHE[path]


def build_mesh_file(params: dict[str, Any], res: dict[str, Any] | None = None):
    ref = _ref_of(params.get("_dtype_probe", 0.0))
    verts_np, faces_np = _load_mesh_file(str(params["path"]))
    verts = torch.tensor(verts_np, dtype=ref[0], device=ref[1])
    faces = torch.tensor(faces_np, dtype=torch.long, device=ref[1])
    return verts, faces


# --------------------------------------------------------------------------
# registry
# --------------------------------------------------------------------------

BUILDERS = {
    "box": build_box,
    "rounded_box": build_rounded_box,
    "cylinder": build_cylinder,
    "sphere": build_sphere,
    "extrude": build_extrude,
    "revolve": build_revolve,
    "loft": build_loft,
    "tube": build_tube,
    "mesh_file": build_mesh_file,
}


def build_primitive(primitive: str, params: dict[str, Any] | None = None,
                    res: dict[str, Any] | None = None):
    """Build a primitive, or return its builder when ``params`` is omitted."""
    try:
        builder = BUILDERS[primitive]
    except KeyError as exc:
        raise ValueError(f"unknown primitive {primitive!r}") from exc
    if params is None:
        return lambda p, r=None: builder(p, res if r is None else r)
    return builder(params, res)
