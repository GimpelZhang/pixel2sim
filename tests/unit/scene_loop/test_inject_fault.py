"""Phase 4 P0: fault-injection framework unit tests (no mujoco / export)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]


def _load_module():
    path = ROOT / "tools" / "phase4" / "inject_fault.py"
    spec = importlib.util.spec_from_file_location("inject_fault", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _make_run(root: Path) -> Path:
    """A miniature scene run: two fixtures, one free object, no real meshes."""
    scenes = root / "scene"
    _json(scenes / "free_objects.json", {"free_objects": ["cup"]})
    _json(scenes / "plan.json", {"objects": []})
    for object_id, size, center in (
            ("oven", [0.60, 0.50, 0.40], [1.0, 0.0, 0.5]),
            ("sink", [0.50, 0.45, 0.30], [2.0, 0.0, 0.5]),
            ("cup", [0.08, 0.08, 0.12], [1.5, 0.0, 0.9])):
        object_dir = root / "objects" / object_id
        object_dir.mkdir(parents=True)
        _json(object_dir / "facts.json", {"bbox": {"size": size, "center": center},
                                          "source": {"kind": "observed"}})
        _json(object_dir / "fit.json", {"pose": {"xyz": center,
                                                 "rpy": [0.0, 0.0, 0.0]}})
        (object_dir / "object.xml").write_text("<mujoco/>", encoding="utf-8")
    return root


@pytest.fixture()
def module(monkeypatch):
    module = _load_module()

    def fake_export(out_dir: Path):
        (out_dir / "scene").mkdir(parents=True, exist_ok=True)
        (out_dir / "scene" / "scene.xml").write_text("<mujoco/>", encoding="utf-8")
        objects = sorted(path.name for path in (out_dir / "objects").iterdir()
                         if (path / "object.xml").exists())
        return {"scene_xml": str(out_dir / "scene" / "scene.xml"),
                "objects": [{"object_id": name} for name in objects],
                "scan": {"total_pairs": 3, "penetrating_pairs": 0,
                         "ppen_percent": 0.0},
                "passed": True}

    monkeypatch.setattr(module, "_export", fake_export)
    return module


def test_list_and_candidates_skip_free_and_missing_objects(tmp_path):
    run = _make_run(tmp_path / "run")
    _json(run / "objects" / "spare" / "facts.json",
          {"bbox": {"size": [0.3, 0.3, 0.3], "center": [0, 0, 0]}})
    module = _load_module()
    candidates = {entity["object_id"] for entity in module.fixture_candidates(run)}
    assert candidates == {"oven", "sink"}


def test_translate_moves_fit_pose_and_records_expected(module, tmp_path):
    run = _make_run(tmp_path / "run")
    out = tmp_path / "injected"
    payload = module.inject(run, out, "translate", object_id="oven",
                            delta=(0.1, 0.0, 0.0))
    fit = json.loads((out / "objects" / "oven" / "fit.json").read_text())
    assert fit["pose"]["xyz"] == pytest.approx([1.1, 0.0, 0.5])
    assert payload["expected"][0] == {"module": "frame_check",
                                      "issue": "pose_offset",
                                      "object_id": "oven"}
    assert (out / "objects" / "sink" / "object.xml").exists()


def test_delete_withholds_object_xml_and_verifies(module, tmp_path):
    run = _make_run(tmp_path / "run")
    out = tmp_path / "injected"
    payload = module.inject(run, out, "delete", object_id="sink")
    assert not (out / "objects" / "sink" / "object.xml").exists()
    assert (out / "objects" / "sink" / "facts.json").exists()
    assert payload["verify"]["object_removed"] is True
    assert payload["expected"][0]["issue"] == "missing_entity"
    assert (out / "injection.json").exists()


def test_swap_exchanges_positions(module, tmp_path):
    run = _make_run(tmp_path / "run")
    out = tmp_path / "injected"
    module.inject(run, out, "swap", object_id="oven", other="sink")
    oven = json.loads((out / "objects" / "oven" / "fit.json").read_text())
    sink = json.loads((out / "objects" / "sink" / "fit.json").read_text())
    assert oven["pose"]["xyz"] == pytest.approx([2.0, 0.0, 0.5])
    assert sink["pose"]["xyz"] == pytest.approx([1.0, 0.0, 0.5])


def test_self_test_generates_three_cases(module, tmp_path):
    run = _make_run(tmp_path / "run")
    summary = module.self_test(run, tmp_path / "cases")
    assert sorted(summary["cases"]) == ["delete", "swap", "translate"]
    assert (tmp_path / "cases" / "run" / "self_test.json").exists()
