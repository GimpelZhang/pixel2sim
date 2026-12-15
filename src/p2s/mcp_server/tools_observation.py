"""Observation and measurement verbs (Phase 3 P1)."""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path
from typing import Any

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
    bounded_png,
    evidence_dir,
    object_dir,
    program_helpers,
    read_json,
    scene_dir,
)


class ReadObservationInput(StrictModel):
    view: str = Field(min_length=1, description="camera/view name")
    crop: list[int] | None = Field(
        default=None, description="optional [x, y, width, height] crop in pixels")
    object: str | None = Field(default=None, description="object id (default: context object)")


class ReadFactsInput(StrictModel):
    object: str | None = None


class MeasureInput(StrictModel):
    prompt: str | None = Field(default=None, description="SAM 3 text prompt")
    how: str = Field(default="final", description="final|text|box|combined")
    object: str | None = None


class ScenePlanesInput(StrictModel):
    pass


def _observation_sources(ctx: ToolContext, obj_dir: Path, view: str) -> list[Path]:
    roots = [obj_dir / "observations", obj_dir / "rgb", obj_dir / "images",
             scene_dir(ctx) / "observations", scene_dir(ctx) / "rgb"]
    out: list[Path] = []
    for root in roots:
        for suffix in (".png", ".jpg", ".jpeg"):
            candidate = root / f"{view}{suffix}"
            if candidate.exists():
                out.append(candidate)
    return out


def _read_observation(ctx: ToolContext, args: ReadObservationInput) -> ToolResult:
    from io import BytesIO

    from PIL import Image

    obj_dir = object_dir(ctx, args.object)
    sources = _observation_sources(ctx, obj_dir, args.view)
    if not sources:
        raise ToolFailure("not_found", f"observation view {args.view!r} not found",
                          detail={"object_dir": str(obj_dir)})
    source = sources[0]
    raw = source.read_bytes()
    with Image.open(BytesIO(raw)) as image:
        image = image.convert("RGB")
        width, height = image.size
        crop = None
        if args.crop is not None:
            if len(args.crop) != 4 or any(not isinstance(v, int) for v in args.crop):
                raise ToolFailure("schema_violation", "crop must be [x, y, width, height] integers")
            x, y, w, h = args.crop
            if w <= 0 or h <= 0 or x < 0 or y < 0 or x + w > width or y + h > height:
                raise ToolFailure("schema_violation",
                                  f"crop {args.crop} outside image {width}x{height}")
            image = image.crop((x, y, x + w, y + h))
            crop = [x, y, w, h]
        buf = BytesIO()
        image.save(buf, format="PNG")
        bounded = bounded_png(buf.getvalue())

    # Archive the original outside the run directory so a later replay sees the
    # exact input, not a bounded copy.
    try:
        source.resolve().relative_to(ctx.run_dir.resolve())
        archived = source
    except ValueError:
        dest = obj_dir / "observations" / source.name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, dest)
        archived = dest

    return ToolResult(
        data={"view": args.view, "source": str(source), "archived": str(archived),
              "width": width, "height": height, "crop": crop,
              "bounded_long_edge": 768},
        images=[ImageOutput(data=bounded, media_type="image/png", name=args.view)],
    )


def _read_facts(ctx: ToolContext, args: ReadFactsInput) -> ToolResult:
    obj_dir = object_dir(ctx, args.object)
    path = obj_dir / "facts.json"
    if not path.exists():
        raise ToolFailure("not_found", "facts.json not written yet; call measure first",
                          detail={"path": str(path)})
    facts = read_json(path)
    return ToolResult(data={"facts": facts, "path": str(path)})


def _measure(ctx: ToolContext, args: MeasureInput) -> ToolResult:
    obj_dir = object_dir(ctx, args.object)
    if ctx.evidence_source == "gt":
        ev_dir = evidence_dir(ctx, obj_dir)
        segment = False
        source_kind = "ground_truth"
    else:
        # Perception writes the evidence package; create it on first use so a
        # fresh object can measure before any evidence exists.
        ev_dir = obj_dir / "evidence"
        ev_dir.mkdir(parents=True, exist_ok=True)
        segment = args.how in ("text", "box", "combined")
        source_kind = "observed"
    if args.how not in ("final", "text", "box", "combined"):
        raise ToolFailure("schema_violation",
                          f"how must be final|text|box|combined, got {args.how!r}")
    try:
        facts = backend(ctx).measure(obj_dir, ev_dir, prompt=args.prompt,
                                     how=args.how, segment=segment,
                                     source_kind=source_kind)
    except BackendError as exc:
        raise ToolFailure("execution_error", str(exc)) from exc
    return ToolResult(data={"facts": facts, "path": str(obj_dir / "facts.json")},
                      artifact_digest=file_digest(obj_dir / "facts.json"),
                      helper_used=program_helpers(obj_dir))


def _scene_planes(ctx: ToolContext, _args: ScenePlanesInput) -> ToolResult:
    try:
        result = backend(ctx).scene_planes(scene_dir(ctx))
    except BackendError as exc:
        raise ToolFailure("execution_error", str(exc)) from exc
    return ToolResult(data={"planes": result, "path": str(scene_dir(ctx) / "planes.json")})


SPECS = [
    ToolSpec(
        name="read_observation",
        group="observation",
        description="Read one input view (optionally cropped) as a bounded image.",
        input_model=ReadObservationInput,
        handler=_read_observation,
    ),
    ToolSpec(
        name="read_facts",
        group="measurement",
        description="Read the object's measured facts file with provenance.",
        input_model=ReadFactsInput,
        handler=_read_facts,
    ),
    ToolSpec(
        name="measure",
        group="measurement",
        description="Segment with SAM 3 and carve the object bounding box from depth.",
        input_model=MeasureInput,
        handler=_measure,
    ),
    ToolSpec(
        name="scene_planes",
        group="scene",
        description="Fit dominant planes to the scene depth maps (RANSAC).",
        input_model=ScenePlanesInput,
        handler=_scene_planes,
    ),
]
