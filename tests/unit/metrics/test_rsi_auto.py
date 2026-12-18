"""Phase 5 P7: RSI automatic candidate generation + dual-end equivalence gate."""

from __future__ import annotations

import json
from pathlib import Path

from tools.phase5 import rsi_auto


def _candidate(name: str, source: str, real_args: list[list[float]] | None = None
               ) -> dict:
    real_args = real_args or [[0.5, 0.12, 2.0], [0.25, 0.4, 4.0]]
    return {
        "name": name,
        "signature": f"{name}(top, height, divisor=2.0)",
        "implementation": source,
        "synthetic_cases": [{"name": "positive", "arguments": [0.5, 0.12, 2.0]}],
        "real_cases": [{"object_id": "obj", "source": "x",
                        "arguments": args} for args in real_args],
    }


def _config() -> dict:
    return {"gate": {"tolerance": 1e-6,
                     "gradient_finite_difference_h": 1e-4,
                     "gradient_tolerance": 1e-3,
                     "check_synthetic": True,
                     "check_real_programs": True,
                     "min_real_cases": 1,
                     "require_grad_propagation": True}}


def test_equivalent_candidate_passes_gate():
    source = ("def centered_below(top, height, divisor=2.0):\n"
              "    return top - height / divisor\n")
    result = rsi_auto.gate_candidate(_candidate("centered_below", source),
                                     _config())
    assert result["accepted"] is True, result["reasons"]
    assert len(result["checks"]) >= 3


def test_deliberately_non_equivalent_candidate_is_rejected():
    # Casts through float(), which breaks torch tensor replay/gradients.
    source = ("def bad_cast(top, height, divisor=2.0):\n"
              "    return float(top) - height / divisor\n")
    result = rsi_auto.gate_candidate(
        _candidate("bad_cast", source), _config())
    assert result["accepted"] is False
    assert result["reasons"]


def test_stateless_but_tensor_incompatible_candidate_is_rejected():
    # Pure arithmetic statically, behaves differently on torch tensors
    # (bool tensor subtraction is unsupported): the deliberate non-equivalent
    # candidate must be rejected by the dual-end gate.
    source = ("def bad_bool_arith(top, height, divisor=2.0):\n"
              "    return (top > 0) - height / divisor\n")
    result = rsi_auto.gate_candidate(
        _candidate("bad_bool_arith", source), _config())
    assert result["accepted"] is False
    assert any("tensor replay failed" in reason for reason in result["reasons"])


def test_helper_with_unsupported_call_is_rejected_statically():
    bad = ("def wrong_formula(top, height, divisor=2.0):\n"
           "    return round(top - height / divisor, 3)\n")
    rejected = rsi_auto.gate_candidate(
        _candidate("wrong_formula", bad), _config())
    assert rejected["accepted"] is False


def test_impure_candidate_is_rejected_statically():
    source = ("import math\n"
              "def impure(top, height, divisor=2.0):\n"
              "    return top - height / divisor\n")
    result = rsi_auto.gate_candidate(_candidate("impure", source), _config())
    assert result["accepted"] is False
    assert any("disallowed" in reason for reason in result["reasons"])


def test_generate_finds_centered_below_from_corpus(tmp_path: Path):
    # Build a tiny corpus with three programs containing the pattern.
    for index in range(3):
        program_dir = tmp_path / "runs" / "run1" / "objects" / f"obj{index}"
        program_dir.mkdir(parents=True)
        (program_dir / "program.py").write_text(
            "top = 0.5\nheight = 0.1\n"
            "z = top - height / 2.0\n", encoding="utf-8")
    config = {
        "corpus_roots": [str(tmp_path / "runs")],
        "generation": {
            "min_objects": 3, "min_occurrences": 3, "max_candidates": 5,
            "templates": [{
                "name": "test_centered_below",
                "signature": "test_centered_below(top, height, divisor=2.0)",
                "pattern": "Sub(V, Div(V, K))",
                "implementation": (
                    "def test_centered_below(top, height, divisor=2.0):\n"
                    "    return top - height / divisor\n"),
                "rationale": "test",
            }],
        },
    }
    index = rsi_auto.generate(config, tmp_path / "out")
    assert index["candidates"] == ["test_centered_below"]
    candidate = json.loads(
        (tmp_path / "out" / "candidates" / "test_centered_below.json").read_text())
    assert candidate["evidence"]["objects"] == 3
    assert candidate["real_cases"][0]["arguments"] == [0.5, 0.1, 2.0]


def test_admit_gate_and_hold_requires_cp3(tmp_path: Path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "gate_report.json").write_text(json.dumps({
        "accepted": ["centered_below"], "rejected": []}), encoding="utf-8")
    summary = tmp_path / "summary.json"
    summary.write_text(json.dumps({"ok": True, "layers": {}}), encoding="utf-8")
    admission = rsi_auto.admit(_config(), out, summary)
    assert admission["decision"] == "admitted_pending_cp3"
    assert admission["applied_to_helpers"] is False
    failed = tmp_path / "failed.json"
    failed.write_text(json.dumps({"ok": False, "layers": {}}), encoding="utf-8")
    rejected = rsi_auto.admit(_config(), out, failed)
    assert rejected["decision"] == "rejected_regression"


def test_structural_templates_generate_and_gate(tmp_path: Path):
    # Phase 7 P8: structural semantic templates with 3/4 arguments.
    for index in range(3):
        program_dir = tmp_path / "runs" / "run1" / "objects" / f"obj{index}"
        program_dir.mkdir(parents=True)
        (program_dir / "program.py").write_text(
            "dim = 1.2\nmargin = 0.05\nbase = 0.1\nextent = 0.4\n"
            "offset = 0.02\ncoeff = 0.1\n"
            "a = dim - 0.05\n"
            "b = base + extent / 2.0\n"
            "c = dim / 2.0 + 0.02\n"
            "d = dim - 2.0 * extent - 0.015\n", encoding="utf-8")
    templates = [
        {"name": "test_struct_bevel", "pattern": "Sub(V, K)",
         "implementation": "def test_struct_bevel(dim, margin):\n"
                           "    return dim - margin\n"},
        {"name": "test_struct_double_bevel",
         "pattern": "Sub(Sub(V, Mult(K, V)), K)",
         "implementation": "def test_struct_double_bevel(dim, coeff, extent, margin):\n"
                           "    return dim - coeff * extent - margin\n"},
    ]
    config = {
        "corpus_roots": [str(tmp_path / "runs")],
        "generation": {"min_objects": 3, "min_occurrences": 3,
                       "max_candidates": 5, "templates": templates},
    }
    index = rsi_auto.generate(config, tmp_path / "out")
    assert set(index["candidates"]) == {"test_struct_bevel",
                                       "test_struct_double_bevel"}
    # The accepted Phase 7 helpers are skipped by the generator now that they
    # are part of HELPER_NAMES (strict de-duplication).
    from p2s.dsl.helpers import HELPER_NAMES
    assert "bevel_margin" in HELPER_NAMES
    assert "double_bevel_inset" in HELPER_NAMES
    for name in index["candidates"]:
        candidate = json.loads(
            (tmp_path / "out" / "candidates" / f"{name}.json").read_text())
        result = rsi_auto.gate_candidate(candidate, _config())
        assert result["accepted"] is True, (name, result["reasons"])
        assert len(candidate["synthetic_cases"][0]["arguments"]) == len(
            candidate["real_cases"][0]["arguments"])
