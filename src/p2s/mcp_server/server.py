"""FastMCP binding of the Phase 3 verb registry (P1).

The registry is the source of truth; this module exposes every registered verb as
a FastMCP tool with a strict flat input schema generated from the verb's pydantic
model.  Tool results are a JSON text block plus any returned images.
"""

from __future__ import annotations

import json
from typing import Any, Callable

from p2s.mcp_server.registry import ToolContext, ToolRegistry, ToolSpec, build_registry


def _annotated_parameter(spec: ToolSpec, name: str):
    import inspect
    from typing import Annotated

    field = spec.input_model.model_fields[name]
    annotation: Any = field.annotation
    metadata = list(getattr(field, "metadata", ()) or ())
    if metadata:
        annotation = Annotated[(annotation, *metadata)]
    default = inspect.Parameter.empty if field.is_required() else field.default
    return inspect.Parameter(name, inspect.Parameter.POSITIONAL_OR_KEYWORD,
                             annotation=annotation, default=default)


def _make_tool_fn(registry: ToolRegistry, ctx: ToolContext,
                  spec: ToolSpec) -> Callable[..., Any]:
    import inspect

    def handler(**kwargs: Any) -> list[Any]:
        payload, _receipt = registry.call(ctx, spec.name, kwargs)
        images = payload.pop("_images", [])
        text = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
        out: list[Any] = [text]
        if images:
            from fastmcp.utilities.types import Image

            for image in images:
                out.append(Image(data=image.data, format=image.media_type.split("/")[-1]))
        return out

    handler.__name__ = spec.name
    handler.__qualname__ = spec.name
    handler.__doc__ = spec.description
    params = [_annotated_parameter(spec, name) for name in spec.input_model.model_fields]
    handler.__signature__ = inspect.Signature(params)  # type: ignore[attr-defined]
    handler.__annotations__ = {p.name: p.annotation for p in params}
    return handler


def build_server(ctx: ToolContext, registry: ToolRegistry | None = None,
                 name: str = "p2s-phase3"):
    """Return a FastMCP server exposing every registered verb for ``ctx``."""
    from fastmcp import FastMCP
    from fastmcp.tools import Tool

    registry = registry or build_registry()
    server = FastMCP(name)
    for spec in registry.specs(ctx.role):
        fn = _make_tool_fn(registry, ctx, spec)
        server.add_tool(Tool.from_function(
            fn, name=spec.name, description=spec.description, output_schema=None))
    return server
