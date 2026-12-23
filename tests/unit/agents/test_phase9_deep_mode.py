"""Phase 9 P3: deep-mode coordinator critic target selection (zero model calls)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _coordinator(tmp_path, run_dir, *, max_rounds=4, min_rounds=3):
    sys.path.insert(0, str(ROOT / "src"))
    from p2s.agents.scene_coordinator import SceneCoordinator

    scene_input = tmp_path / "scene_input"
    scene_input.mkdir(exist_ok=True)
    return SceneCoordinator(
        run_dir, scene_input, client=object(),
        plan_override=None, max_rounds=max_rounds, min_rounds=min_rounds,
        deep_mode=True, critic_max_objects=2)


def test_deep_mode_defaults_preserve_phase8_behaviour(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    coord = _coordinator(tmp_path, run_dir)
    assert coord.deep_mode is True
    assert coord.min_rounds == 3
    assert coord.critic_max_objects == 2
    from p2s.agents.scene_coordinator import SceneCoordinator

    default = SceneCoordinator(run_dir, tmp_path, client=object())
    assert default.deep_mode is False
    assert default.min_rounds == 1
    assert default.max_rounds == 3


def test_critic_targets_priority_and_filtering(tmp_path):
    run_dir = tmp_path / "run"
    (run_dir / "scene").mkdir(parents=True)
    for oid in ("obj_a", "obj_b", "obj_c"):
        (run_dir / "objects" / oid).mkdir(parents=True)
    # obj_a has program + open issue; obj_b has program + audit entry;
    # obj_c has an issue but no program -> filtered out.
    (run_dir / "objects" / "obj_a" / "program.py").write_text("p.build()\n", encoding="utf-8")
    (run_dir / "objects" / "obj_b" / "program.py").write_text("p.build()\n", encoding="utf-8")
    (run_dir / "scene" / "issues.json").write_text(json.dumps({
        "issues": [
            {"id": "i1", "object_id": "obj_a", "status": "open"},
            {"id": "i2", "object_id": "obj_c", "status": "open"},
            {"id": "i3", "object_id": "obj_b", "status": "closed"},
        ]}), encoding="utf-8")
    plan = {"objects": [{"object_id": "obj_a"}, {"object_id": "obj_b"},
                        {"object_id": "obj_c"}]}
    loop_report = {"audit": {"top": [{"object_id": "obj_b", "iou": 0.4}]}}
    coord = _coordinator(tmp_path, run_dir, max_rounds=4, min_rounds=3)
    targets = coord._critic_targets(loop_report, plan)
    assert targets[0] == "obj_a"
    assert "obj_b" in targets
    assert "obj_c" not in targets
    assert len(targets) <= coord.critic_max_objects
