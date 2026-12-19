"""Phase 7 P3: penetration governance primitives and duplicate merge."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from p2s.scene.penetration_repair import (deduplicate_instances, load_config,
                                          peen_tolerance, trust_allowance)


def _write_fake_object(run_dir: Path, object_id: str, center, size):
    from p2s.measurement.facts import make_facts, write_facts

    object_dir = run_dir / "objects" / object_id
    object_dir.mkdir(parents=True, exist_ok=True)
    lo = [center[i] - size[i] / 2.0 for i in range(3)]
    hi = [center[i] + size[i] / 2.0 for i in range(3)]
    (object_dir / "fit.json").write_text(json.dumps({
        "pose": {"xyz": [center[0], center[1], 0.0], "rpy": [0, 0, 0]},
        "source": "test",
    }), encoding="utf-8")
    facts = make_facts(object_id, bbox={"min": lo, "max": hi, "size": list(size),
                                        "center": list(center)},
                       source={"kind": "inferred", "method": "test"},
                       confidence={"kind": "high", "untrusted": False})
    write_facts(object_dir / "facts.json", facts)
    (object_dir / "object.xml").write_text(
        "<mujoco><worldbody><body name='x'/></worldbody></mujoco>",
        encoding="utf-8")


def test_trust_allowance_matches_plan_formula():
    trust = load_config()["trust_interval"]
    assert trust_allowance(0.0, 0.04, trust) == pytest.approx(0.02)
    assert trust_allowance(2.0, 0.8, trust) == pytest.approx(0.4)
    assert trust_allowance(-1.0, 0.08, trust) == pytest.approx(0.04)


def test_peen_tolerance_reads_scene_gates():
    assert peen_tolerance() == pytest.approx(0.002)


def test_duplicate_instances_merge_coincident_boxes(tmp_path: Path):
    _write_fake_object(tmp_path, "box_a", [0.5, 0.5, 0.05], [0.1, 0.1, 0.1])
    _write_fake_object(tmp_path, "box_b", [0.5, 0.5, 0.05], [0.1, 0.1, 0.1])
    result = deduplicate_instances(tmp_path, load_config(), apply=True)
    assert len(result["clusters"]) == 1
    actions = result["actions"]
    assert actions and actions[0]["decision"] == "merge"
    assert len(actions[0]["removed"]) == 1
    assert not (tmp_path / "objects" / "box_b" / "object.xml").exists()
    assert (tmp_path / "objects" / "box_b" / "object.xml.merged").exists()


def test_duplicate_instances_distinct_objects_untouched(tmp_path: Path):
    _write_fake_object(tmp_path, "box_a", [0.2, 0.2, 0.05], [0.1, 0.1, 0.1])
    _write_fake_object(tmp_path, "box_b", [0.8, 0.8, 0.05], [0.1, 0.1, 0.1])
    result = deduplicate_instances(tmp_path, load_config(), apply=True)
    assert result["clusters"] == []
    assert result["actions"] == []
