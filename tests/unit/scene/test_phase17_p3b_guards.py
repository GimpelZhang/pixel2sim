"""Phase 17 P3b anti-inflation detector regression tests."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import trimesh

from p2s.physics_export.blender_native import (
    _integrity_defect_count,
    _shell_anti_inflation,
    capture_reference_stats,
    prune_stale_visual_files,
)


def _obj_dir(tmp_path: Path) -> Path:
    d = tmp_path / "obj"
    (d / "meshes" / "visual").mkdir(parents=True)
    return d


def test_prune_stale_visual_files_removes_old_links(tmp_path):
    d = _obj_dir(tmp_path)
    vis = d / "meshes" / "visual"
    (vis / "a.obj").write_text("v 0 0 0\n")
    (vis / "stale.obj").write_text("v 0 0 0\n")
    removed = prune_stale_visual_files(d, ["a"])
    assert removed == ["stale.obj"]
    assert (vis / "a.obj").exists()
    assert not (vis / "stale.obj").exists()


def test_hidden_shell_strict_containment_detects_nested_shell(tmp_path):
    d = _obj_dir(tmp_path)
    outer = trimesh.creation.box(extents=(1.0, 1.0, 1.0))
    inner = trimesh.creation.box(extents=(0.2, 0.2, 0.2))
    combo = trimesh.util.concatenate([outer, inner])
    combo.export(d / "meshes" / "visual" / "body.obj")
    report = _shell_anti_inflation(d)
    assert report["hidden_shells"] == 1
    assert report["ok"] is False


def test_hidden_shell_no_false_positive_with_near_edge(tmp_path):
    # Regression for the earlier 5 mm margin false positive: a box extending
    # 3 mm beyond the container must NOT be counted as hidden.
    d = _obj_dir(tmp_path)
    outer = trimesh.creation.box(extents=(1.0, 1.0, 1.0))
    near = trimesh.creation.box(extents=(0.2, 0.2, 0.2))
    near.apply_translation((0.404, 0.0, 0.0))  # +3 mm outside outer face
    combo = trimesh.util.concatenate([outer, near])
    combo.export(d / "meshes" / "visual" / "body.obj")
    report = _shell_anti_inflation(d)
    assert report["hidden_shells"] == 0
    assert report["ok"] is True


def test_capture_reference_stats_reports_area_and_files(tmp_path):
    d = _obj_dir(tmp_path)
    mesh = trimesh.creation.box(extents=(0.5, 0.4, 0.3))
    mesh.export(d / "meshes" / "visual" / "body.obj")
    stats = capture_reference_stats(d)
    assert stats["area_m2"] > 0.0
    assert stats["hidden_shells"] == 0
    assert stats["mesh_files"]
    assert stats["observed_consistency_iou"] is None
