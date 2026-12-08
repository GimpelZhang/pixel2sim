"""T5 mesh integrity tests."""

from __future__ import annotations

import numpy as np
import trimesh

from p2s.physics_export import mesh_integrity as mi


def _mesh(vertices, faces, process: bool = False) -> trimesh.Trimesh:
    return trimesh.Trimesh(vertices=np.asarray(vertices, dtype=float),
                           faces=np.asarray(faces, dtype=np.int64), process=process)


def test_closed_cube_is_accepted() -> None:
    cube = trimesh.creation.box(extents=(1, 1, 1))
    report = mi.inspect(cube)
    assert report.closed
    assert report.edge_two_faces and report.consistent_winding
    assert report.manifold_vertices and report.no_zero_area and report.no_duplicate_faces
    assert report.shells == 1
    assert report.boundary_edges == 0
    assert report.volume > 0

    repaired, log = mi.repair(cube)
    assert log.closed and not log.geometry_changed
    assert mi.inspect(repaired).closed


def test_missing_face_goes_through_thickening() -> None:
    cube = trimesh.creation.box(extents=(1, 1, 1))
    faces = np.asarray(cube.faces)[:-1]  # remove one cap triangle
    open_mesh = _mesh(cube.vertices, faces)

    report = mi.inspect(open_mesh)
    assert not report.closed
    assert report.boundary_edges > 0

    repaired, log = mi.repair(open_mesh)
    assert log.closed, log.steps
    assert log.geometry_changed
    assert any("thickening" in str(step.get("action", "")) for step in log.steps)
    assert mi.inspect(repaired).closed


def test_inconsistent_winding_fixed_by_step_a() -> None:
    cube = trimesh.creation.box(extents=(1, 1, 1))
    faces = np.asarray(cube.faces).copy()
    faces[[0, 2, 4]] = faces[[0, 2, 4]][:, ::-1]  # flip three triangles
    bad = _mesh(cube.vertices, faces)
    assert not mi.inspect(bad).consistent_winding

    repaired, log = mi.repair(bad)
    assert mi.inspect(repaired).closed
    assert log.steps[0]["step"] in ("A",)  # first shell stops at A
    assert not log.geometry_changed


def test_duplicate_triangles_removed() -> None:
    cube = trimesh.creation.box(extents=(1, 1, 1))
    faces = np.vstack([np.asarray(cube.faces), np.asarray(cube.faces)[:3]])
    bad = _mesh(cube.vertices, faces)
    report = mi.inspect(bad)
    assert not report.closed
    assert report.duplicate_faces == 3

    repaired, log = mi.repair(bad)
    assert mi.inspect(repaired).closed
    assert mi.inspect(repaired).duplicate_faces == 0


def test_near_duplicate_vertices_merged_by_step_c() -> None:
    cube = trimesh.creation.box(extents=(1, 1, 1))
    vertices = np.vstack([np.asarray(cube.vertices), np.asarray(cube.vertices)[0] + 1e-9])
    faces = np.asarray(cube.faces).copy()
    faces[0, 0] = len(vertices) - 1  # one face uses the near-duplicate vertex
    bad = _mesh(vertices, faces)
    report = mi.inspect(bad)
    assert not report.closed

    repaired, log = mi.repair(bad)
    assert mi.inspect(repaired).closed, log.steps
    steps = [s.get("step") for s in log.steps]
    assert "C" in steps


def test_zero_area_face_removed_by_step_a() -> None:
    cube = trimesh.creation.box(extents=(1, 1, 1))
    vertices = np.vstack([np.asarray(cube.vertices), np.asarray(cube.vertices)[0]])
    n = len(vertices) - 1
    faces = np.vstack([np.asarray(cube.faces), [[0, 0, n]]])  # zero area
    bad = _mesh(vertices, faces)
    report = mi.inspect(bad)
    assert report.degenerate_faces == 1
    assert not report.closed

    repaired, log = mi.repair(bad)
    assert mi.inspect(repaired).closed
    assert mi.inspect(repaired).degenerate_faces == 0


def test_two_shells_are_never_merged() -> None:
    a = trimesh.creation.box(extents=(0.5, 0.5, 0.5))
    b = a.copy()
    b.apply_translation((2.0, 0.0, 0.0))
    combined = trimesh.util.concatenate([a, b])
    assert mi.inspect(combined).shells == 2

    repaired, log = mi.repair(combined)
    report = mi.inspect(repaired)
    assert report.closed
    assert report.shells == 2  # links/shells are not merged
    assert not log.geometry_changed


def _touching_boxes_tmp(tmp_path, offset):
    a = trimesh.creation.box(extents=(1, 1, 1))
    b = trimesh.creation.box(extents=(1, 1, 1))
    b.apply_translation(offset)
    combined = trimesh.util.concatenate([a, b])
    path = tmp_path / "two_boxes.obj"
    combined.export(path)
    return path


def test_touching_boxes_at_a_corner_are_closed(tmp_path) -> None:
    """Two solids may share a point; each shell must still count as closed."""
    path = _touching_boxes_tmp(tmp_path, (1.0, 1.0, 1.0))
    mesh = mi.load_mesh(path)
    report = mi.inspect(mesh)
    assert report.closed and report.shells == 2 and report.boundary_edges == 0
    repaired, log = mi.repair(mesh)
    assert log.closed and not log.geometry_changed


def test_touching_boxes_sharing_a_face_are_closed(tmp_path) -> None:
    """Coplanar face contact must not be welded into a non-manifold junction."""
    path = _touching_boxes_tmp(tmp_path, (1.0, 0.0, 0.0))
    mesh = mi.load_mesh(path)
    report = mi.inspect(mesh)
    assert report.closed and report.shells == 2 and report.boundary_edges == 0
    repaired, log = mi.repair(mesh)
    assert log.closed and not log.geometry_changed
