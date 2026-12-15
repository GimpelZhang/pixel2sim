"""Phase 4 P3: measurement-vs-built inventory check."""

from __future__ import annotations

import json
from pathlib import Path

from p2s.scene_loop.inventory import inventory_check


def _write(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _run(tmp_path: Path, *, built: bool) -> Path:
    run = tmp_path / "run"
    _write(run / "objects" / "oven" / "facts.json",
           {"bbox": {"size": [0.4, 0.3, 0.5], "center": [0, 0, 0.25]},
            "source": {"kind": "observed", "method": "test"}})
    if built:
        bodies = ['<body name="oven__body"><geom type="box" size="0.2 0.15 0.25"/></body>']
    else:
        bodies = ['<body name="world_anchor"><geom type="box" size="0.1 0.1 0.1"/></body>']
    (run / "scene").mkdir(parents=True, exist_ok=True)
    (run / "scene" / "scene.xml").write_text(
        "<mujoco><worldbody>" + "".join(bodies) + "</worldbody></mujoco>",
        encoding="utf-8")
    return run


def test_missing_entity_is_reported(tmp_path):
    result = inventory_check(_run(tmp_path, built=False))
    assert [entry["object_id"] for entry in result["missing"]] == ["oven"]
    assert result["ok"] is False


def test_present_entity_passes(tmp_path):
    result = inventory_check(_run(tmp_path, built=True))
    assert result["missing"] == []
    assert result["ok"] is True
    assert result["measured_count"] == 1
    assert result["built_count"] == 1
