"""Differentiable primitive kernels for the Phase 2 tensor side (P1).

Every builder has the signature ``build(params, res) -> (verts, faces)``:

* ``params`` holds floats or scalar tensors (including nested lists/tuples for
  profiles and paths);
* ``res`` holds the fixed mesh resolution (segment counts etc.) and must not
  depend on the fitted values;
* ``verts`` is ``(V, 3)`` and ``faces`` is ``(F, 3)``, both torch tensors.

Profiles may be given as a list of point pairs (the legacy form), as an
``(xs, ys)`` pair of 1-D tensors, or as one ``(N, 2)`` tensor; the batched
forms keep the program side from rebuilding per-point scalar lists.
``build_primitives`` builds the same primitive for several entities in one
batched pass (box, cylinder and sphere), and every builder caches the face
indices that depend only on the resolution.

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


def _first_tensor(value: Any) -> torch.Tensor | None:
    """Return the first tensor without walking the rest of the structure.

    ``_ref_of`` only needs the dtype/device of the first tensor it sees; a
    short-circuiting lookup keeps profile conversion from traversing every
    scalar of every point.
    """
    if isinstance(value, torch.Tensor):
        return value
    if isinstance(value, dict):
        for item in value.values():
            found = _first_tensor(item)
            if found is not None:
                return found
    elif isinstance(value, (list, tuple)):
        for item in value:
            found = _first_tensor(item)
            if found is not None:
                return found
    return None


def _ref_of(*values: Any) -> tuple[torch.dtype, torch.device]:
    for value in values:
        t = _first_tensor(value)
        if t is not None:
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


def _to_ref(t: torch.Tensor, ref: tuple[torch.dtype, torch.device]) -> torch.Tensor:
    if t.dtype == ref[0] and t.device == ref[1]:
        return t
    return t.to(dtype=ref[0], device=ref[1])


def _stacked_points(points: Sequence[Sequence[Any]],
                    ref: tuple[torch.dtype, torch.device]) -> torch.Tensor | None:
    """Rebuild a point list from its underlying tensor views, when possible.

    Vectorised programs return ``[(xs[k], ys[k]) for k in range(n)]``, i.e.
    scalar views into two 1-D tensors (or consecutive runs of such views).
    Slicing those bases once is much cheaper than stacking ``2*n`` scalars and
    is numerically identical.  Returns ``None`` when the points are not views.
    """
    runs: list[list[Any]] = []  # base_x, base_y, off_x, off_y, step_x, step_y, n
    for pt in points:
        if len(pt) != 2:
            return None  # three-coordinate points take the generic path
        x, y = pt[0], pt[1]
        bx, by = getattr(x, "_base", None), getattr(y, "_base", None)
        if bx is None or by is None or bx.dim() != 1 or by.dim() != 1:
            return None
        # Slicing the base by storage offset is only equivalent to logical
        # indexing for a contiguous base that starts at offset 0.
        if (bx.storage_offset() != 0 or by.storage_offset() != 0
                or bx.stride(0) != 1 or by.stride(0) != 1):
            return None
        ox, oy = x.storage_offset(), y.storage_offset()
        if runs:
            run = runs[-1]
            if run[0] is bx and run[1] is by:
                if run[6] == 1:
                    run[4], run[5] = ox - run[2], oy - run[3]
                    if run[4] == 0 or run[5] == 0:
                        return None
                if ox == run[2] + run[6] * run[4] and oy == run[3] + run[6] * run[5]:
                    run[6] += 1
                    continue
            runs.append([bx, by, ox, oy, 0, 0, 1])
        else:
            runs.append([bx, by, ox, oy, 0, 0, 1])
    if not runs:
        return None
    parts = []
    for bx, by, sx, sy, step_x, step_y, count in runs:
        bx, by = _to_ref(bx, ref), _to_ref(by, ref)
        if count == 1:
            xv, yv = bx[sx][None], by[sy][None]
        else:
            xv = bx[sx:sx + count * step_x:step_x]
            yv = by[sy:sy + count * step_y:step_y]
        parts.append(torch.stack([xv, yv], dim=1))
    return torch.cat(parts, dim=0) if len(parts) > 1 else parts[0]


def _points2(points: Sequence[Sequence[Any]],
             ref: tuple[torch.dtype, torch.device]) -> torch.Tensor:
    stacked = _stacked_points(points, ref)
    if stacked is not None:
        return stacked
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


def _coerce_points2(value: Any,
                    ref: tuple[torch.dtype, torch.device]) -> torch.Tensor:
    """Accept a profile as point pairs, a ``(xs, ys)`` pair or an ``(N, 2)`` tensor.

    The batched forms let a program hand back one profile tensor instead of a
    Python list of per-point scalar views.
    """
    if isinstance(value, torch.Tensor):
        if value.dim() == 2 and value.shape[-1] == 2:
            return _to_ref(value, ref)
        if value.dim() == 1 and value.numel() == 2:
            return _to_ref(value, ref).reshape(1, 2)
    elif (isinstance(value, (tuple, list)) and len(value) == 2
          and all(isinstance(v, torch.Tensor) and v.dim() == 1 for v in value)
          and value[0].shape == value[1].shape):
        return torch.stack([_to_ref(value[0], ref), _to_ref(value[1], ref)], dim=1)
    return _points2(value, ref)


def _coerce_points3(value: Any,
                    ref: tuple[torch.dtype, torch.device]) -> torch.Tensor:
    if isinstance(value, torch.Tensor):
        if value.dim() == 2 and value.shape[-1] == 3:
            return _to_ref(value, ref)
    elif (isinstance(value, (tuple, list)) and len(value) == 3
          and all(isinstance(v, torch.Tensor) and v.dim() == 1 for v in value)
          and value[0].shape == value[1].shape == value[2].shape):
        return torch.stack([_to_ref(v, ref) for v in value], dim=1)
    return _points3(value, ref)


def _signed_area_tensor(pts: torch.Tensor) -> torch.Tensor:
    """Signed XY area of one ring ``(N, 2)`` or a batch ``(..., N, 2)``."""
    x, y = pts[..., 0], pts[..., 1]
    return 0.5 * (x * torch.roll(y, -1, dims=-1)
                  - torch.roll(x, -1, dims=-1) * y).sum(dim=-1)


def _detach_np(value: Any) -> np.ndarray:
    if isinstance(value, torch.Tensor):
        return value.detach().cpu().double().numpy()
    if isinstance(value, (list, tuple)):
        return np.asarray([_detach_np(v) for v in value], dtype=float)
    return np.asarray(value, dtype=float)


def _faces(quads: Sequence[Sequence[int]]) -> torch.Tensor:
    """Triangulate a list of quads/polygons with a fixed fan."""
    tris: list[list[int]] = []
    for poly in quads:
        for i in range(1, len(poly) - 1):
            tris.append([poly[0], poly[i], poly[i + 1]])
    return torch.tensor(tris, dtype=torch.long)


def _cached_faces(key: tuple, factory, device: torch.device) -> torch.Tensor:
    """Faces whose vertex indices depend only on topology, cached per device."""
    cache_key = key + (str(device),)
    out = _TOPO_CACHE.get(cache_key)
    if out is None:
        out = factory().to(device)
        _TOPO_CACHE[cache_key] = out
    return out


def _canonical_winding(verts: torch.Tensor, faces: torch.Tensor,
                       direction: torch.Tensor) -> torch.Tensor:
    """Flip each triangle whose normal does not point along ``direction``."""
    # The flip decision selects indices only, so evaluate it on detached
    # vertices: no autograd nodes and the same triangle choices.
    base = verts.detach()
    a = base[faces[:, 0]]
    b = base[faces[:, 1]]
    c = base[faces[:, 2]]
    normals = torch.cross(b - a, c - a, dim=1)
    flip = (normals @ direction.detach()) < 0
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

_BOX_SIGNS = ((-1.0, -1.0, -1.0), (1.0, -1.0, -1.0), (1.0, 1.0, -1.0),
              (-1.0, 1.0, -1.0), (-1.0, -1.0, 1.0), (1.0, -1.0, 1.0),
              (1.0, 1.0, 1.0), (-1.0, 1.0, 1.0))
_BOX_QUADS = [[0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4],
              [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]]


def _box_faces() -> torch.Tensor:
    return _faces(_BOX_QUADS)


def build_box(params: dict[str, Any], res: dict[str, Any] | None = None):
    ref = _ref_of(params["size"])
    half = _stack(params["size"], ref) / 2.0
    signs = torch.tensor(_BOX_SIGNS, dtype=ref[0], device=ref[1])
    verts = signs * half[None, :]
    return verts, _cached_faces(("box",), _box_faces, ref[1])


def build_box_batch(params_list: Sequence[dict[str, Any]],
                    res: dict[str, Any] | None = None):
    ref = _ref_of([p["size"] for p in params_list])
    half = torch.stack([_stack(p["size"], ref) / 2.0 for p in params_list])
    signs = torch.tensor(_BOX_SIGNS, dtype=ref[0], device=ref[1])
    verts = signs[None, :, :] * half[:, None, :]
    faces = _cached_faces(("box",), _box_faces, ref[1])
    return [(verts[i], faces) for i in range(verts.shape[0])]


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

def _cylinder_quads(segments: int):
    quads = []
    b0, t0 = 2, 2 + segments
    for k in range(segments):
        k2 = (k + 1) % segments
        quads.append([b0 + k, b0 + k2, t0 + k2, t0 + k])
        quads.append([0, b0 + k2, b0 + k])       # bottom, normal -z
        quads.append([1, t0 + k, t0 + k2])       # top, normal +z
    return _faces(quads)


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
    return verts, _cached_faces(("cylinder", segments),
                                lambda: _cylinder_quads(segments), ref[1])


def build_cylinder_batch(params_list: Sequence[dict[str, Any]],
                         res: dict[str, Any] | None = None):
    res = res or {}
    segments = int(res.get("cylinder_segments", 64))
    count = len(params_list)
    ref = _ref_of([(p["radius"], p["height"]) for p in params_list])
    radius = torch.stack([_as_scalar(p["radius"], ref) for p in params_list])
    half_h = torch.stack([_as_scalar(p["height"], ref) for p in params_list]) / 2.0
    zero = _as_scalar(0.0, ref)

    angles = torch.arange(segments, dtype=ref[0], device=ref[1]) * (2 * math.pi / segments)
    cos, sin = torch.cos(angles), torch.sin(angles)
    ones = torch.ones_like(cos)
    bot = torch.stack([radius[:, None] * cos[None, :],
                       radius[:, None] * sin[None, :],
                       -half_h[:, None] * ones[None, :]], dim=2)
    top = torch.stack([radius[:, None] * cos[None, :],
                       radius[:, None] * sin[None, :],
                       half_h[:, None] * ones[None, :]], dim=2)
    bottom_center = torch.stack([zero.expand(count), zero.expand(count),
                                 -half_h], dim=1)[:, None, :]
    top_center = torch.stack([zero.expand(count), zero.expand(count),
                              half_h], dim=1)[:, None, :]
    verts = torch.cat([bottom_center, top_center, bot, top], dim=1)
    faces = _cached_faces(("cylinder", segments),
                          lambda: _cylinder_quads(segments), ref[1])
    return [(verts[i], faces) for i in range(count)]


# --------------------------------------------------------------------------
# sphere
# --------------------------------------------------------------------------

def _sphere_quads(segments: int, rings: int):
    if rings < 2:
        raise ValueError("sphere needs at least 2 rings")
    r0 = 2
    quads = []
    for j in range(segments):                    # top cap
        j2 = (j + 1) % segments
        quads.append([0, r0 + j, r0 + j2])
    for i in range(rings - 2):                   # middle
        a = r0 + i * segments
        b = r0 + (i + 1) * segments
        for j in range(segments):
            j2 = (j + 1) % segments
            quads.append([a + j, b + j, b + j2, a + j2])
    last = r0 + (rings - 2) * segments
    for j in range(segments):                    # bottom cap
        j2 = (j + 1) % segments
        quads.append([1, last + j2, last + j])
    return _faces(quads)


def _sphere_directions(segments: int, rings: int, ref) -> torch.Tensor:
    """Unit directions of the ``(rings-1) x segments`` latitude rings."""
    phis = [math.pi * i / rings for i in range(1, rings)]
    thetas = [2 * math.pi * j / segments for j in range(segments)]
    sp = torch.tensor([math.sin(p) for p in phis], dtype=ref[0], device=ref[1])
    cp = torch.tensor([math.cos(p) for p in phis], dtype=ref[0], device=ref[1])
    ct = torch.tensor([math.cos(t) for t in thetas], dtype=ref[0], device=ref[1])
    st = torch.tensor([math.sin(t) for t in thetas], dtype=ref[0], device=ref[1])
    return torch.stack([sp[:, None] * ct[None, :],
                        sp[:, None] * st[None, :],
                        cp[:, None].expand(-1, segments)], dim=2)


def build_sphere(params: dict[str, Any], res: dict[str, Any] | None = None):
    res = res or {}
    segments = int(res.get("sphere_segments", 48))
    rings = int(res.get("sphere_rings", 24))
    if rings < 2:
        raise ValueError("sphere needs at least 2 rings")
    ref = _ref_of(params["radius"])
    radius = _as_scalar(params["radius"], ref)
    zero = _as_scalar(0.0, ref)

    directions = _sphere_directions(segments, rings, ref)
    body = radius * directions
    top = torch.stack([zero, zero, radius])
    bottom = torch.stack([zero, zero, -radius])
    verts = torch.cat([top[None], bottom[None], body.reshape(-1, 3)], dim=0)
    return verts, _cached_faces(("sphere", segments, rings),
                                lambda: _sphere_quads(segments, rings), ref[1])


def build_sphere_batch(params_list: Sequence[dict[str, Any]],
                       res: dict[str, Any] | None = None):
    res = res or {}
    segments = int(res.get("sphere_segments", 48))
    rings = int(res.get("sphere_rings", 24))
    if rings < 2:
        raise ValueError("sphere needs at least 2 rings")
    count = len(params_list)
    ref = _ref_of([p["radius"] for p in params_list])
    radius = torch.stack([_as_scalar(p["radius"], ref) for p in params_list])
    zero = _as_scalar(0.0, ref)

    directions = _sphere_directions(segments, rings, ref)
    body = radius[:, None, None, None] * directions[None]
    top = torch.stack([zero.expand(count), zero.expand(count), radius], dim=1)
    bottom = torch.stack([zero.expand(count), zero.expand(count), -radius], dim=1)
    verts = torch.cat([top[:, None], bottom[:, None],
                       body.reshape(count, -1, 3)], dim=1)
    faces = _cached_faces(("sphere", segments, rings),
                          lambda: _sphere_quads(segments, rings), ref[1])
    return [(verts[i], faces) for i in range(count)]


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

def _extrude_side_quads(counts: tuple[int, ...]) -> torch.Tensor:
    quads = []
    offset = 0
    n_total = sum(counts)
    for count in counts:
        for i in range(count):
            j = (i + 1) % count
            a, b = offset + i, offset + j
            # Rings are normalized (outer CCW, holes CW) so one winding order
            # gives outward normals for both.
            quads.append([a, b, n_total + b, n_total + a])
        offset += count
    return _faces(quads)


def build_extrude(params: dict[str, Any], res: dict[str, Any] | None = None):
    holes = params.get("holes")
    holes = [] if holes is None else list(holes)
    ref = _ref_of(params["profile"], holes, params["height"])
    height = _as_scalar(params["height"], ref)
    rings = [params["profile"], *holes]
    ring_t = [_coerce_points2(ring, ref) for ring in rings]
    counts = tuple(int(t.shape[0]) for t in ring_t)
    cap = bool(params.get("cap", True))

    # One host round-trip for all ring windings instead of one per ring.
    areas = torch.stack([_signed_area_tensor(t.detach()) for t in ring_t])
    positive = areas.gt(0).tolist()
    normalized = []
    for index, (pts, is_positive) in enumerate(zip(ring_t, positive)):
        # Outer counter-clockwise, holes clockwise (outward normals).
        if is_positive != (index == 0):
            pts = pts.flip(0)
        normalized.append(pts)
    ring_t = normalized

    n_total = sum(counts)
    xy = torch.cat(ring_t, dim=0)
    z0 = torch.zeros((n_total, 1), dtype=ref[0], device=ref[1])
    z1 = torch.ones((n_total, 1), dtype=ref[0], device=ref[1]) * height
    bottom = torch.cat([xy, z0], dim=1)
    top = torch.cat([xy, z1], dim=1)
    verts = torch.cat([bottom, top], dim=0)

    face_parts = [_cached_faces(("extrude_sides",) + counts,
                                lambda: _extrude_side_quads(counts), ref[1])]
    if cap:
        ident = (res or {}).get("topology_key")
        key = ("extrude_cap", counts, ident) if ident is not None else None
        if key is not None and key in _TOPO_CACHE:
            tri = _TOPO_CACHE[key]
        else:
            nominal = [t.detach().cpu().double().numpy() for t in ring_t]
            if key is None:
                key = ("extrude_cap", counts, _shape_key(nominal))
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

def _revolve_side_quads(offsets, axis_flags, segments: int, count: int,
                        closed: bool) -> torch.Tensor:
    quads: list[list[int]] = []
    n = len(offsets)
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
    return _faces(quads)


def build_revolve(params: dict[str, Any], res: dict[str, Any] | None = None):
    res = res or {}
    segments = int(res.get("revolve_segments", 64))
    profile = params["profile"]
    ref = _ref_of(profile, params.get("angle_deg", 360.0))
    angle_deg = params.get("angle_deg", 360.0)
    angle = _as_scalar(angle_deg, ref) * (math.pi / 180.0)
    closed = abs(float(_detach_np(angle_deg))) % 360.0 < 1e-9
    count = segments if closed else segments + 1
    prof = _coerce_points2(profile, ref)                    # (N, 2)
    n = int(prof.shape[0])
    rs, zs = prof[:, 0], prof[:, 1]
    zero = _as_scalar(0.0, ref)
    # one host round-trip for all axis radii
    axis_flags = (rs.detach().abs() < 1e-9).tolist()

    thetas = torch.arange(count, dtype=ref[0], device=ref[1]) * (angle / segments)
    cos, sin = torch.cos(thetas), torch.sin(thetas)
    ones = torch.ones_like(thetas)

    rings: list[torch.Tensor] = []
    for i in range(n):
        zt = zs[i]
        if axis_flags[i]:
            rings.append(torch.stack([zero, zero, zt])[None])
        else:
            rt = rs[i]
            # keep z differentiable
            rings.append(torch.stack([rt * cos, rt * sin, zt * ones], dim=1))
    verts = torch.cat(rings, dim=0)
    offsets = []
    off = 0
    for ring in rings:
        offsets.append(off)
        off += ring.shape[0]

    faces = _cached_faces(
        ("revolve_sides", n, segments, closed, tuple(axis_flags)),
        lambda: _revolve_side_quads(offsets, axis_flags, segments, count, closed),
        ref[1])

    if not closed:
        # Cap both open ends with the profile polygon in the (r, z) plane.
        ident = (res or {}).get("topology_key")
        key = ("revolve_cap", n, segments, ident) if ident is not None else None
        if key is not None and key in _TOPO_CACHE:
            tri = _TOPO_CACHE[key]
        else:
            prof_np = np.asarray([[_detach_np(r), _detach_np(z)]
                                  for r, z in zip(rs.tolist(), zs.tolist())],
                                 dtype=float)
            if key is None:
                key = ("revolve_cap", n, segments, _shape_key([prof_np]))
            tri = _cap_triangles([prof_np], key)
        tri = tri.to(verts.device)

        # Map (r, z) triangle indices to ring vertices at theta=0 / theta=end.
        def map_cap(theta_value: torch.Tensor) -> torch.Tensor:
            return torch.stack([rs * torch.cos(theta_value),
                                rs * torch.sin(theta_value), zs], dim=1)

        theta0 = _as_scalar(0.0, ref)
        theta1 = angle
        v0 = map_cap(theta0)
        v1 = map_cap(theta1)
        verts = torch.cat([verts, v0, v1], dim=0)
        base = verts.shape[0] - 2 * n
        f0 = tri + base
        f1 = tri + base + n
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

def _loft_side_quads(n: int, sections: int) -> torch.Tensor:
    quads = []
    for r in range(sections - 1):
        a, b = r * n, (r + 1) * n
        for i in range(n):
            j = (i + 1) % n
            quads.append([a + i, a + j, b + j, b + i])
    return _faces(quads)


def build_loft(params: dict[str, Any], res: dict[str, Any] | None = None):
    profiles = list(params["profiles"])
    zs = params.get("z_positions")
    ref = _ref_of(profiles, zs if zs is not None else [])
    sections = [_coerce_points2(sec, ref) for sec in profiles]
    if not sections:
        raise ValueError("loft: at least one section is required")
    counts = {int(sec.shape[0]) for sec in sections}
    if len(counts) != 1:
        raise ValueError("loft: all sections need the same vertex count")
    n = counts.pop()

    # All sections share one winding; reversing only some of them would twist
    # the ring correspondence, so mixed windings are rejected and clockwise
    # sections are reversed together.  Areas are computed for every section at
    # once (one host round-trip).
    areas = _signed_area_tensor(torch.stack([s.detach() for s in sections], dim=0))
    signs = areas.ge(0).tolist()
    if len(set(signs)) > 1:
        raise ValueError(
            "loft: all sections must use the same winding direction; reverse "
            "the clockwise sections instead of mixing orientations")
    if not signs[0]:
        sections = [sec.flip(0) for sec in sections]
    xy = torch.stack(sections, dim=0)                       # (S, n, 2)

    zs = params.get("z_positions")
    if zs is None:
        zs = [float(i) / max(1, len(sections) - 1) for i in range(len(sections))]
    if isinstance(zs, torch.Tensor) and zs.dim() == 1:
        zt = _to_ref(zs, ref)
    else:
        zt = _stack(list(zs), ref)
    zcol = zt.reshape(-1, 1, 1).expand(-1, n, 1)
    verts = torch.cat([xy, zcol], dim=2).reshape(-1, 3)

    faces = _cached_faces(("loft_sides", n, len(sections)),
                          lambda: _loft_side_quads(n, len(sections)), ref[1])

    # caps; each end uses its own nominal section for triangulation.  With a
    # fixed topology key the triangulation is cached, so the per-point
    # device->host conversion of the sections is skipped after the first run.
    ident = (res or {}).get("topology_key")
    key = ("loft_cap", n, len(sections))
    bot_key = key + (0, ident)
    top_key = key + (1, ident)
    top_base = (len(sections) - 1) * n
    if ident is not None and bot_key in _TOPO_CACHE and top_key in _TOPO_CACHE:
        bottom_faces = _TOPO_CACHE[bot_key].to(verts.device)
        top_faces = _TOPO_CACHE[top_key].to(verts.device) + top_base
    else:
        nominal = [sec.detach().cpu().double().numpy() for sec in sections]
        if ident is None:
            bot_key = key + (0, _shape_key(nominal[:1]))
            top_key = key + (1, _shape_key(nominal[-1:]))
        bottom_faces = _cap_triangles(nominal[:1], bot_key).to(verts.device)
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

def _tube_side_quads(n: int, segments: int, closed: bool) -> torch.Tensor:
    pairs = [(i, i + 1) for i in range(n - 1)]
    if closed:
        pairs.append((n - 1, 0))
    quads = []
    for a, b in pairs:
        a0, b0 = a * segments, b * segments
        for k in range(segments):
            k2 = (k + 1) % segments
            quads.append([a0 + k, a0 + k2, b0 + k2, b0 + k])
    return _faces(quads)


def _tube_cap_quads(n: int, segments: int):
    start_id, end_id = n * segments, n * segments + 1
    start, end = [], []
    end_base = (n - 1) * segments
    for k in range(segments):
        k2 = (k + 1) % segments
        start.append([start_id, k2, k])
        end.append([end_id, end_base + k, end_base + k2])
    return _faces(start), _faces(end)


def build_tube(params: dict[str, Any], res: dict[str, Any] | None = None):
    path = params["path"]
    segments = int(params.get("segments", 24))
    closed = bool(params.get("closed", False))
    ref = _ref_of(path, params["radius"])
    pts = _coerce_points3(path, ref)
    radius = _as_scalar(params["radius"], ref)
    n = pts.shape[0]
    if n < 2:
        raise ValueError("tube.path needs at least 2 points")
    if segments < 3:
        raise ValueError("tube.segments must be >= 3")

    def norm(v: torch.Tensor, eps: float = 1e-12) -> torch.Tensor:
        return v / torch.linalg.vector_norm(v, dim=-1, keepdim=True).clamp_min(eps)

    # tangents (batched; open paths clamp the endpoints)
    if closed:
        prev, nxt = torch.roll(pts, 1, 0), torch.roll(pts, -1, 0)
    else:
        idx_prev = torch.arange(n, device=pts.device).clamp_min(1) - 1
        idx_next = torch.arange(n, device=pts.device).clamp_max(n - 2) + 1
        prev, nxt = pts[idx_prev], pts[idx_next]
    tangents_t = norm(nxt - prev)

    # initial frame uses a nominal, value-independent reference choice
    nominal_path = pts.detach().cpu().double().numpy()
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
    normals_t = torch.stack(normals)
    binormals = norm(torch.cross(tangents_t, normals_t, dim=1))

    thetas = torch.arange(segments, dtype=ref[0], device=ref[1]) * (2 * math.pi / segments)
    ring = (pts[:, None, :]
            + radius * (torch.cos(thetas)[None, :, None] * normals_t[:, None, :]
                        + torch.sin(thetas)[None, :, None] * binormals[:, None, :]))
    verts = ring.reshape(-1, 3)
    faces = _cached_faces(("tube_sides", n, segments, closed),
                          lambda: _tube_side_quads(n, segments, closed), ref[1])
    if not closed:
        # end caps as fans around the path endpoints
        start_center, end_center = pts[0], pts[-1]
        vc = torch.stack([start_center, end_center])
        verts = torch.cat([verts, vc], dim=0)
        start_faces = _cached_faces(
            ("tube_cap_start", n, segments),
            lambda: _tube_cap_quads(n, segments)[0], ref[1])
        end_faces = _cached_faces(
            ("tube_cap_end", n, segments),
            lambda: _tube_cap_quads(n, segments)[1], ref[1])
        start_faces = _canonical_winding(verts, start_faces, -tangents_t[0])
        end_faces = _canonical_winding(verts, end_faces, tangents_t[-1])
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

#: Primitives with a cross-entity batched builder ``(params_list, res)``.
BATCHERS = {
    "box": build_box_batch,
    "cylinder": build_cylinder_batch,
    "sphere": build_sphere_batch,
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


def build_primitives(primitive: str, params_list: Sequence[dict[str, Any]],
                     res: dict[str, Any] | None = None):
    """Build the same primitive for several entities in one batched pass.

    Returns ``[(verts, faces), ...]`` in the input order.  Primitives without a
    batched builder fall back to one call each, so callers can group freely.
    """
    if not params_list:
        return []
    batcher = BATCHERS.get(primitive)
    if batcher is None:
        return [build_primitive(primitive, params, res) for params in params_list]
    return batcher(params_list, res)
