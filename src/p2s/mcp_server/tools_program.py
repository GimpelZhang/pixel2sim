"""Program authoring and build verbs (Phase 3 P1)."""

from __future__ import annotations

import hashlib

from pydantic import Field

from p2s.dsl.safety import inspect_source
from p2s.mcp_server.backend import BackendError
from p2s.mcp_server.registry import (
    StrictModel,
    ToolContext,
    ToolFailure,
    ToolResult,
    ToolSpec,
)
from p2s.mcp_server.tools_common import (
    backend,
    object_dir,
    read_json,
    write_text_atomic,
)


class ReadProgramInput(StrictModel):
    object: str | None = None


class WriteProgramInput(StrictModel):
    source: str = Field(min_length=1, description="complete program.py source")
    object: str | None = None


class InspectProgramInput(StrictModel):
    object: str | None = None
    source: str | None = Field(default=None, description="inspect this source instead of the file")


class BuildInput(StrictModel):
    object: str | None = None


def _read_program_file(ctx: ToolContext, requested: str | None) -> tuple[str, str]:
    obj_dir = object_dir(ctx, requested)
    path = obj_dir / "program.py"
    if not path.exists():
        raise ToolFailure("not_found", "program.py not written yet",
                          detail={"path": str(path)})
    text = path.read_text(encoding="utf-8")
    return text, str(path)


def _read_program(ctx: ToolContext, args: ReadProgramInput) -> ToolResult:
    text, path = _read_program_file(ctx, args.object)
    return ToolResult(data={"source": text, "path": path,
                            "bytes": len(text.encode("utf-8")),
                            "sha256": hashlib.sha256(text.encode()).hexdigest()})


def _write_program(ctx: ToolContext, args: WriteProgramInput) -> ToolResult:
    inspection = inspect_source(args.source)
    if not inspection["ok"]:
        raise ToolFailure("ast_violation", "program rejected by static checks",
                          detail={"errors": inspection["errors"]})
    obj_dir = object_dir(ctx, args.object)
    path = obj_dir / "program.py"
    write_text_atomic(path, args.source)
    return ToolResult(data={"written": True, "path": str(path),
                            "bytes": len(args.source.encode("utf-8")),
                            "sha256": hashlib.sha256(args.source.encode()).hexdigest(),
                            "inspect": inspection})


def _inspect_program(ctx: ToolContext, args: InspectProgramInput) -> ToolResult:
    if args.source is not None:
        source, path = args.source, None
    else:
        source, path = _read_program_file(ctx, args.object)
    inspection = inspect_source(source)
    return ToolResult(data={"inspect": inspection, "path": path})


def _build(ctx: ToolContext, args: BuildInput) -> ToolResult:
    obj_dir = object_dir(ctx, args.object)
    try:
        card = backend(ctx).build(obj_dir)
    except BackendError as exc:
        raise ToolFailure("execution_error", str(exc)) from exc
    except FileNotFoundError as exc:
        raise ToolFailure("not_found", str(exc)) from exc
    card = dict(card)
    facts_path = obj_dir / "facts.json"
    if facts_path.exists():
        card["bbox_measured"] = (read_json(facts_path) or {}).get("bbox")
    return ToolResult(data={"status": card,
                            "path": str(obj_dir / "build_status.json")})


SPECS = [
    ToolSpec(
        name="read_program",
        group="program",
        description="Read the current program.py source.",
        input_model=ReadProgramInput,
        handler=_read_program,
    ),
    ToolSpec(
        name="write_program",
        group="program",
        description="Write program.py after static whitelist checks.",
        input_model=WriteProgramInput,
        handler=_write_program,
    ),
    ToolSpec(
        name="inspect_program",
        group="program",
        description="Inspect a program's AST, imports, declared constants, links and joints.",
        input_model=InspectProgramInput,
        handler=_inspect_program,
    ),
    ToolSpec(
        name="build",
        group="build",
        description="Materialize the program and return a build status card.",
        input_model=BuildInput,
        handler=_build,
    ),
]
