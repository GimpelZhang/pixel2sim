"""Fit and render-comparison verbs (Phase 3 P1)."""

from __future__ import annotations

from pydantic import Field

from p2s.mcp_server.backend import BackendError
from p2s.mcp_server.registry import (
    ImageOutput,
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
)


class FitInput(StrictModel):
    object: str | None = None
    max_seconds: float = Field(default=30.0, gt=0.0, le=120.0)
    seed: int = Field(default=0, ge=0)


class LookInput(StrictModel):
    object: str | None = None
    views: list[str] | None = Field(default=None, description="subset of view names")


def _fit(ctx: ToolContext, args: FitInput) -> ToolResult:
    obj_dir = object_dir(ctx, args.object)
    ev_dir = evidence_dir(ctx, obj_dir)
    try:
        summary = backend(ctx).fit(obj_dir, ev_dir, max_seconds=args.max_seconds,
                                   seed=args.seed)
    except BackendError as exc:
        raise ToolFailure("execution_error", str(exc)) from exc
    return ToolResult(data={"fit": summary, "path": str(obj_dir / "fit.json")},
                      artifact_digest=file_digest(obj_dir / "fit.json"),
                      helper_used=program_helpers(obj_dir))


def _look(ctx: ToolContext, args: LookInput) -> ToolResult:
    obj_dir = object_dir(ctx, args.object)
    ev_dir = evidence_dir(ctx, obj_dir)
    try:
        result = backend(ctx).look(obj_dir, ev_dir, views=args.views)
    except BackendError as exc:
        raise ToolFailure("execution_error", str(exc)) from exc
    images = [ImageOutput(data=image["data"], media_type="image/png", name=image["name"])
              for image in result.get("images", [])]
    return ToolResult(
        data={"views": result.get("views"), "iou": result.get("iou"),
              "look_dir": result.get("look_dir")},
        images=images,
    )


SPECS = [
    ToolSpec(
        name="fit",
        group="fit",
        description="Fit constants and pose against the evidence; writes fit.json.",
        input_model=FitInput,
        handler=_fit,
    ),
    ToolSpec(
        name="look",
        group="render",
        description="Render the current program beside the input views, with per-view IoU.",
        input_model=LookInput,
        handler=_look,
    ),
]
