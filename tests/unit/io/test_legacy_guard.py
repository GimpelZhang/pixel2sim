"""Phase 7 P1: sealed legacy evidence roots are read-only."""

from __future__ import annotations

from pathlib import Path

import pytest

from p2s.io.legacy_guard import (LegacyWriteError, assert_writable,
                                 is_legacy_path, write_json)


def test_write_to_runs_p3_fails(tmp_path: Path):
    target = "/mnt/E/pixel2sim/runs_p3/should_not_write.json"
    assert is_legacy_path(target)
    with pytest.raises(LegacyWriteError):
        assert_writable(target)
    with pytest.raises(LegacyWriteError):
        write_json(target, {"x": 1})
    assert not Path(target).exists()


def test_sealed_phase_root_and_path_traversal_fail(tmp_path: Path):
    assert is_legacy_path("/mnt/E/pixel2sim/runs_p6/x/y.json")
    assert is_legacy_path("/mnt/E/pixel2sim/regression_p5/a.json")
    assert is_legacy_path("/mnt/E/pixel2sim/scenes_p3_broken_baseline/x")
    # traversal out of a legacy root back into it is still legacy
    assert is_legacy_path("/mnt/E/pixel2sim/runs_p7/../runs_p3/out.json")
    link = tmp_path / "link"
    target_dir = tmp_path / "x"
    target_dir.mkdir()
    link.symlink_to("/mnt/E/pixel2sim/runs_p4")
    assert is_legacy_path(link / "out.json")
    with pytest.raises(LegacyWriteError):
        assert_writable(link / "out.json")


def test_runs_p7_is_writable(tmp_path: Path):
    path = tmp_path / "runs_p7" / "p1" / "ok.json"
    assert not is_legacy_path(path)
    assert assert_writable(path) == path
    write_json(path, {"ok": True})
    assert path.exists()
    # explicit override only when requested
    assert assert_writable("/mnt/E/pixel2sim/runs_p3/x.json",
                           allow_legacy=True) == Path(
        "/mnt/E/pixel2sim/runs_p3/x.json")
