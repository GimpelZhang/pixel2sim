"""P1 scene tests: program execution with tensor constants and link poses."""

from __future__ import annotations

import torch

from p2s.dsl.twin.scene import TwinProgram, evaluate, run_program


SIMPLE = """
from p2s.dsl import Program
p = Program("simple")
W = p.param("W", 0.40, bounds=(0.30, 0.50))
p.link("body", material="wood").box(size=(W, 0.20, 0.10), center=(0, 0, 0.05))
p.build()
"""


JOINTED = """
from p2s.dsl import Program
p = Program("jointed")
D = p.param("D", 0.30)
p.link("body").box(size=(0.4, 0.3, 0.5), center=(0, 0, 0.25))
p.link("drawer").box(size=(0.3, D, 0.12), center=(0, 0, 0))
p.joint("slide", parent="body", child="drawer", type="prismatic",
        axis=(0, -1, 0), origin=(0, 0, 0.2), limits=(0.0, 0.2), q0=0.05)
p.build()
"""


def test_run_program_records_bounds_and_returns_value():
    spec = run_program(SIMPLE)
    assert spec.params["W"]["bounds"] == (0.30, 0.50)
    assert spec.params["W"]["value"] == 0.40


def test_evaluate_substitutes_tensor_and_flows_gradient():
    program = TwinProgram(SIMPLE)
    w = torch.tensor(0.46, dtype=torch.float64, requires_grad=True)
    scene = program.evaluate({"W": w})
    lo, hi = scene.bbox()
    assert abs(float((hi[0] - lo[0]).detach()) - 0.46) < 1e-9
    torch.manual_seed(0)
    verts = scene.world_verts()
    (verts * torch.randn_like(verts)).sum().backward()
    assert w.grad is not None and abs(float(w.grad.detach())) > 0
    assert scene.names == ["body"]
    assert scene.links[0].faces.shape[0] == 12


def test_repeated_evaluation_keeps_topology_fixed():
    program = TwinProgram(SIMPLE)
    first = program.evaluate({"W": torch.tensor(0.31, dtype=torch.float64)})
    second = program.evaluate({"W": torch.tensor(0.49, dtype=torch.float64)})
    assert first.links[0].verts.shape == second.links[0].verts.shape
    assert torch.equal(first.links[0].faces, second.links[0].faces)


def test_joint_pose_moves_child_link():
    program = TwinProgram(JOINTED)
    scene = program.evaluate({"D": torch.tensor(0.30, dtype=torch.float64)})
    by_name = {link.name: link for link in scene.links}
    drawer = by_name["drawer"]
    # q0 = 0.05 along -Y, so the drawer is shifted 5 cm towards -Y.
    assert abs(float(drawer.pose[1, 3]) + 0.05) < 1e-9
    body = by_name["body"]
    assert abs(float(body.pose[1, 3])) < 1e-12


def test_scene_link_ids_partition_vertices():
    program = TwinProgram(JOINTED)
    scene = program.evaluate({})
    ids = scene.link_ids()
    assert ids.shape[0] == scene.vertices().shape[0]
    assert set(int(v) for v in torch.unique(ids)) == {0, 1}


def test_numeric_nominal_matches_direct_program_values():
    spec = run_program(SIMPLE, {"W": 0.5})
    scene = evaluate(spec, {"W": 0.5})
    lo, hi = scene.bbox()
    assert abs(float(hi[0] - lo[0]) - 0.5) < 1e-9
