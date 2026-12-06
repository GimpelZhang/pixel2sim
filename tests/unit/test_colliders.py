"""T6 collider generation tests."""

from __future__ import annotations

import time

import numpy as np
import trimesh

from p2s.dsl import Link, Program
from p2s.physics_export import colliders as col


def _box_link() -> Link:
    p = Program("one_box")
    p.link("body").box(size=(0.4, 0.3, 0.2), center=(0, 0, 0.1))
    return p.build().link_by_name("body")


def _l_mesh() -> trimesh.Trimesh:
    b1 = trimesh.creation.box(extents=(0.30, 0.08, 0.30))
    b1.apply_translation((0.15, 0.04, 0.15))
    b2 = trimesh.creation.box(extents=(0.08, 0.30, 0.30))
    b2.apply_translation((0.04, 0.15, 0.15))
    mesh = trimesh.boolean.union([b1, b2], engine="manifold")
    return mesh


def test_single_box_is_passthrough(monkeypatch) -> None:
    def boom(*_a, **_k):
        raise AssertionError("CoACD must not run for a single primitive")

    monkeypatch.setattr(col, "_run_coacd", boom)
    colliders, findings = col.make_colliders(_box_link())
    assert findings == []
    assert len(colliders) == 1
    assert colliders[0].type == "box"
    assert colliders[0].params["size"] == [0.4, 0.3, 0.2]
    assert colliders[0].pose.xyz == (0.0, 0.0, 0.1)


def test_single_cylinder_is_passthrough(monkeypatch) -> None:
    monkeypatch.setattr(col, "_run_coacd", lambda *a, **k: (_ for _ in ()).throw(
        AssertionError("CoACD must not run")))
    p = Program("one_cyl")
    p.link("body").cylinder(radius=0.05, height=0.2, center=(0, 0, 0.1))
    link = p.build().link_by_name("body")
    colliders, _ = col.make_colliders(link)
    assert colliders[0].type == "cylinder"
    assert colliders[0].params == {"radius": 0.05, "height": 0.2}


def test_concave_link_uses_coacd_with_good_volume_ratio() -> None:
    p = Program("l_bracket")
    link = p.link("l")
    link.box(size=(0.30, 0.08, 0.30), center=(0.15, 0.04, 0.15))
    link.box(size=(0.08, 0.30, 0.30), center=(0.04, 0.15, 0.15))
    spec = p.build()
    mesh = _l_mesh()

    started = time.perf_counter()
    colliders, findings = col.make_colliders(spec.link_by_name("l"), mesh)
    elapsed = time.perf_counter() - started

    assert elapsed < 60
    assert len(colliders) >= 2, "an L-shape needs at least two convex hulls"
    assert all(c.type == "mesh" and c.mesh is not None for c in colliders)
    check = col.check_decomposition(mesh, [c.mesh for c in colliders])
    assert check["within_bounds"], check
    assert not findings


def test_imported_colliders_pass_through(monkeypatch) -> None:
    monkeypatch.setattr(col, "_run_coacd", lambda *a, **k: (_ for _ in ()).throw(
        AssertionError("CoACD must not run")))
    from p2s.dsl import Link, Pose, Solid

    link = Link("guitar", solids=[Solid("mesh_file", {"path": "meshes/visual/guitar.obj"})],
                collision_override=[Solid("mesh_file", {"path": "meshes/collision/guitar_00.obj"}),
                                    Solid("mesh_file", {"path": "meshes/collision/guitar_01.obj"})])
    colliders, findings = col.make_colliders(link)
    assert findings == []
    assert [c.type for c in colliders] == ["mesh", "mesh"]
    assert [c.path for c in colliders] == ["meshes/collision/guitar_00.obj",
                                           "meshes/collision/guitar_01.obj"]


def test_check_decomposition_flags_bad_ratio() -> None:
    mesh = trimesh.creation.box(extents=(1, 1, 1))
    tiny = trimesh.creation.box(extents=(0.1, 0.1, 0.1))
    check = col.check_decomposition(mesh, [tiny])
    assert check["within_bounds"] is False
    assert check["ratio"] < 0.85


def test_write_colliders_exports_obj(tmp_path) -> None:
    hull = trimesh.creation.box(extents=(0.2, 0.2, 0.2))
    mapping = {"body": [col.Collider("mesh", {}, mesh=hull)]}
    written = col.write_colliders(mapping, tmp_path)
    path = written["body"][0]
    assert path.endswith("body_00.obj")
    assert (tmp_path / "meshes" / "collision" / "body_00.obj").exists()
    assert mapping["body"][0].path == path


def test_build_colliders_parallel_two_links() -> None:
    p = Program("two_links")
    p.link("a").box(size=(0.2, 0.2, 0.2))
    lb = p.link("b")
    lb.box(size=(0.2, 0.02, 0.2))
    lb.box(size=(0.02, 0.2, 0.2), center=(0.05, 0, 0))
    lc = p.link("c")
    lc.box(size=(0.02, 0.2, 0.2))
    lc.box(size=(0.2, 0.02, 0.2), center=(0, 0.05, 0))
    p.joint("ab", parent="a", child="b", type="fixed")
    p.joint("ac", parent="a", child="c", type="fixed")
    spec = p.build()
    meshes = {
        "b": trimesh.creation.box(extents=(0.2, 0.02, 0.2)),
        "c": trimesh.creation.box(extents=(0.02, 0.2, 0.2)),
    }
    colliders, findings = col.build_colliders(spec, meshes, workers=2)
    assert set(colliders) == {"a", "b", "c"}
    assert colliders["a"][0].type == "box"
    assert colliders["b"][0].type == "mesh"
    assert colliders["c"][0].type == "mesh"
