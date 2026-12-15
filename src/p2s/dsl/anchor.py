"""Precise numeric-literal editing for Agent programs (Phase 4 P1, paper C.2).

Two operations on a program's source text:

  * ``update_program_source`` replaces exactly one numeric literal, addressed by
    ``line:col``; every other byte is preserved.  The anchor carries the source
    sha256, so an edit against stale text is rejected instead of silently
    hitting the wrong literal.
  * ``hoist_program_source`` turns one inline literal into a named constant at
    the start of its statement.  The rebuilt program must be vertex-identical
    to the original (checked through the tensor side), otherwise it is refused.

Coordinates: ``line`` is 1-based and ``col`` is 0-based, matching Python's
``tokenize`` module and editor conventions.
"""

from __future__ import annotations

import ast
import hashlib
import io
import keyword
import math
import tokenize
from dataclasses import dataclass
from typing import Any, Mapping

_COOKIE = object()


class AnchorError(ValueError):
    """Typed anchor-edit failure (kind is a stable machine-readable string)."""

    def __init__(self, kind: str, message: str, *, detail: Any = None) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.detail = detail

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"kind": self.kind, "message": self.message}
        if self.detail is not None:
            out["detail"] = self.detail
        return out


def source_sha256(source: str) -> str:
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class LiteralToken:
    text: str
    value: int | float
    line: int
    col: int
    end_line: int
    end_col: int
    span_start: int   # absolute character offset (may include a unary '-')
    span_end: int
    signed: bool      # the span includes an adjacent unary minus


def _line_offsets(source: str) -> list[int]:
    offsets = []
    position = 0
    for line in source.splitlines(keepends=True):
        offsets.append(position)
        position += len(line)
    if not offsets or (source and not source.endswith(("\n", "\r"))):
        offsets.append(position)
    return offsets


def _tokens(source: str) -> list[tokenize.TokenInfo]:
    try:
        return list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, SyntaxError, IndentationError) as exc:
        raise AnchorError("anchor_not_found", f"program does not tokenize: {exc}") from exc


def _is_unary_minus(tokens: list[tokenize.TokenInfo], index: int) -> bool:
    minus_index = index - 1
    if minus_index < 0:
        return False
    minus = tokens[minus_index]
    number = tokens[index]
    if minus.type != tokenize.OP or minus.string != "-":
        return False
    if minus.end != number.start:  # require adjacency: "-0.2", not "- 0.2"
        return False
    previous = index - 2
    while previous >= 0 and tokens[previous].type in (
            tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT,
            tokenize.COMMENT):
        previous -= 1
    if previous < 0:
        return True
    before = tokens[previous]
    # A closing bracket or a name/number before '-' makes it binary.
    if before.type in (tokenize.NUMBER, tokenize.NAME):
        return False
    if before.type == tokenize.OP and before.string in (")", "]", "}"):
        return False
    return True


def find_literal(source: str, line: int, col: int) -> LiteralToken:
    tokens = _tokens(source)
    index = None
    for i, token in enumerate(tokens):
        if token.type == tokenize.NUMBER and token.start == (line, col):
            index = i
            break
    if index is None:
        raise AnchorError(
            "anchor_not_found",
            f"no numeric literal starts at {line}:{col}",
            detail={"line": line, "col": col})
    token = tokens[index]
    try:
        value = ast.literal_eval(token.string)
    except (ValueError, SyntaxError) as exc:
        raise AnchorError("anchor_not_numeric",
                          f"literal {token.string!r} is not an int/float") from exc
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise AnchorError("anchor_not_numeric",
                          f"literal {token.string!r} is not an int/float")
    offsets = _line_offsets(source)
    start_line, start_col = token.start
    end_line, end_col = token.end
    span_start = offsets[start_line - 1] + start_col
    span_end = offsets[end_line - 1] + end_col
    signed = _is_unary_minus(tokens, index)
    if signed:
        minus = tokens[index - 1]
        span_start = offsets[minus.start[0] - 1] + minus.start[1]
        value = -value if value >= 0 else value
    return LiteralToken(text=token.string, value=value, line=line, col=col,
                        end_line=end_line, end_col=end_col,
                        span_start=span_start, span_end=span_end, signed=signed)


def _check_anchor(source: str, anchor: Mapping[str, Any]) -> None:
    if not isinstance(anchor, Mapping):
        raise AnchorError("anchor_not_found", "anchor must be a mapping")
    expected = anchor.get("source_sha256")
    if not isinstance(expected, str) or expected != source_sha256(source):
        raise AnchorError(
            "anchor_stale",
            "program text changed since the anchor was taken",
            detail={"expected": expected, "actual": source_sha256(source)})
    if not isinstance(anchor.get("line"), int) or not isinstance(anchor.get("col"), int):
        raise AnchorError("anchor_not_found",
                          "anchor requires integer line and col")


def _format_value(original: LiteralToken, value: float) -> str:
    number = float(value)
    if not math.isfinite(number):
        raise AnchorError("anchor_not_numeric", "replacement value must be finite")
    if isinstance(original.value, int) and number.is_integer():
        return str(int(number))
    return repr(number)


def update_program_source(source: str, anchor: Mapping[str, Any],
                          value: float) -> tuple[str, dict[str, Any]]:
    """Replace exactly one literal; all other text is preserved."""
    _check_anchor(source, anchor)
    literal = find_literal(source, int(anchor["line"]), int(anchor["col"]))
    replacement = _format_value(literal, value)
    if not literal.signed and float(value) < 0:
        # Keep a clean expression when the sign flips: `1.0` -> `(-0.2)`.
        replacement = f"({replacement})"
    text = source[:literal.span_start] + replacement + source[literal.span_end:]
    return text, {
        "line": literal.line, "col": literal.col,
        "old_literal": source[literal.span_start:literal.span_end],
        "new_literal": replacement, "old_value": literal.value,
        "new_value": float(value),
        "source_sha256": source_sha256(text),
    }


def _assigned_names(tree: ast.AST) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            names.add(node.id)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.arg):
            names.add(node.arg)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                names.add(alias.asname or alias.name.split(".")[0])
    return names


def _containing_statement(tree: ast.AST, line: int) -> ast.stmt:
    candidates = [node for node in ast.walk(tree)
                  if isinstance(node, ast.stmt)
                  and node.lineno <= line
                  and (getattr(node, "end_lineno", node.lineno) or node.lineno) >= line]
    if not candidates:
        raise AnchorError("anchor_not_found", "literal is not inside a statement")
    # The innermost statement starts latest (or spans the fewest lines on ties).
    return max(candidates, key=lambda node: (node.lineno,
                                             -((getattr(node, "end_lineno",
                                                        node.lineno) or node.lineno)
                                               - node.lineno)))


def _vertex_snapshot(source: str) -> list[Any]:
    import torch

    from p2s.dsl.twin.scene import evaluate

    scene = evaluate(source)
    return [(link.name, link.verts.detach().cpu().clone(),
             link.faces.detach().cpu().clone()) for link in scene.links]


def hoist_program_source(source: str, anchor: Mapping[str, Any],
                         name: str) -> tuple[str, dict[str, Any]]:
    """Hoist one literal into a named constant, verifying vertex equivalence."""
    _check_anchor(source, anchor)
    if not isinstance(name, str) or not name.isidentifier() or keyword.iskeyword(name):
        raise AnchorError("name_conflict", f"{name!r} is not a valid identifier")
    if name.startswith("_"):
        raise AnchorError("name_conflict", "helper constants may not start with '_'")
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise AnchorError("anchor_not_found", f"program does not parse: {exc}") from exc
    if name in _assigned_names(tree) or name in {"p", "Program"}:
        raise AnchorError("name_conflict", f"{name!r} is already used in this program")
    literal = find_literal(source, int(anchor["line"]), int(anchor["col"]))
    literal_text = source[literal.span_start:literal.span_end]
    statement = _containing_statement(tree, literal.line)
    line_offsets = _line_offsets(source)
    insert_at = line_offsets[statement.lineno - 1]
    first_line = source.splitlines(keepends=True)[statement.lineno - 1]
    indent = first_line[:len(first_line) - len(first_line.lstrip())]
    assignment = f"{indent}{name} = {literal_text}\n"
    replaced = source[:literal.span_start] + name + source[literal.span_end:]
    new_source = replaced[:insert_at] + assignment + replaced[insert_at:]
    try:
        before = _vertex_snapshot(source)
        after = _vertex_snapshot(new_source)
    except Exception as exc:  # evaluation failure is an equivalence failure
        raise AnchorError("hoist_equivalence_failed",
                          f"could not evaluate the program: {type(exc).__name__}: {exc}") from exc
    if len(before) != len(after):
        raise AnchorError("hoist_equivalence_failed",
                          "link count changed after hoisting")
    for (name_a, verts_a, faces_a), (name_b, verts_b, faces_b) in zip(before, after):
        if name_a != name_b or verts_a.shape != verts_b.shape or faces_a.shape != faces_b.shape:
            raise AnchorError("hoist_equivalence_failed",
                              f"topology changed for link {name_a!r}")
        import torch

        if not torch.equal(verts_a, verts_b) or not torch.equal(faces_a, faces_b):
            raise AnchorError("hoist_equivalence_failed",
                              f"vertices changed for link {name_a!r}")
    return new_source, {
        "line": literal.line, "col": literal.col, "literal": literal_text,
        "name": name, "assignment": assignment.rstrip("\n"),
        "statement_line": statement.lineno,
        "source_sha256": source_sha256(new_source),
        "equivalence": "vertex_identical",
    }
