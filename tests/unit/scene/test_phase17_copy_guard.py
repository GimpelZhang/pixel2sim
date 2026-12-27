"""Phase 17: arm copy isolation (no symlink write-through) regression tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from p2s.scene.placement_refine import copy_run_hardlink
from tools.phase17.symlink_guard import (assert_no_symlinks, find_symlinks,
                                         materialize_tree, tree_digest)


def _make_source(tmp_path: Path) -> tuple[Path, Path]:
    ext = tmp_path / "external"
    (ext / "meshes" / "visual").mkdir(parents=True)
    (ext / "meshes" / "visual" / "body.obj").write_text("v 0 0 0\n")
    (ext / "obs").mkdir(parents=True)
    (ext / "obs" / "orbit00.png").write_bytes(b"png-original")
    src = tmp_path / "src_run"
    (src / "scene").mkdir(parents=True)
    (src / "scene" / "scene.xml").write_text("<mujoco/>")
    obj = src / "objects" / "obj"
    obj.mkdir(parents=True)
    (obj / "facts.json").write_text(json.dumps({"bbox": {"center": [0, 0, 0]}}))
    (obj / "meshes").symlink_to(ext / "meshes", target_is_directory=True)
    (obj / "observations").symlink_to(ext / "obs", target_is_directory=True)
    return src, ext


def test_copy_run_hardlink_materializes_and_never_writes_through(tmp_path):
    src, ext = _make_source(tmp_path)
    before = tree_digest(src)
    dst = tmp_path / "dst_run"
    copy_run_hardlink(src, dst)
    assert find_symlinks(dst) == []
    copied = dst / "objects" / "obj" / "meshes" / "visual" / "body.obj"
    assert copied.is_file() and not copied.is_symlink()
    original = ext / "meshes" / "visual" / "body.obj"
    original_hash = original.read_bytes()
    # writing into the copy must not touch the source / external target
    copied.write_text("v 9 9 9\n")
    assert original.read_bytes() == original_hash
    assert tree_digest(src) == before
    assert (dst / "objects" / "obj" / "facts.json").read_text() == \
        (src / "objects" / "obj" / "facts.json").read_text()


def test_assert_no_symlinks_rejects_alias(tmp_path):
    root = tmp_path / "arm"
    (root / "objects" / "a" / "meshes").mkdir(parents=True)
    (root / "objects" / "b").mkdir(parents=True)
    (root / "objects" / "b" / "meshes").symlink_to(
        root / "objects" / "a" / "meshes", target_is_directory=True)
    assert len(find_symlinks(root)) == 1
    with pytest.raises(RuntimeError):
        assert_no_symlinks(root)


def test_materialize_tree_copies_and_rejects_symlinks(tmp_path):
    src, _ext = _make_source(tmp_path)
    dst = tmp_path / "materialized"
    materialize_tree(src, dst)
    assert find_symlinks(dst) == []
    assert (dst / "objects" / "obj" / "observations" / "orbit00.png").read_bytes() \
        == b"png-original"
