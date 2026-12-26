"""Physics-gate verb (Phase 3 P1)."""

from __future__ import annotations

from p2s.mcp_server.backend import BackendError
from p2s.mcp_server.registry import (
    StrictModel,
    ToolContext,
    ToolFailure,
    ToolResult,
    ToolSpec,
)
from p2s.mcp_server.receipts import file_digest
from p2s.mcp_server.tools_common import backend, object_dir, program_helpers


class ValidatePhysicsInput(StrictModel):
    object: str | None = None


def _validate_physics(ctx: ToolContext, args: ValidatePhysicsInput) -> ToolResult:
    obj_dir = object_dir(ctx, args.object)
    try:
        report = backend(ctx).validate(obj_dir)
    except BackendError as exc:
        raise ToolFailure("execution_error", str(exc)) from exc
    report_path = obj_dir / "physics_report.json"
    return ToolResult(data={"physics": report,
                            "path": str(report_path)},
                      artifact_digest=file_digest(report_path),
                      helper_used=program_helpers(obj_dir))


SPECS = [
    ToolSpec(
        name="validate_physics",
        group="physics",
        description="Export if needed, run all Phase 1 gates, return structured findings.",
        input_model=ValidatePhysicsInput,
        handler=_validate_physics,
    ),
]
