"""Phase 4 P7: five-stage graded admission."""

from __future__ import annotations

import pytest

from p2s.mcp_server.admission import AdmissionError, admit_source

VALID = """
from p2s.dsl import Program
p = Program("demo")
p.link("body").box(size=(0.1, 0.1, 0.1), center=(0, 0, 0.05))
p.build()
"""


def test_valid_program_passes_all_stages():
    result = admit_source(VALID, execute=True)
    assert result.ok
    assert [stage["stage"] for stage in result.stages] == [
        "syntax", "whitelist", "compile", "execute", "receipt"]
    assert result.stages[-1]["sha256"] == result.source_sha256


def test_syntax_error_has_typed_stage():
    with pytest.raises(AdmissionError) as exc:
        admit_source("def broken(:\n  pass\n")
    assert exc.value.kind == "syntax_error"
    assert exc.value.stage == "syntax"


def test_whitelist_violation_is_ast_violation():
    with pytest.raises(AdmissionError) as exc:
        admit_source("import os\nos.system('true')\n")
    assert exc.value.kind == "ast_violation"
    assert exc.value.stage == "whitelist"


def test_execution_precheck_catches_runtime_errors():
    source = """
from p2s.dsl import Program
p = Program("demo")
p.link("body").box(size=(0.1, 0.1, 0.1))
x = 1 / 0
p.build()
"""
    with pytest.raises(AdmissionError) as exc:
        admit_source(source, execute=True)
    assert exc.value.kind == "execution_error"
    assert exc.value.stage == "execute"


def test_execution_can_be_skipped_for_static_checks():
    result = admit_source(VALID, execute=False)
    assert [stage["stage"] for stage in result.stages] == [
        "syntax", "whitelist", "compile", "receipt"]


def test_oversized_source_is_rejected():
    with pytest.raises(AdmissionError) as exc:
        admit_source("x = 1\n" * 100, max_bytes=50)
    assert exc.value.kind == "syntax_error"
