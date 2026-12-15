"""Five-stage graded admission for Agent-written programs (Phase 4 P7, C.2).

Stages, each with its own typed failure:

  1. syntax      - the text parses as Python             -> syntax_error
  2. whitelist   - the AST passes the DSL safety gate    -> ast_violation
  3. compile     - CPython compiles the module          -> compile_error
  4. execute     - the DSL runs once on the tensor side -> execution_error
  5. receipt     - return a stage-by-stage record        (no failure)

The execution precheck catches runtime errors before a Blender build, without
granting the program any capability beyond the already-admitted DSL.
"""

from __future__ import annotations

import ast
import hashlib
from dataclasses import dataclass, field
from typing import Any

from p2s.dsl.safety import inspect_source


class AdmissionError(RuntimeError):
    def __init__(self, kind: str, stage: str, message: str,
                 *, detail: Any = None) -> None:
        super().__init__(message)
        self.kind = kind
        self.stage = stage
        self.message = message
        self.detail = detail

    def to_dict(self) -> dict[str, Any]:
        out = {"kind": self.kind, "message": self.message,
               "stage": self.stage}
        if self.detail is not None:
            out["detail"] = self.detail
        return out


@dataclass
class AdmissionResult:
    ok: bool
    stages: list[dict[str, Any]] = field(default_factory=list)
    inspection: dict[str, Any] = field(default_factory=dict)
    source_sha256: str = ""


def admit_source(source: str, *, execute: bool = True,
                 max_bytes: int = 262_144) -> AdmissionResult:
    stages: list[dict[str, Any]] = []
    digest = hashlib.sha256(source.encode("utf-8")).hexdigest()

    if len(source.encode("utf-8")) > max_bytes:
        raise AdmissionError("syntax_error", "syntax",
                             f"program exceeds {max_bytes} bytes")
    try:
        ast.parse(source)
    except SyntaxError as exc:
        raise AdmissionError("syntax_error", "syntax",
                             f"syntax error: {exc.msg}",
                             detail={"line": exc.lineno or 0}) from exc
    stages.append({"stage": "syntax", "ok": True})

    inspection = inspect_source(source, max_bytes=max_bytes)
    if not inspection["ok"]:
        raise AdmissionError("ast_violation", "whitelist",
                             "program rejected by static checks",
                             detail={"errors": inspection["errors"]})
    stages.append({"stage": "whitelist", "ok": True,
                   "imports": inspection.get("imports", [])})

    try:
        compile(source, "<admission>", "exec")
    except (SyntaxError, ValueError) as exc:
        raise AdmissionError("compile_error", "compile", str(exc)) from exc
    stages.append({"stage": "compile", "ok": True})

    if execute:
        try:
            from p2s.dsl.twin.scene import run_program

            spec = run_program(source, None)
            if not spec.links:
                raise ValueError("program produced no links")
        except Exception as exc:
            raise AdmissionError(
                "execution_error", "execute",
                f"{type(exc).__name__}: {exc}") from exc
        stages.append({"stage": "execute", "ok": True,
                       "links": len(spec.links)})

    stages.append({"stage": "receipt", "ok": True, "sha256": digest})
    return AdmissionResult(ok=True, stages=stages, inspection=inspection,
                           source_sha256=digest)
