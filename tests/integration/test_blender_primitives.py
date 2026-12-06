"""T4 integration: every DSL primitive builds a closed mesh with the right bbox.

Requires the p2s-blender:4.2.9 image. Run explicitly:

    mamba run -n p2s pytest -q tests/integration/test_blender_primitives.py
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import numpy as np
import pytest
import trimesh

from p2s.blender_worker.client import BlenderError, build
from p2s.physics_export.mesh_integrity import inspect, load_mesh


def _program(tmp_path: Path, name: str, body: str) -> Path:
    path = tmp_path / f"{name}.py"
    path.write_text("from p2s.dsl import Program\n\n" + textwrap.dedent(body),
                    encoding="utf-8")
    return path


CASES = {
    "box": ("""
        p = Program("t_box")
        p.link("l").box(size=(0.2, 0.3, 0.4))
        p.build()
    """, (0.2, 0.3, 0.4)),
    "rounded_box": ("""
        p = Program("t_rounded")
        p.link("l").rounded_box(size=(0.2, 0.3, 0.4), radius=0.02)
        p.build()
    """, (0.2, 0.3, 0.4)),
    "cylinder": ("""
        p = Program("t_cyl")
        p.link("l").cylinder(radius=0.05, height=0.2)
        p.build()
    """, (0.1, 0.1, 0.2)),
    "sphere": ("""
        p = Program("t_sphere")
        p.link("l").sphere(radius=0.05)
        p.build()
    """, (0.1, 0.1, 0.1)),
    "extrude": ("""
        p = Program("t_extrude")
        p.link("l").extrude(
            profile=[[-0.1, -0.1], [0.1, -0.1], [0.1, 0.1], [-0.1, 0.1]],
            height=0.1)
        p.build()
    """, (0.2, 0.2, 0.1)),
    "revolve": ("""
        p = Program("t_revolve")
        p.link("l").revolve(profile=[
            (0.02, 0.0), (0.08, 0.0), (0.10, 0.06), (0.10, 0.10),
            (0.09, 0.10), (0.09, 0.06), (0.07, 0.01), (0.02, 0.01)])
        p.build()
    """, (0.2, 0.2, 0.1)),
    "loft": ("""
        p = Program("t_loft")
        p.link("l").loft(
            profiles=[[[-0.1, -0.1], [0.1, -0.1], [0.1, 0.1], [-0.1, 0.1]],
                      [[-0.05, -0.05], [0.05, -0.05], [0.05, 0.05], [-0.05, 0.05]]],
            z_positions=[0.0, 0.1])
        p.build()
    """, (0.2, 0.2, 0.1)),
    "tube": ("""
        p = Program("t_tube")
        p.link("l").tube(path=[[0, 0, 0], [0, 0, 0.2]], radius=0.02)
        p.build()
    """, (0.04, 0.04, 0.2)),
}


@pytest.mark.parametrize("name", sorted(CASES))
def test_primitive_mesh(tmp_path: Path, name: str) -> None:
    body, expected = CASES[name]
    program = _program(tmp_path, f"t_{name}", body)
    out = tmp_path / "out"
    try:
        result = build(program, out, timeout=120)
    except BlenderError as exc:
        pytest.fail(f"Blender failed for {name}: {exc}\n{exc.log[-2000:]}")
    obj = out / "meshes" / "visual" / "l.obj"
    assert obj.exists()
    mesh = load_mesh(obj)
    report = inspect(mesh)
    assert report.closed, (name, report.to_dict())
    extents = mesh.bounds[1] - mesh.bounds[0]
    assert np.allclose(extents, expected, atol=5e-4), (name, extents, expected)
