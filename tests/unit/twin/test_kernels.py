"""P1 kernel tests: finite-difference gradients and mesh closure (B2)."""

from __future__ import annotations

import math

import numpy as np
import pytest
import torch
import trimesh

from p2s.dsl.twin.kernels import (
    build_primitive,
    reset_topology_cache,
)
from p2s.physics_export.mesh_integrity import inspect


def _check_fd(builder, make_params, x0, res=None, eps=1e-5, rtol=1e-3):
    """Compare autograd and central differences of a weighted vertex sum."""
    torch.manual_seed(0)
    x = torch.tensor(float(x0), dtype=torch.float64, requires_grad=True)
    verts, _ = builder(make_params(x), res)
    weights = torch.randn(verts.shape, dtype=torch.float64)
    (verts * weights).sum().backward()
    analytic = float(x.grad)
    vp, _ = builder(make_params(torch.tensor(float(x0) + eps, dtype=torch.float64)), res)
    vm, _ = builder(make_params(torch.tensor(float(x0) - eps, dtype=torch.float64)), res)
    numeric = (float((vp * weights).sum()) - float((vm * weights).sum())) / (2 * eps)
    rel = abs(analytic - numeric) / max(1.0, abs(analytic), abs(numeric))
    assert rel < rtol, f"analytic={analytic} numeric={numeric} rel={rel}"


def _closed(verts, faces) -> None:
    mesh = trimesh.Trimesh(vertices=verts.detach().cpu().numpy(),
                           faces=faces.detach().cpu().numpy(), process=False)
    report = inspect(mesh)
    assert report.closed, report.to_dict()
    assert report.boundary_edges == 0, report.to_dict()
    assert report.volume > 0, report.to_dict()


@pytest.fixture(autouse=True)
def _fresh_topology():
    reset_topology_cache()
    yield
    reset_topology_cache()


def test_box_gradient_and_closure():
    build = build_primitive("box")
    _check_fd(build, lambda t: {"size": (t, 0.3, 0.2)}, 0.4)
    verts, faces = build({"size": (0.4, 0.3, 0.2)})
    _closed(verts, faces)


def test_rounded_box_gradient_and_closure():
    build = build_primitive("rounded_box")
    res = {"topology_key": "rb"}
    _check_fd(build, lambda t: {"size": (0.4, 0.3, 0.2), "radius": t}, 0.03, res)
    verts, faces = build({"size": (0.4, 0.3, 0.2), "radius": 0.03}, res)
    _closed(verts, faces)


def test_cylinder_gradient_and_closure():
    build = build_primitive("cylinder")
    _check_fd(build, lambda t: {"radius": t, "height": 0.3}, 0.1)
    verts, faces = build({"radius": 0.1, "height": 0.3})
    _closed(verts, faces)


def test_sphere_gradient_and_closure():
    build = build_primitive("sphere")
    _check_fd(build, lambda t: {"radius": t}, 0.15)
    verts, faces = build({"radius": 0.15})
    _closed(verts, faces)


def test_extrude_gradient_and_closure():
    build = build_primitive("extrude")
    outer = [(-0.1, -0.1), (0.1, -0.1), (0.1, 0.1), (-0.1, 0.1)]
    hole = [(-0.03, -0.03), (0.03, -0.03), (0.03, 0.03), (-0.03, 0.03)]
    res = {"topology_key": "extrude"}

    def make(t):
        prof = [(-0.1, -0.1), (t, -0.1), (0.1, 0.1), (-0.1, 0.1)]
        return {"profile": prof, "holes": [hole], "height": 0.01}

    _check_fd(build, make, 0.1, res)
    verts, faces = build({"profile": outer, "holes": [hole], "height": 0.01}, res)
    _closed(verts, faces)


def test_revolve_gradient_and_closure():
    build = build_primitive("revolve")
    profile = [(0.02, 0.0), (0.08, 0.0), (0.10, 0.06), (0.10, 0.10),
               (0.09, 0.10), (0.09, 0.06), (0.07, 0.01), (0.02, 0.01)]
    res = {"topology_key": "revolve"}

    def make(t):
        prof = list(profile)
        prof[2] = (t, 0.06)
        return {"profile": prof}

    _check_fd(build, make, 0.10, res)
    verts, faces = build({"profile": profile}, res)
    _closed(verts, faces)


def test_loft_gradient_and_closure():
    build = build_primitive("loft")
    res = {"topology_key": "loft"}

    def make(t):
        bottom = [(-0.1, -0.1), (0.1, -0.1), (0.1, 0.1), (-0.1, 0.1)]
        top = [(-t, -0.08), (t, -0.08), (t, 0.08), (-t, 0.08)]
        return {"profiles": [bottom, top], "z_positions": [0.0, 0.2]}

    _check_fd(build, make, 0.08, res)
    verts, faces = build(make(0.08), res)
    _closed(verts, faces)


def test_tube_gradient_and_closure():
    build = build_primitive("tube")
    res = {"topology_key": "tube"}
    path = [(0.0, 0.0, 0.0), (0.0, 0.1, 0.05), (0.1, 0.1, 0.1)]

    def make(t):
        return {"path": path, "radius": t, "segments": 16}

    _check_fd(build, make, 0.02, res)
    verts, faces = build(make(0.02), res)
    _closed(verts, faces)


def test_mesh_file_is_fixed_and_closed(tmp_path):
    source = trimesh.creation.box(extents=(0.2, 0.1, 0.05))
    path = tmp_path / "box.obj"
    source.export(path)
    build = build_primitive("mesh_file")
    verts, faces = build({"path": str(path)})
    assert not verts.requires_grad
    _closed(verts, faces)


def test_gradients_are_finite_for_all_scalar_params():
    """Every primitive must produce a finite gradient for every scalar."""
    reset_topology_cache()
    cases = [
        ("box", {"size": (0.4, 0.3, 0.2)}, ["size"]),
        ("cylinder", {"radius": 0.1, "height": 0.3}, ["radius", "height"]),
        ("sphere", {"radius": 0.15}, ["radius"]),
        ("rounded_box", {"size": (0.4, 0.3, 0.2), "radius": 0.03}, ["radius"]),
    ]
    for primitive, params, keys in cases:
        tensors = {k: torch.tensor(v, dtype=torch.float64, requires_grad=True)
                   for k, v in params.items()}
        verts, _ = build_primitive(primitive)(tensors, {"topology_key": primitive})
        torch.manual_seed(0)
        (verts * torch.randn_like(verts)).sum().backward()
        for key in keys:
            assert torch.isfinite(tensors[key].grad).all()
            assert tensors[key].grad.abs().sum() > 0


def test_extrude_clockwise_outline_is_closed():
    """A clockwise outer contour must still produce a closed, outward mesh."""
    build = build_primitive("extrude")
    ccw = [(-0.1, -0.1), (0.1, -0.1), (0.1, 0.1), (-0.1, 0.1)]
    verts, faces = build({"profile": ccw[::-1], "height": 0.01})
    _closed(verts, faces)


def test_extrude_clockwise_outline_with_hole_is_closed():
    build = build_primitive("extrude")
    outer = [(-0.1, -0.1), (0.1, -0.1), (0.1, 0.1), (-0.1, 0.1)][::-1]
    hole = [(-0.03, -0.03), (0.03, -0.03), (0.03, 0.03), (-0.03, 0.03)]
    verts, faces = build({"profile": outer, "holes": [hole], "height": 0.01})
    _closed(verts, faces)


def test_extrude_curved_hole_is_closed():
    """Curved outlines with a curved hole must triangulate without gaps."""
    build = build_primitive("extrude")
    outer = [(0.1 * math.cos(2 * math.pi * i / 24),
              0.1 * math.sin(2 * math.pi * i / 24)) for i in range(24)]
    hole = [(0.03 * math.cos(2 * math.pi * i / 16),
             0.03 * math.sin(2 * math.pi * i / 16)) for i in range(16)]
    verts, faces = build({"profile": outer, "holes": [hole], "height": 0.01})
    _closed(verts, faces)


def test_loft_clockwise_section_is_closed():
    build = build_primitive("loft")
    bottom = [(-0.1, -0.1), (0.1, -0.1), (0.1, 0.1), (-0.1, 0.1)][::-1]
    top = [(-0.08, -0.08), (0.08, -0.08), (0.08, 0.08), (-0.08, 0.08)][::-1]
    verts, faces = build({"profiles": [bottom, top], "z_positions": [0.0, 0.2]})
    _closed(verts, faces)


def test_loft_mixed_winding_is_rejected():
    build = build_primitive("loft")
    bottom = [(-0.1, -0.1), (0.1, -0.1), (0.1, 0.1), (-0.1, 0.1)]
    top = [(-0.08, -0.08), (0.08, -0.08), (0.08, 0.08), (-0.08, 0.08)][::-1]
    with pytest.raises(ValueError, match="same winding"):
        build({"profiles": [bottom, top], "z_positions": [0.0, 0.2]})
