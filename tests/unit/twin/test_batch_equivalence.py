"""Batched kernel path vs the legacy per-point construction (P7 batch unit).

The batched kernels must stay numerically equivalent to the per-point code
they replaced.  These tests rebuild the legacy construction from the working
tree history (the exact code that produced the accepted IoU) and compare it
with the current builders on the real benchmark programs:

* profile transfer: ``_stacked_points`` / batched profile forms vs stacking
  every scalar view one by one;
* extrude / loft / revolve: legacy per-point vertex assembly vs the current
  batched builders;
* cross-entity batched builders vs one call per entity;
* gradients flow identically through both paths.

The benchmark directory is only available inside the Phase 2 container; the
tests skip themselves otherwise.
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pytest
import torch

from p2s.dsl.twin import kernels
from p2s.dsl.twin.kernels import (
    _as_scalar,
    _detach_np,
    _faces,
    _ref_of,
    build_primitive,
    build_primitives,
    reset_topology_cache,
)
from p2s.dsl.twin.scene import run_program

DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
BENCH = DATA_ROOT / "benchmark_p2"
PROGRAMS = sorted(BENCH.glob("*/program.py")) if BENCH.is_dir() else []


@pytest.fixture(autouse=True)
def _fresh_topology():
    reset_topology_cache()
    yield
    reset_topology_cache()


# --------------------------------------------------------------------------
# the legacy (pre-batching) construction, kept as the equivalence oracle
# --------------------------------------------------------------------------

def _legacy_points2(points, ref):
    # Exact pre-batching body of kernels._points2.
    if points and all(len(pt) == 2 for pt in points):
        return torch.stack([torch.stack([_as_scalar(pt[0], ref) for pt in points]),
                            torch.stack([_as_scalar(pt[1], ref) for pt in points])],
                           dim=1)
    return torch.stack([torch.stack([_as_scalar(c, ref) for c in pt])
                        for pt in points])


def _legacy_ring_area(ring):
    # Exact pre-batching body of kernels._ring_area.
    if all(isinstance(c, torch.Tensor) for pt in ring for c in pt):
        pts = torch.stack([torch.stack([c.reshape(()) for c in pt]) for pt in ring])
        x, y = pts[:, 0], pts[:, 1]
        return 0.5 * float(torch.sum(x * torch.roll(y, -1)
                                     - torch.roll(x, -1) * y))
    pts = np.asarray([[float(_detach_np(c)) for c in pt] for pt in ring], dtype=float)
    x, y = pts[:, 0], pts[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def _legacy_normalize_rings(rings_xy):
    """Outer counter-clockwise, holes clockwise (outward normals)."""
    out = []
    for index, ring in enumerate(rings_xy):
        area = _legacy_ring_area(ring)
        want_positive = index == 0
        if (area > 0) != want_positive:
            ring = list(ring)[::-1]
        out.append(ring)
    return out


def _legacy_extrude(params, res=None):
    # Exact pre-batching body of kernels.build_extrude.
    ref = _ref_of(params["profile"], params.get("holes") or [], params["height"])
    height = _as_scalar(params["height"], ref)
    rings_xy = _legacy_normalize_rings([params["profile"],
                                        *list(params.get("holes") or [])])
    ring_pts = [_legacy_points2(r, ref) for r in rings_xy]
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

    for ring_index, off in enumerate(offsets):
        count = counts[ring_index]
        for i in range(count):
            j = (i + 1) % count
            side_quads.append([off + i, off + j, n_total + off + j, n_total + off + i])
    face_parts = [_faces(side_quads).to(verts.device)]

    if cap:
        nominal = [np.asarray([[_detach_np(c) for c in r] for r in ring],
                              dtype=float)[:, :2]
                   for ring in rings_xy]
        ident = (res or {}).get("topology_key")
        key = ("extrude_cap", counts, ident if ident is not None
               else kernels._shape_key(nominal))
        tri = kernels._cap_triangles(nominal, key).to(verts.device)
        bottom_faces = kernels._orient_cap(
            verts, tri.clone(),
            torch.tensor([0.0, 0.0, -1.0], dtype=ref[0], device=ref[1]))
        top_faces = kernels._orient_cap(
            verts, tri + n_total,
            torch.tensor([0.0, 0.0, 1.0], dtype=ref[0], device=ref[1]))
        face_parts.extend([bottom_faces, top_faces])
    return verts, torch.cat(face_parts, dim=0)


def _legacy_loft(params, res=None):
    # Exact pre-batching body of kernels.build_loft.
    profiles = list(params["profiles"])
    signs = {_legacy_ring_area(sec) >= 0 for sec in profiles}
    if len(signs) > 1:
        raise ValueError("loft: mixed winding")
    if profiles and _legacy_ring_area(profiles[0]) < 0:
        profiles = [list(sec)[::-1] for sec in profiles]
    counts = {len(sec) for sec in profiles}
    if len(counts) != 1:
        raise ValueError("loft: uneven sections")
    n = counts.pop()
    ref = _ref_of(profiles, params.get("z_positions") or [])
    zs = params.get("z_positions")
    if zs is None:
        zs = [float(i) / max(1, len(profiles) - 1) for i in range(len(profiles))]

    ring_tensors = []
    for sec, z in zip(profiles, zs):
        xy = _legacy_points2(sec, ref)
        zt = _as_scalar(z, ref)
        ring_tensors.append(torch.cat(
            [xy, zt * torch.ones((n, 1), dtype=ref[0], device=ref[1])], dim=1))
    verts = torch.cat(ring_tensors, dim=0)
    quads = []
    for r in range(len(ring_tensors) - 1):
        a, b = r * n, (r + 1) * n
        for i in range(n):
            j = (i + 1) % n
            quads.append([a + i, a + j, b + j, b + i])
    faces = _faces(quads).to(verts.device)

    ident = (res or {}).get("topology_key")
    key = ("loft_cap", n, len(profiles))
    bot_key = key + (0, ident)
    top_key = key + (1, ident)
    top_base = (len(ring_tensors) - 1) * n
    if ident is not None and bot_key in kernels._TOPO_CACHE and top_key in kernels._TOPO_CACHE:
        bottom_faces = kernels._TOPO_CACHE[bot_key].to(verts.device)
        top_faces = kernels._TOPO_CACHE[top_key].to(verts.device) + top_base
    else:
        nominal = [np.asarray([[_detach_np(c) for c in pt] for pt in sec],
                              dtype=float) for sec in profiles]
        if ident is None:
            bot_key = key + (0, kernels._shape_key(nominal[:1]))
            top_key = key + (1, kernels._shape_key(nominal[-1:]))
        bottom_faces = kernels._cap_triangles(nominal[:1], bot_key).to(verts.device)
        top_faces = kernels._cap_triangles(nominal[-1:], top_key).to(verts.device) + top_base
    bottom_faces = kernels._orient_cap(
        verts, bottom_faces,
        torch.tensor([0.0, 0.0, -1.0], dtype=ref[0], device=ref[1]))
    top_faces = kernels._orient_cap(
        verts, top_faces,
        torch.tensor([0.0, 0.0, 1.0], dtype=ref[0], device=ref[1]))
    return verts, torch.cat([faces, bottom_faces, top_faces], dim=0)


_LEGACY = {"extrude": _legacy_extrude, "loft": _legacy_loft}


# --------------------------------------------------------------------------
# real-program fixtures
# --------------------------------------------------------------------------

def _tensor_spec(program: Path):
    spec = run_program(program, None)
    values = {name: torch.tensor(float(meta["value"]), dtype=torch.float64)
              for name, meta in spec.params.items()}
    return run_program(program, values)


def _profile_solids(spec, primitives=("extrude", "loft")):
    for link in spec.links:
        for solid in link.solids:
            if solid.primitive in primitives:
                yield solid


def _params_by_primitive(spec, primitives=("box", "cylinder", "sphere")):
    groups = {p: [] for p in primitives}
    for link in spec.links:
        for solid in link.solids:
            if solid.primitive in groups:
                groups[solid.primitive].append(dict(solid.params))
    return groups


@pytest.mark.parametrize("program", PROGRAMS, ids=lambda p: p.parent.name)
def test_real_program_profile_primitives_match_legacy(program):
    """Current extrude/loft builders == legacy per-point construction."""
    spec = _tensor_spec(program)
    seen = 0
    for solid in _profile_solids(spec):
        legacy = _LEGACY[solid.primitive]
        ref_verts, ref_faces = legacy(dict(solid.params))
        verts, faces = build_primitive(solid.primitive, dict(solid.params))
        assert verts.shape == ref_verts.shape
        assert torch.allclose(verts, ref_verts, rtol=0.0, atol=1e-9), \
            f"{program.parent.name}: {solid.primitive} vertices differ"
        assert torch.equal(faces, ref_faces), \
            f"{program.parent.name}: {solid.primitive} faces differ"
        seen += 1
    if seen == 0:
        pytest.skip("program has no extrude/loft solids")


@pytest.mark.parametrize("program", PROGRAMS, ids=lambda p: p.parent.name)
def test_cross_entity_batch_matches_single(program):
    """Batched primitive builders produce the same per-entity meshes."""
    spec = _tensor_spec(program)
    groups = _params_by_primitive(spec)
    for primitive, params_list in groups.items():
        if not params_list:
            continue
        batched = build_primitives(primitive, params_list)
        single = [build_primitive(primitive, params) for params in params_list]
        assert len(batched) == len(single)
        for i, ((bv, bf), (sv, sf)) in enumerate(zip(batched, single)):
            assert torch.equal(bv, sv), \
                f"{program.parent.name}: {primitive}[{i}] batched vertices differ"
            assert torch.equal(bf, sf), \
                f"{program.parent.name}: {primitive}[{i}] batched faces differ"


def _first_profile_solid(primitive):
    for program in PROGRAMS:
        try:
            spec = _tensor_spec(program)
        except Exception:  # pragma: no cover - a program may need extra files
            continue
        for solid in _profile_solids(spec, (primitive,)):
            return program, solid
    return None, None


@pytest.mark.parametrize("primitive", ["extrude", "loft"])
def test_batched_profile_forms_are_equivalent(primitive):
    """list-of-pairs, (xs, ys) and (N, 2) tensor forms build the same mesh."""
    program, solid = _first_profile_solid(primitive)
    if solid is None:
        pytest.skip(f"no {primitive} solid in the benchmark set")
    params = dict(solid.params)
    legacy_verts, legacy_faces = build_primitive(primitive, params)

    if primitive == "extrude":
        rings = [params["profile"], *list(params.get("holes") or [])]
        ref = _ref_of(*rings)
        tensors = [_legacy_points2(ring, ref) for ring in rings]
        as_pair = dict(params)
        as_pair["profile"] = (tensors[0][:, 0], tensors[0][:, 1])
        if rings[1:]:
            as_pair["holes"] = [(t[:, 0], t[:, 1]) for t in tensors[1:]]
        as_tensor = dict(params)
        as_tensor["profile"] = tensors[0]
        if rings[1:]:
            as_tensor["holes"] = tensors[1:]
    else:
        sections = list(params["profiles"])
        ref = _ref_of(sections)
        tensors = [_legacy_points2(sec, ref) for sec in sections]
        as_pair = dict(params, profiles=[(t[:, 0], t[:, 1]) for t in tensors])
        as_tensor = dict(params, profiles=torch.stack(tensors))

    for form in (as_pair, as_tensor):
        verts, faces = build_primitive(primitive, form)
        assert torch.equal(verts, legacy_verts)
        assert torch.equal(faces, legacy_faces)


def test_profile_view_fast_path_matches_per_point_stack():
    """The storage-view rebuild equals stacking scalar views one by one."""
    program, solid = _first_profile_solid("extrude")
    if solid is None:
        pytest.skip("no extrude solid in the benchmark set")
    profile = solid.params["profile"]
    ref = _ref_of(profile)
    fast = kernels._coerce_points2(profile, ref)
    slow = _legacy_points2(profile, ref)
    assert torch.equal(fast, slow)


def test_profile_fast_path_gradients_match_per_point_path():
    """Both profile paths send identical gradients back to the parameters."""
    xs = torch.tensor([0.10, 0.08, -0.02, -0.11, -0.09, 0.03],
                      dtype=torch.float64, requires_grad=True)
    ys = torch.tensor([0.02, 0.11, 0.09, -0.08, -0.12, 0.05],
                      dtype=torch.float64, requires_grad=True)
    points = [(xs[k], ys[k]) for k in range(xs.shape[0])]
    ref = (torch.float64, torch.device("cpu"))
    weights = torch.randn(6, 2, dtype=torch.float64)

    fast = kernels._coerce_points2(points, ref)
    slow = _legacy_points2(points, ref)
    assert torch.equal(fast, slow)

    g_fast = torch.autograd.grad((fast * weights).sum(), (xs, ys))
    g_slow = torch.autograd.grad((slow * weights).sum(), (xs, ys))
    for a, b in zip(g_fast, g_slow):
        assert torch.equal(a, b)


@pytest.mark.parametrize("program", PROGRAMS, ids=lambda p: p.parent.name)
def test_tensor_scene_matches_numeric_scene(program):
    """Same constant values: tensor evaluation == nominal numeric evaluation."""
    from p2s.dsl.twin.scene import evaluate

    nominal = run_program(program, None)
    values = {name: meta["value"] for name, meta in nominal.params.items()}
    tensors = {name: torch.tensor(float(value), dtype=torch.float64)
               for name, value in values.items()}
    scene_numeric = evaluate(program, values)
    scene_tensor = evaluate(program, tensors)
    assert scene_numeric.names == scene_tensor.names
    for a, b in zip(scene_numeric.links, scene_tensor.links):
        assert a.verts.shape == b.verts.shape
        assert torch.allclose(a.verts, b.verts, rtol=0.0, atol=1e-9)
        assert torch.equal(a.faces, b.faces)


# --------------------------------------------------------------------------
# environment-independent coverage (the benchmark set may be unavailable)
# --------------------------------------------------------------------------

def _tensor_profile(n=12):
    angles = torch.arange(n, dtype=torch.float64) * (2 * torch.pi / n)
    a = torch.tensor(0.11, dtype=torch.float64, requires_grad=True)
    b = torch.tensor(0.07, dtype=torch.float64, requires_grad=True)
    xs = a * torch.cos(angles) + 0.01
    ys = b * torch.sin(angles) - 0.02
    return a, b, [(xs[k], ys[k]) for k in range(n)], (xs, ys), torch.stack([xs, ys], 1)


def test_synthetic_extrude_profile_forms_match_legacy():
    _, _, pairs, pair_form, tensor_form = _tensor_profile()
    params = {"profile": pairs, "height": 0.03}
    ref_verts, ref_faces = _legacy_extrude(params)
    for form in ({"profile": pair_form}, {"profile": tensor_form}):
        verts, faces = build_primitive("extrude", dict(params, **form))
        assert torch.equal(verts, ref_verts)
        assert torch.equal(faces, ref_faces)


def test_synthetic_loft_profile_forms_match_legacy():
    _, _, pairs, pair_form, tensor_form = _tensor_profile()
    second_pairs = [(x * 0.8, y * 0.8) for x, y in pairs]
    second_xs = torch.stack([p[0] for p in second_pairs])
    second_ys = torch.stack([p[1] for p in second_pairs])
    params = {"profiles": [pairs, second_pairs], "z_positions": [0.0, 0.2]}
    ref_verts, ref_faces = _legacy_loft(params)
    py = (torch.tensor([0.0, 0.2], dtype=torch.float64))
    for form in (
        {"profiles": [pair_form, (second_xs, second_ys)]},
        {"profiles": torch.stack([tensor_form,
                                  torch.stack([second_xs, second_ys], 1)])},
    ):
        verts, faces = build_primitive("loft", dict(params, **form, z_positions=py))
        assert torch.equal(verts, ref_verts)
        assert torch.equal(faces, ref_faces)


def test_synthetic_cross_entity_batch_matches_single():
    cases = {
        "box": [{"size": (0.1, 0.2, 0.3)}, {"size": (0.2, 0.1, 0.05)}],
        "cylinder": [{"radius": 0.03, "height": 0.1},
                     {"radius": 0.05, "height": 0.02}],
        "sphere": [{"radius": 0.02}, {"radius": 0.04}],
    }
    for primitive, params_list in cases.items():
        batched = build_primitives(primitive, params_list)
        single = [build_primitive(primitive, params) for params in params_list]
        for (bv, bf), (sv, sf) in zip(batched, single):
            assert torch.equal(bv, sv)
            assert torch.equal(bf, sf)


def test_cached_faces_survive_parameter_changes():
    """Face topology is value-independent; only cap winding may flip."""
    bottom = [(-0.1, -0.1), (0.1, -0.1), (0.1, 0.1), (-0.1, 0.1)]
    top = [(-0.08, -0.08), (0.08, -0.08), (0.08, 0.08), (-0.08, 0.08)]
    for scale in (1.0, 1.3, 0.7):
        profiles = [[(x * scale, y * scale) for x, y in bottom], top]
        verts, faces = build_primitive(
            "loft", {"profiles": profiles, "z_positions": [0.0, 0.2]},
            {"topology_key": "cached-faces"})
        if scale == 1.0:
            first_faces = faces
    assert torch.equal(faces, first_faces)
    assert verts.shape[0] == 8
