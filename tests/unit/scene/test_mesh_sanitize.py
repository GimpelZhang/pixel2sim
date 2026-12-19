"""Phase 7 P5: deterministic sanitisation of degenerate delivered meshes."""

from __future__ import annotations

from pathlib import Path

import pytest


def _degenerate_scene(tmp_path: Path) -> tuple[Path, Path]:
    obj = tmp_path / "degenerate.obj"
    obj.write_text(
        "".join("v 0 0 0\n" for _ in range(8)) + "f 1 2 3\nf 1 3 4\n",
        encoding="utf-8")
    xml = tmp_path / "scene.xml"
    xml.write_text(
        "<mujoco model='t'><compiler angle='radian' autolimits='true'/>"
        "<asset><mesh name='bad_mesh' file='degenerate.obj'/>"
        "<mesh name='good_mesh' file='good.obj'/></asset>"
        "<worldbody><body name='obj__body' pos='0 0 0'>"
        "<freejoint name='obj__body_free'/>"
        "<inertial pos='0 0 0' mass='1' fullinertia='1 1 1 0 0 0'/>"
        "<geom name='obj__v_bad' type='mesh' mesh='bad_mesh' "
        "contype='0' conaffinity='0' group='2' mass='0'/>"
        "<geom name='obj__c_box' type='box' size='0.02 0.02 0.02'/>"
        "</body></worldbody></mujoco>\n", encoding="utf-8")
    good = tmp_path / "good.obj"
    good.write_text(
        "v 0 0 0\nv 1 0 0\nv 0 1 0\nv 0 0 1\n"
        "f 1 2 3\nf 1 2 4\nf 1 3 4\nf 2 3 4\n", encoding="utf-8")
    return xml, obj


def test_sanitize_removes_degenerate_mesh_keeps_collision(tmp_path: Path):
    mujoco = pytest.importorskip("mujoco")
    from p2s.scene.mesh_sanitize import (is_mesh_surface_error,
                                         sanitize_invalid_meshes)

    xml, _obj = _degenerate_scene(tmp_path)
    with pytest.raises(ValueError) as excinfo:
        mujoco.MjModel.from_xml_path(str(xml))
    assert is_mesh_surface_error(excinfo.value)
    removed = sanitize_invalid_meshes(xml)
    assert removed and removed[0]["mesh"] == "bad_mesh"
    assert removed[0]["geoms_removed"] == [
        {"body": "obj__body", "geom": "obj__v_bad"}]
    model = mujoco.MjModel.from_xml_path(str(xml))
    assert model.nbody >= 2  # body preserved with collision box
    # Valid scene is untouched (no-op).
    assert sanitize_invalid_meshes(xml) == []
