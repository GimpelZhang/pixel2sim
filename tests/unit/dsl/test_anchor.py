"""Phase 4 P1: precise numeric-literal anchors (paper C.2)."""

from __future__ import annotations

import pytest

from p2s.dsl.anchor import (
    AnchorError,
    find_literal,
    hoist_program_source,
    source_sha256,
    update_program_source,
)

PROGRAM = """from p2s.dsl import Program

p = Program("demo")
W = 0.40
body = p.link("body")
body.box(size=(W, 0.30, 0.20), center=(0, 0, 0.10))
p.build()
"""


def _anchor(source: str, line: int, col: int) -> dict:
    return {"line": line, "col": col, "source_sha256": source_sha256(source)}


def test_find_literal_reports_exact_token():
    literal = find_literal(PROGRAM, 4, 4)
    assert literal.text == "0.40"
    assert literal.value == 0.40


def test_update_changes_only_one_literal():
    new, meta = update_program_source(PROGRAM, _anchor(PROGRAM, 4, 4), 0.55)
    assert "W = 0.55" in new
    assert new.replace("0.55", "0.40") == PROGRAM
    assert meta["old_value"] == 0.40 and meta["new_value"] == 0.55


def test_update_rejects_stale_anchor():
    anchor = _anchor(PROGRAM, 4, 4)
    edited = PROGRAM.replace("0.40", "0.41")
    with pytest.raises(AnchorError) as exc:
        update_program_source(edited, anchor, 0.5)
    assert exc.value.kind == "anchor_stale"


def test_update_rejects_non_numeric_position():
    with pytest.raises(AnchorError) as exc:
        update_program_source(PROGRAM, _anchor(PROGRAM, 1, 0), 1.0)
    assert exc.value.kind == "anchor_not_found"


def test_update_handles_sign_flip():
    source = 'from p2s.dsl import Program\np = Program("d")\np.link("b").box(size=(-0.2, 0.1, 0.1))\np.build()\n'
    new, _ = update_program_source(source, _anchor(source, 3, 23), 0.3)
    assert "size=(0.3, 0.1, 0.1)" in new


def test_hoist_is_vertex_identical_and_names_the_literal():
    new, meta = hoist_program_source(PROGRAM, _anchor(PROGRAM, 6, 18), "depth")
    assert "depth = 0.30" in new
    assert "size=(W, depth, 0.20)" in new
    assert meta["equivalence"] == "vertex_identical"


def test_hoist_rejects_used_name():
    with pytest.raises(AnchorError) as exc:
        hoist_program_source(PROGRAM, _anchor(PROGRAM, 6, 18), "W")
    assert exc.value.kind == "name_conflict"


def test_hoist_rejects_invalid_name():
    with pytest.raises(AnchorError):
        hoist_program_source(PROGRAM, _anchor(PROGRAM, 6, 18), "not a name")
