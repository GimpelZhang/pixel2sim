"""Scene assembly and finish verbs (Phase 3 P1; scene body lands in P6)."""

from __future__ import annotations

from pathlib import Path

from pydantic import Field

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
    evidence_dir,
    object_dir,
    program_helpers,
    write_json_atomic,
)


class FitPoseInput(StrictModel):
    object: str | None = None
    max_seconds: float = Field(default=30.0, gt=0.0, le=120.0)
    seed: int = Field(default=0, ge=0)


class IntegrateInput(StrictModel):
    pass


class ExportSceneInput(StrictModel):
    pass


class FinishInput(StrictModel):
    summary: str = Field(min_length=1, description="what was produced and what remains uncertain")
    generation_id: str | None = Field(
        default=None,
        description="echo of the run's generation credential (required for the object author)")


def _fit_pose(ctx: ToolContext, args: FitPoseInput) -> ToolResult:
    obj_dir = object_dir(ctx, args.object)
    ev_dir = evidence_dir(ctx, obj_dir)
    try:
        result = backend(ctx).fit_pose(obj_dir, ev_dir, max_seconds=args.max_seconds,
                                       seed=args.seed)
    except BackendError as exc:
        raise ToolFailure("execution_error", str(exc)) from exc
    return ToolResult(data={"pose": result.get("pose"), "source": result.get("source"),
                            "framed_iou": result.get("framed_iou")},
                      artifact_digest=file_digest(obj_dir / "fit.json"),
                      helper_used=program_helpers(obj_dir))


def _integrate(ctx: ToolContext, _args: IntegrateInput) -> ToolResult:
    try:
        result = backend(ctx).integrate(ctx.run_dir)
    except (BackendError, FileNotFoundError) as exc:
        raise ToolFailure("execution_error", str(exc)) from exc
    return ToolResult(data={"scene": result},
                      artifact_digest=file_digest(Path(result.get("scene_xml", ""))))


def _export_scene(ctx: ToolContext, _args: ExportSceneInput) -> ToolResult:
    try:
        result = backend(ctx).export_scene(ctx.run_dir)
    except (BackendError, FileNotFoundError) as exc:
        raise ToolFailure("execution_error", str(exc)) from exc
    return ToolResult(data={"scene": result},
                      artifact_digest=file_digest(Path(result.get("report", ""))))


def _finish(ctx: ToolContext, args: FinishInput) -> ToolResult:
    if ctx.require_generation:
        if not args.generation_id:
            raise ToolFailure("credential_missing",
                              "finish requires the run's generation credential")
        if args.generation_id != ctx.generation_id:
            raise ToolFailure(
                "generation_mismatch",
                "finish generation credential does not match this run",
                detail={"expected_prefix": (ctx.generation_id or "")[:4]})
    ctx.finished = True
    payload = {"role": ctx.role, "summary": args.summary,
               "object_id": ctx.object_id, "budget": ctx.budget.to_dict()}
    if ctx.object_id:
        path = ctx.run_dir / "objects" / ctx.object_id / "report.json"
    else:
        path = ctx.run_dir / "summary.json"
    write_json_atomic(path, payload)
    return ToolResult(data={"finished": True, "report": str(path),
                            "budget_left": ctx.budget.remaining},
                      artifact_digest=file_digest(path))


SPECS = [
    ToolSpec(
        name="fit_pose",
        group="scene",
        description="Return the object's fitted pose (reuses p2s fit's pose search).",
        input_model=FitPoseInput,
        handler=_fit_pose,
    ),
    ToolSpec(
        name="integrate",
        group="scene",
        description="Assemble object.xml files into scene.xml (P6).",
        input_model=IntegrateInput,
        handler=_integrate,
    ),
    ToolSpec(
        name="export_scene",
        group="scene",
        description="Export the scene and run scene_scan/steady/joint checks (P6).",
        input_model=ExportSceneInput,
        handler=_export_scene,
        reserve_ok=True,
    ),
    ToolSpec(
        name="finish",
        group="finish",
        description="End the episode: record the summary and remaining uncertainty.",
        input_model=FinishInput,
        handler=_finish,
        reserve_ok=True,
    ),
]
