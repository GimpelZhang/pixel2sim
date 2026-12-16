"""Phase 6 P5: RSI template library and CI decision record tests."""

from __future__ import annotations

import ast
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _load_ci():
    path = ROOT / "tools" / "phase6" / "rsi_ci.py"
    spec = importlib.util.spec_from_file_location("rsi_ci", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_rsi_template_library_has_at_least_five_unique_templates():
    import yaml

    config = yaml.safe_load((ROOT / "configs" / "rsi_auto.yaml").read_text(
        encoding="utf-8"))
    templates = config["generation"]["templates"]
    names = [item["name"] for item in templates]
    assert len(templates) >= 5
    assert len(set(names)) == len(names)
    for template in templates:
        source = template["implementation"]
        tree = ast.parse(source)
        # implementations must be pure arithmetic functions (no calls/attrs)
        assert not any(isinstance(node, (ast.Call, ast.Attribute))
                       for node in ast.walk(tree))
        assert any(isinstance(node, ast.Return) for node in ast.walk(tree))


def test_ci_decision_record_requires_threshold_and_gate_and_hold(tmp_path):
    ci = _load_ci()
    config = {"generation": {"templates": [{"name": "a"}, {"name": "b"}]}}
    generate_index = {"templates": [
        {"name": "a", "meets_threshold": True},
        {"name": "b", "meets_threshold": True},
    ]}
    decision = ci.build_decision(
        1, ROOT / "configs" / "rsi_auto.yaml", config, generate_index,
        {"accepted": ["a", "b"], "rejected": [], "results": []},
        {"decision": "admitted_pending_cp3", "pending_cp3": ["a", "b"]},
        {"status": "ran", "ok": True})
    assert decision["round"] == 1
    assert decision["candidates_before_gate"]["threshold_ok"] is False
    assert decision["admission"]["pending_cp3"] == ["a", "b"]
    assert decision["applied_to_helpers"] is False
    assert decision["gate"]["accepted"] == ["a", "b"]
    path = tmp_path / "decision.json"
    path.write_text(json.dumps(decision), encoding="utf-8")
    assert json.loads(path.read_text(encoding="utf-8"))["round"] == 1
