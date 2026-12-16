"""Phase 6 P2: real-photo crash recovery, budgets and desktop segmentation."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from p2s.agents.real_gates import load_real_gates
from p2s.agents.real_runner import (describe_returncode, receipt_counts,
                                    run_scene_with_recovery,
                                    score_scene_artifacts)


def _minimal_scene(run_dir: Path) -> None:
    scene = run_dir / "scene"
    scene.mkdir(parents=True, exist_ok=True)
    (scene / "scene.xml").write_text(
        '<mujoco model="m"><compiler angle="radian" autolimits="true"/>'
        '<worldbody><body name="box__body" pos="0 0 0.5">'
        '<geom name="box__geom" type="box" size="0.1 0.1 0.1"/>'
        '</body></worldbody></mujoco>\n', encoding="utf-8")
    (scene / "plan.json").write_text(json.dumps({
        "objects": [{"object_id": "box", "category": "box", "free": True}]}),
        encoding="utf-8")
    obj_dir = run_dir / "objects" / "box"
    obj_dir.mkdir(parents=True, exist_ok=True)
    (obj_dir / "object.xml").write_text("<mujoco/>", encoding="utf-8")
    (run_dir / "traces").mkdir(parents=True, exist_ok=True)
    (run_dir / "traces" / "tool_receipts.jsonl").write_text(
        '{"role":"coordinator","verb":"plan"}\n'
        '{"role":"object_author","verb":"measure"}\n', encoding="utf-8")


def test_run_scene_with_recovery_scores_from_scene_xml_after_crash(tmp_path):
    run_dir = tmp_path / "000049"
    scene_input = tmp_path / "input"
    scene_input.mkdir()
    truth = tmp_path / "truth.json"
    truth.write_text(json.dumps({"objects": [{"name": "box"}]}), encoding="utf-8")

    def crashing_worker():
        _minimal_scene(run_dir)
        return 134  # simulated libc++abi abort after writing scene.xml

    result = run_scene_with_recovery(
        "000049", run_dir, scene_input, truth, crashing_worker)
    assert result["recovered_from_scene_xml"] is True
    assert result["child_returncode"] == 134
    assert "no scene.xml" not in str(result.get("error", ""))
    assert result["receipt_count"] == 2
    assert result["exported_objects"] == ["box"]
    assert (run_dir / "real_summary.json").exists()
    assert display_ok(result)


def display_ok(result):
    return result.get("planned_count") == 1 and result.get("interaction_ok") is True


def test_recovery_handles_negative_signal_and_missing_scene(tmp_path):
    run_dir = tmp_path / "000055"
    scene_input = tmp_path / "input"
    scene_input.mkdir()
    result = run_scene_with_recovery(
        "000055", run_dir, scene_input, None,
        lambda: -6)  # SIGABRT, no scene.xml
    assert result["child_returncode"] == -6
    assert "no scene.xml" in result.get("error", "")
    assert describe_returncode(-6) == "killed by SIGABRT (6)"
    assert (run_dir / "real_summary.json").exists()


def test_score_scene_artifacts_uses_existing_artifacts(tmp_path):
    run_dir = tmp_path / "000050"
    _minimal_scene(run_dir)
    result = score_scene_artifacts(
        "000050", run_dir, tmp_path / "input", None,
        child_returncode=1, recovery_reason="worker killed")
    assert result["child_returncode"] == 1
    assert result["receipt_count"] == 2
    assert result["recovery_reason"] == "worker killed"


def test_receipt_counts(tmp_path):
    run_dir = tmp_path / "r"
    (run_dir / "traces").mkdir(parents=True)
    (run_dir / "traces" / "tool_receipts.jsonl").write_text(
        '{"role":"object_author"}\nnot-json\n{"role":"object_author"}\n',
        encoding="utf-8")
    counts = receipt_counts(run_dir)
    assert counts["total"] == 2
    assert counts["by_role"] == {"object_author": 2}


def test_real_gates_config_is_loaded(tmp_path):
    default = load_real_gates()
    assert default["max_repair_rounds"] == 3
    assert default["repair_round_wall_seconds"] == 1200.0
    assert default["allow_unmeasured_repair"] is True
    custom = tmp_path / "gates.yaml"
    custom.write_text(
        "tabletop:\n  max_repair_rounds: 2\n  repair_round_wall_seconds: 60\n",
        encoding="utf-8")
    loaded = load_real_gates(custom)
    assert loaded["max_repair_rounds"] == 2
    assert loaded["repair_round_wall_seconds"] == 60.0


def test_desktop_color_seed_overrides_small_leaking_sam_mask():
    from p2s.perception.desktop_objects import refine_masks_with_color_seed

    rng = np.random.default_rng(0)
    image = rng.integers(80, 140, size=(64, 64, 3), dtype=np.uint8)
    image[20:30, 20:30] = (220, 20, 20)  # small red object
    sam = np.zeros((64, 64), dtype=bool)
    sam[5:60, 5:60] = True  # leaking SAM-HQ mask
    refined = refine_masks_with_color_seed(
        {"v": sam}, {"v": image}, {}, small_area_px=4000)
    mask = refined["masks"]["v"]
    assert refined["diagnostics"]["v"]["rule"] == "color_seed_small"
    assert mask[25, 25] and not mask[10, 10]
    iou = (mask & (np.indices(mask.shape)[0] >= 20)
           & (np.indices(mask.shape)[0] < 30)
           & (np.indices(mask.shape)[1] >= 20)
           & (np.indices(mask.shape)[1] < 30)).sum() / max(mask.sum(), 1)
    assert iou > 0.8


def test_desktop_color_seed_fills_empty_sam_mask():
    from p2s.perception.desktop_objects import refine_masks_with_color_seed

    image = np.full((48, 48, 3), 120, dtype=np.uint8)
    image[20:30, 20:30] = (30, 30, 220)
    sam = np.zeros((48, 48), dtype=bool)
    depth = np.ones((48, 48), dtype=np.float32)
    depth[20:30, 20:30] = 0.5
    refined = refine_masks_with_color_seed(
        {"v": sam}, {"v": image}, {"v": depth}, small_area_px=500)
    assert refined["diagnostics"]["v"]["rule"] == "color_seed_fill"
    assert refined["masks"]["v"][25, 25]


def test_narrow_region_bounds():
    from p2s.perception.desktop_objects import narrow_region

    mask = np.zeros((50, 60), dtype=bool)
    mask[10:20, 30:40] = True
    assert narrow_region(mask, pad_px=2) == (28, 8, 42, 22)
    assert narrow_region(np.zeros((5, 5), dtype=bool)) is None


def test_unmeasured_helpers_and_duplicate_retention_markers(tmp_path):
    from p2s.agents.scene_coordinator import SceneCoordinator

    object_dir = tmp_path / "obj"
    SceneCoordinator._mark_unmeasured(object_dir, "budget_exhausted",
                                     {"calls_used": 24})
    marker = object_dir / "unmeasured.json"
    assert marker.exists()
    payload = json.loads(marker.read_text(encoding="utf-8"))
    assert payload["status"] == "unmeasured"
    SceneCoordinator._clear_unmeasured(object_dir)
    assert not marker.exists()
