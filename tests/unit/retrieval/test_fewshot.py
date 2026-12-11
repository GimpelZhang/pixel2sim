"""Unit tests for few-shot assembly and allowed-source enforcement (P2)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from p2s.retrieval.fewshot import (
    assert_allowed,
    assemble,
    load_examples,
    select_example,
)

REPO = Path(__file__).resolve().parents[3]
FIXTURE = next((REPO / "tests" / "fixtures" / "positive").glob("*/program.py"))


def _write_config(tmp_path: Path) -> Path:
    allowed = tmp_path / "allowed"
    forbidden = tmp_path / "testset"
    config = tmp_path / "retrieval.yaml"
    config.write_text(
        "fewshot:\n"
        f"  allowed_roots: [{allowed}]\n"
        f"  forbidden_roots: [{forbidden}]\n"
        "  neighbors: 3\n",
        encoding="utf-8",
    )
    return config


def _make_example(tmp_path: Path, name: str, program: Path) -> Path:
    obj = tmp_path / "allowed" / name
    (obj / "renders").mkdir(parents=True)
    shutil.copy(program, obj / "program.py")
    (obj / "renders" / "front.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    return obj


def test_real_example_pool_excludes_test_objects():
    examples = load_examples()
    paths = [example["path"] for example in examples]
    assert len(examples) >= 20
    assert all("/testset_p3/" not in p and "/runs_p3/" not in p for p in paths)
    assert any("fixtures/positive" in p for p in paths)


def test_assert_allowed_rejects_forbidden_and_outside_paths(tmp_path):
    config = _write_config(tmp_path)
    from p2s.retrieval.fewshot import roots_from_config

    allowed, forbidden = roots_from_config(config)
    good = _make_example(tmp_path, "objA", FIXTURE) / "program.py"
    assert assert_allowed(good, allowed, forbidden) == good

    bad = tmp_path / "testset" / "objB" / "program.py"
    bad.parent.mkdir(parents=True)
    bad.write_text(FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")
    with pytest.raises(ValueError):
        assert_allowed(bad, allowed, forbidden)
    with pytest.raises(ValueError):
        assert_allowed(tmp_path / "elsewhere" / "program.py", allowed, forbidden)


def test_load_examples_with_temp_pool_ignores_forbidden(tmp_path):
    config = _write_config(tmp_path)
    _make_example(tmp_path, "objA", FIXTURE)
    bad = tmp_path / "testset" / "objB"
    bad.mkdir(parents=True)
    shutil.copy(FIXTURE, bad / "program.py")
    examples = load_examples(config)
    assert [Path(e["path"]).parent.name for e in examples] == ["objA"]


def test_select_example_prefers_matching_structure():
    examples = [
        {"path": "a", "structure": {"n_links": 1, "n_joints": 0, "n_params": 4}},
        {"path": "b", "structure": {"n_links": 3, "n_joints": 2, "n_params": 8}},
    ]
    assert select_example({"n_links": 3, "n_joints": 2}, examples)["path"] == "b"
    assert select_example({"n_links": 1, "n_joints": 0}, examples)["path"] == "a"


def test_assemble_returns_neighbor_renders_and_one_example(tmp_path):
    config = _write_config(tmp_path)
    obj = _make_example(tmp_path, "objA", FIXTURE)
    neighbors = [{
        "object_id": "objA", "score": 0.9, "category": "demo",
        "category_name": "Demo object",
        "structure": {"n_links": 1, "n_joints": 0},
        "renders": [str(obj / "renders" / "front.png")],
    }]
    payload = assemble(neighbors, config_path=config)
    assert payload["neighbors"][0]["object_id"] == "objA"
    assert payload["neighbors"][0]["renders"]
    assert payload["program_example"]["source"]
    assert Path(payload["program_example"]["path"]).exists()
