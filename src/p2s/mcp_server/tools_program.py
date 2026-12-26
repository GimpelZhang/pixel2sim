"""Program authoring and build verbs (Phase 3 P1)."""

from __future__ import annotations

import hashlib

from pydantic import Field

from p2s.dsl.anchor import (
    AnchorError,
    hoist_program_source,
    source_sha256,
    update_program_source,
)
from p2s.dsl.safety import inspect_source
from p2s.mcp_server.admission import AdmissionError, admit_source
from p2s.mcp_server.backend import BackendError
from p2s.mcp_server.registry import (
    StrictModel,
    ToolContext,
    ToolFailure,
    ToolResult,
    ToolSpec,
)
from p2s.mcp_server.receipts import file_digest
from p2s.mcp_server.tools_common import (
    backend,
    object_dir,
    program_helpers,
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


class AnchorInput(StrictModel):
    line: int = Field(ge=1, description="1-based source line of the literal")
    col: int = Field(ge=0, description="0-based column of the literal")
    source_sha256: str = Field(min_length=64, max_length=64,
                               description="sha256 of the exact source the anchor was read from")


class UpdateProgramInput(StrictModel):
    anchor: AnchorInput
    value: float = Field(description="replacement numeric value")
    object: str | None = None


class HoistConstantInput(StrictModel):
    anchor: AnchorInput
    name: str = Field(min_length=1, max_length=64,
                      description="new constant name (valid Python identifier)")
    object: str | None = None


# Derived artifacts invalidated by a source-text edit.  fit.json carries the
# pose and is kept: the edit changes geometry, not the world placement.
_STALE_ARTIFACTS = (
    "spec.json", "build_status.json", "object.xml", "object.urdf",
    "physics.json", "report.json", "export_findings.json",
)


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
    obj_dir = object_dir(ctx, args.object)
    return ToolResult(data={"source": text, "path": path,
                            "bytes": len(text.encode("utf-8")),
                            "sha256": hashlib.sha256(text.encode()).hexdigest()},
                      helper_used=program_helpers(obj_dir))


def _invalidate_stale_artifacts(obj_dir: Path) -> list[str]:
    invalidated = [name for name in _STALE_ARTIFACTS
                   if (obj_dir / name).exists()]
    for name in invalidated:
        (obj_dir / name).unlink()
    return invalidated


def _write_program(ctx: ToolContext, args: WriteProgramInput) -> ToolResult:
    try:
        admission = admit_source(args.source, execute=True)
    except AdmissionError as exc:
        raise ToolFailure(exc.kind, exc.message, detail=exc.detail) from exc
    inspection = admission.inspection
    obj_dir = object_dir(ctx, args.object)
    path = obj_dir / "program.py"
    write_text_atomic(path, args.source)
    invalidated = _invalidate_stale_artifacts(obj_dir)
    helpers = program_helpers(obj_dir)
    return ToolResult(data={"written": True, "path": str(path),
                            "bytes": len(args.source.encode("utf-8")),
                            "sha256": hashlib.sha256(args.source.encode()).hexdigest(),
                            "inspect": inspection,
                            "admission": admission.stages,
                            "invalidated": invalidated},
                      artifact_digest=file_digest(path),
                      helper_used=helpers)


def _inspect_program(ctx: ToolContext, args: InspectProgramInput) -> ToolResult:
    if args.source is not None:
        source, path = args.source, None
    else:
        source, path = _read_program_file(ctx, args.object)
    inspection = inspect_source(source)
    obj_dir = object_dir(ctx, args.object)
    return ToolResult(data={"inspect": inspection, "path": path},
                      helper_used=program_helpers(obj_dir))


def _apply_source_edit(ctx: ToolContext, requested: str | None,
                       new_source: str, data: dict[str, Any]) -> ToolResult:
    inspection = inspect_source(new_source)
    if not inspection["ok"]:
        raise ToolFailure("ast_violation", "edited program rejected by static checks",
                          detail={"errors": inspection["errors"]})
    obj_dir = object_dir(ctx, requested)
    path = obj_dir / "program.py"
    write_text_atomic(path, new_source)
    invalidated = _invalidate_stale_artifacts(obj_dir)
    payload = {"written": True, "path": str(path),
               "bytes": len(new_source.encode("utf-8")),
               "sha256": source_sha256(new_source),
               "inspect": inspection,
               "invalidated": invalidated}
    payload.update(data)
    return ToolResult(data=payload, artifact_digest=file_digest(path),
                      helper_used=program_helpers(obj_dir))


def _update_program(ctx: ToolContext, args: UpdateProgramInput) -> ToolResult:
    text, _path = _read_program_file(ctx, args.object)
    try:
        new_source, data = update_program_source(text, args.anchor.model_dump(),
                                                 float(args.value))
    except AnchorError as exc:
        raise ToolFailure(exc.kind, exc.message,
                          detail=exc.detail) from exc
    return _apply_source_edit(ctx, args.object, new_source, data)


def _hoist_constant(ctx: ToolContext, args: HoistConstantInput) -> ToolResult:
    text, _path = _read_program_file(ctx, args.object)
    try:
        new_source, data = hoist_program_source(text, args.anchor.model_dump(),
                                                args.name)
    except AnchorError as exc:
        raise ToolFailure(exc.kind, exc.message,
                          detail=exc.detail) from exc
    return _apply_source_edit(ctx, args.object, new_source, data)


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
                            "path": str(obj_dir / "build_status.json")},
                      artifact_digest=file_digest(obj_dir / "build_status.json"),
                      helper_used=program_helpers(obj_dir))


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
        name="update_program",
        group="program",
        description="Replace exactly one numeric literal addressed by line:col and source hash.",
        input_model=UpdateProgramInput,
        handler=_update_program,
    ),
    ToolSpec(
        name="hoist_constant",
        group="program",
        description="Hoist one inline literal into a named constant; refuses non-equivalent text.",
        input_model=HoistConstantInput,
        handler=_hoist_constant,
    ),
    ToolSpec(
        name="build",
        group="build",
        description="Materialize the program and return a build status card.",
        input_model=BuildInput,
        handler=_build,
    ),
]
