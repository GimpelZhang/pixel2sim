"""Strict verb registry for the Phase 3 tool surface (P1).

One registry is shared by the Scene Coordinator and the Object Author.  It owns

  * registration of every verb (name, one-line description, strict input model,
    handler, and whether it is allowed during the finish reserve);
  * strict input validation (unknown fields forbidden);
  * typed failures (no handler exception ever escapes);
  * host-side budget counting with a finish reserve;
  * one serialized receipt per attempted call (see ``receipts.py``).

The registry is framework-agnostic so tests and the mock agent loop can call it
directly; ``server.py`` exposes the same registry through FastMCP.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping

from pydantic import BaseModel, ConfigDict, ValidationError

from p2s.mcp_server.receipts import Receipt, digest_args

# CP1 (p2s_design, 2026-12-11): two role surfaces over one registry.  The
# Object Author has no fit_pose (pose is part of `fit`), and the Coordinator
# gets read-only program verbs plus build/look status cards (paper A.2.2).
ROLE_VERBS: dict[str, frozenset[str]] = {
    "object_author": frozenset({
        "read_observation", "read_facts", "measure",
        "read_program", "write_program", "inspect_program",
        "update_program", "hoist_constant",
        "build", "fit", "look", "validate_physics", "finish",
    }),
    "coordinator": frozenset({
        "read_observation", "read_facts", "measure", "scene_planes",
        "read_program", "inspect_program", "build", "look",
        "fit_pose", "integrate", "export_scene", "finish",
    }),
}


def role_verbs(role: str) -> frozenset[str]:
    try:
        return ROLE_VERBS[role]
    except KeyError as exc:
        raise ValueError(f"unknown role {role!r}; known: {sorted(ROLE_VERBS)}") from exc

# --------------------------------------------------------------------------
# typed failures and results
# --------------------------------------------------------------------------

ERROR_KINDS = (
    "unknown_verb",
    "schema_violation",
    "unimplemented",
    "budget_exhausted",
    "finish_phase_restricted",
    "not_found",
    "ast_violation",
    "execution_error",
    # Phase 4 P1 anchor editing (paper C.2).
    "anchor_stale",
    "anchor_not_found",
    "anchor_not_numeric",
    "hoist_equivalence_failed",
    "name_conflict",
    # Phase 4 P7 graded admission / lifecycle / credential / record cap.
    "syntax_error",
    "compile_error",
    "record_too_large",
    "generation_mismatch",
    "credential_missing",
    "process_identity_mismatch",
    "schema_mismatch",
)


class ToolFailure(Exception):
    """A typed, expected failure raised by a handler.

    The registry converts it into an error receipt; nothing escapes as a
    Python exception.
    """

    def __init__(self, kind: str, message: str, *, detail: Any = None) -> None:
        if kind not in ERROR_KINDS:
            raise ValueError(f"unknown failure kind {kind!r}")
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.detail = detail

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"kind": self.kind, "message": self.message}
        if self.detail is not None:
            out["detail"] = self.detail
        return out


@dataclass
class ImageOutput:
    """An image returned to the model and archived to the run directory."""

    data: bytes
    media_type: str = "image/png"
    name: str = ""


@dataclass
class ToolResult:
    data: dict[str, Any] = field(default_factory=dict)
    images: list[ImageOutput] = field(default_factory=list)
    # Phase 4 trace extensions (P0): the artifact this call produced / rewrote,
    # the dsl helpers the program used, and the model context size that issued
    # the call.  Handlers set them where meaningful; the registry copies them
    # onto the receipt.
    artifact_digest: str | None = None
    helper_used: tuple[str, ...] = ()
    context_tokens: int | None = None


class StrictModel(BaseModel):
    """Base input model: unknown fields are rejected (strict mode)."""

    model_config = ConfigDict(extra="forbid")


# --------------------------------------------------------------------------
# budget
# --------------------------------------------------------------------------

@dataclass
class Budget:
    max_calls: int
    finish_reserve_calls: int = 0
    calls_used: int = 0

    @property
    def remaining(self) -> int:
        return max(0, int(self.max_calls) - int(self.calls_used))

    @property
    def in_finish_phase(self) -> bool:
        return self.remaining <= int(self.finish_reserve_calls)

    def consume(self) -> int:
        self.calls_used += 1
        return self.remaining

    def to_dict(self) -> dict[str, int]:
        return {"max_calls": self.max_calls,
                "finish_reserve_calls": self.finish_reserve_calls,
                "calls_used": self.calls_used,
                "remaining": self.remaining}


# --------------------------------------------------------------------------
# context
# --------------------------------------------------------------------------

@dataclass
class ToolContext:
    run_dir: Path
    role: str
    budget: Budget
    object_id: str | None = None
    evidence_source: str = "perceived"
    backend: Any = None
    trace_path: Path | None = None
    finished: bool = False
    # Set by the agent loop from the most recent model turn's usage; copied
    # onto every receipt issued while it is current.
    context_tokens: int | None = None
    # P7 generation credential: the model must echo it in `finish`.
    generation_id: str | None = None
    require_generation: bool = False
    # P7 receipt size cap (paper C.2: an oversized record is refused).
    max_record_bytes: int = 2_000_000

    def __post_init__(self) -> None:
        self.run_dir = Path(self.run_dir)
        if self.role not in ("coordinator", "object_author"):
            raise ValueError(f"invalid role {self.role!r}")
        if self.trace_path is None:
            self.trace_path = self.run_dir / "traces" / "tool_receipts.jsonl"

    def object_dir(self, object_id: str | None = None) -> Path:
        oid = object_id or self.object_id
        if not oid:
            raise ToolFailure("execution_error", "no object context")
        return self.run_dir / "objects" / oid

    def ensure_dirs(self) -> None:
        self.trace_path.parent.mkdir(parents=True, exist_ok=True)
        if self.object_id:
            self.object_dir().mkdir(parents=True, exist_ok=True)

    def append_trace(self, receipt: Receipt) -> None:
        self.trace_path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(receipt.to_dict(), ensure_ascii=False, sort_keys=True)
        with self.trace_path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")


# --------------------------------------------------------------------------
# registry
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class ToolSpec:
    name: str
    group: str
    description: str
    input_model: type[StrictModel]
    handler: Callable[[ToolContext, Any], ToolResult]
    # Allowed while the finish reserve is active (finish / export-class verbs).
    reserve_ok: bool = False


class ToolRegistry:
    def __init__(self, *, enforce_role_surface: bool = True) -> None:
        self._tools: dict[str, ToolSpec] = {}
        # Production registries expose only the role's CP1 surface; synthetic
        # unit-test registries can disable the filter.
        self.enforce_role_surface = enforce_role_surface

    def register(self, spec: ToolSpec) -> ToolSpec:
        if spec.name in self._tools:
            raise ValueError(f"duplicate verb {spec.name!r}")
        if not issubclass(spec.input_model, BaseModel):
            raise TypeError(f"{spec.name}: input_model must be a pydantic model")
        self._tools[spec.name] = spec
        return spec

    def register_all(self, specs: list[ToolSpec]) -> None:
        for spec in specs:
            self.register(spec)

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return sorted(self._tools)

    def specs(self, role: str | None = None) -> list[ToolSpec]:
        names = sorted(self._tools)
        if role is not None:
            allowed = role_verbs(role)
            names = [name for name in names if name in allowed]
        return [self._tools[name] for name in names]

    # -- call -------------------------------------------------------------

    def call(self, ctx: ToolContext, verb: str, args: Mapping[str, Any] | None = None,
             ) -> tuple[dict[str, Any], Receipt]:
        """Validate, enforce the budget, execute and record one tool call.

        Always returns ``(payload, receipt)``; ``payload["ok"]`` is false on a
        typed failure.  No exception escapes for a tool-level problem.
        """
        raw_args = dict(args or {})
        ordinal = ctx.budget.calls_used
        remaining_before = ctx.budget.remaining
        started = time.perf_counter()
        result = ToolResult()
        error: dict[str, Any] | None = None
        spec = self._tools.get(verb)
        # Every attempted call consumes an ordinal and is recorded, so receipts
        # stay unique and replayable even when the attempt is refused.
        ctx.budget.consume()

        if spec is None:
            error = {"kind": "unknown_verb", "message": f"unknown verb {verb!r}",
                     "detail": {"known": list(self._tools)}}
        elif self.enforce_role_surface and verb not in role_verbs(ctx.role):
            # Registered, but not part of this role's surface (CP1).
            error = {"kind": "unknown_verb",
                     "message": f"verb {verb!r} is not available to role {ctx.role!r}",
                     "detail": {"reason": "not_in_role_surface",
                                "known": sorted(role_verbs(ctx.role))}}
        elif remaining_before <= 0:
            error = {"kind": "budget_exhausted",
                     "message": f"budget of {ctx.budget.max_calls} calls is exhausted"}
        else:
            reserve_active = remaining_before <= ctx.budget.finish_reserve_calls
            if reserve_active and not spec.reserve_ok:
                error = {"kind": "finish_phase_restricted",
                         "message": (f"{ctx.budget.remaining} calls remain (finish reserve "
                                     f"{ctx.budget.finish_reserve_calls}); only finish/export "
                                     f"verbs are allowed")}
            else:
                try:
                    model = spec.input_model.model_validate(raw_args)
                except ValidationError as exc:
                    error = {"kind": "schema_violation",
                             "message": f"invalid arguments for {verb!r}",
                             "detail": {"errors": exc.errors(include_url=False)}}
                else:
                    try:
                        result = spec.handler(ctx, model) or ToolResult()
                        if not isinstance(result, ToolResult):
                            raise TypeError(f"handler {verb!r} returned {type(result).__name__}")
                    except ToolFailure as exc:
                        error = exc.to_dict()
                    except NotImplementedError as exc:
                        error = {"kind": "unimplemented",
                                 "message": str(exc) or f"{verb!r} is not implemented yet"}
                    except Exception as exc:  # never let a handler crash the loop
                        error = {"kind": "execution_error",
                                 "message": f"{type(exc).__name__}: {exc}"}

        data = dict(result.data)
        record_bytes = len(json.dumps(data, ensure_ascii=False,
                                      sort_keys=True, default=str).encode("utf-8"))
        if error is None and record_bytes > int(ctx.max_record_bytes):
            error = {"kind": "record_too_large",
                     "message": (f"result record is {record_bytes} bytes "
                                 f"(limit {ctx.max_record_bytes})"),
                     "detail": {"record_bytes": record_bytes,
                                "limit": ctx.max_record_bytes}}
            # Never return the oversized payload to the model when refused.
            data = {"truncated": True, "record_bytes": record_bytes,
                    "limit": int(ctx.max_record_bytes)}
        receipt = Receipt(
            ordinal=ordinal,
            verb=verb,
            args_digest=digest_args(raw_args),
            elapsed_ms=round((time.perf_counter() - started) * 1000.0, 3),
            record_bytes=record_bytes,
            images=len(result.images),
            error=error,
            budget_left=ctx.budget.remaining,
            role=ctx.role,
            artifact_digest=result.artifact_digest,
            helper_used=tuple(result.helper_used),
            context_tokens=(result.context_tokens if result.context_tokens is not None
                            else ctx.context_tokens),
        )
        trace_warning = None
        try:
            ctx.append_trace(receipt)
        except Exception as exc:  # trace failure must never escape call()
            trace_warning = f"{type(exc).__name__}: {exc}"
        payload: dict[str, Any] = {
            "ok": error is None,
            "verb": verb,
            "ordinal": ordinal,
            "budget_left": receipt.budget_left,
            "data": data,
            "error": error,
            # Not serialized into the receipt; the MCP wrapper turns these into
            # image content blocks and the mock loop ignores them.
            "_images": list(result.images),
        }
        if trace_warning is not None:
            payload["trace_warning"] = trace_warning
        return payload, receipt

    def describe(self, role: str | None = None) -> list[dict[str, Any]]:
        return [{
            "name": spec.name,
            "group": spec.group,
            "description": spec.description,
            "reserve_ok": spec.reserve_ok,
            "roles": [r for r in sorted(ROLE_VERBS) if spec.name in ROLE_VERBS[r]],
            "input_schema": spec.input_model.model_json_schema(),
        } for spec in self.specs(role)]

    def tool_definitions(self, role: str) -> list[dict[str, Any]]:
        """Anthropic Messages ``tools`` entries for one role's surface."""
        definitions = []
        for spec in self.specs(role):
            schema = spec.input_model.model_json_schema()
            schema.pop("title", None)
            definitions.append({
                "name": spec.name,
                "description": spec.description,
                "input_schema": schema,
            })
        return definitions


# --------------------------------------------------------------------------
# default registry
# --------------------------------------------------------------------------

def build_registry() -> ToolRegistry:
    """Register every Phase 3 verb (P1).  Handlers live in the tools_* modules."""
    from p2s.mcp_server import (
        tools_fit, tools_observation, tools_physics, tools_program, tools_scene,
    )

    registry = ToolRegistry()
    for module in (tools_observation, tools_program, tools_fit, tools_physics, tools_scene):
        registry.register_all(module.SPECS)
    return registry
