"""Unit tests for the strict verb registry, budget and receipts (P1)."""

from __future__ import annotations

import json

import pytest

from p2s.mcp_server.receipts import Receipt
from p2s.mcp_server.registry import (
    Budget,
    StrictModel,
    ToolContext,
    ToolFailure,
    ToolRegistry,
    ToolResult,
    ToolSpec,
    build_registry,
)
from pydantic import Field


class _Args(StrictModel):
    value: int = Field(default=1, gt=0)


def _echo(ctx, args: _Args) -> ToolResult:
    return ToolResult(data={"value": args.value, "ctx_object": ctx.object_id})


def _boom(ctx, args: _Args) -> ToolResult:
    raise RuntimeError("kaboom")


def _typed(ctx, args: _Args) -> ToolResult:
    raise ToolFailure("not_found", "nothing here")


def _unimpl(ctx, args: _Args) -> ToolResult:
    raise NotImplementedError("later")


def _registry() -> ToolRegistry:
    registry = ToolRegistry(enforce_role_surface=False)
    registry.register(ToolSpec("echo", "test", "echo", _Args, _echo))
    registry.register(ToolSpec("boom", "test", "raises", _Args, _boom))
    registry.register(ToolSpec("typed", "test", "typed", _Args, _typed))
    registry.register(ToolSpec("unimpl", "test", "unimplemented", _Args, _unimpl))
    registry.register(ToolSpec("finish", "finish", "finish", _Args, _echo, reserve_ok=True))
    return registry


def _ctx(tmp_path, **kwargs) -> ToolContext:
    kwargs.setdefault("run_dir", tmp_path / "run")
    kwargs.setdefault("role", "object_author")
    kwargs.setdefault("object_id", "obj")
    kwargs.setdefault("budget", Budget(max_calls=10, finish_reserve_calls=2))
    return ToolContext(**kwargs)


def test_full_surface_registers_every_plan_verb():
    names = set(build_registry().names())
    expected = {
        "read_observation", "read_facts", "measure", "scene_planes",
        "read_program", "write_program", "inspect_program", "build",
        "update_program", "hoist_constant",
        "fit", "look", "validate_physics", "fit_pose", "integrate",
        "export_scene", "finish",
    }
    assert expected <= names
    assert len(names) == len(expected)


def test_cp1_role_surfaces():
    registry = build_registry()
    obj = {s.name for s in registry.specs("object_author")}
    coord = {s.name for s in registry.specs("coordinator")}
    assert obj == {
        "read_observation", "read_facts", "measure", "read_program",
        "write_program", "inspect_program", "update_program", "hoist_constant",
        "build", "fit", "look", "validate_physics", "finish",
    }
    assert coord == {
        "read_observation", "read_facts", "measure", "scene_planes",
        "read_program", "inspect_program", "build", "look", "fit_pose",
        "integrate", "export_scene", "finish",
    }
    assert "fit_pose" not in obj and "write_program" not in coord


def test_verbs_outside_role_surface_are_typed_failures(tmp_path):
    registry = build_registry()
    author = _ctx(tmp_path, role="object_author", object_id="o")
    payload, _ = registry.call(author, "integrate", {})
    assert payload["error"]["kind"] == "unknown_verb"
    assert payload["error"]["detail"]["reason"] == "not_in_role_surface"

    coordinator = _ctx(tmp_path / "c", role="coordinator", object_id=None)
    payload, _ = registry.call(coordinator, "write_program", {"source": "x = 1"})
    assert payload["error"]["kind"] == "unknown_verb"
    assert "write_program" not in payload["error"]["detail"]["known"]

    # Coordinator does get integrate (typed failure, not unknown_verb, on an
    # empty run directory until P6's scene exists).
    payload, _ = registry.call(coordinator, "integrate", {})
    assert payload["error"]["kind"] == "execution_error"


def test_describe_has_schema_for_every_verb():
    described = build_registry().describe()
    assert len(described) == 17
    for entry in described:
        assert entry["input_schema"]["type"] == "object"


def test_duplicate_registration_rejected():
    registry = _registry()
    with pytest.raises(ValueError):
        registry.register(ToolSpec("echo", "test", "dup", _Args, _echo))


def test_success_emits_receipt_and_writes_trace(tmp_path):
    ctx = _ctx(tmp_path)
    payload, receipt = _registry().call(ctx, "echo", {"value": 3})
    assert payload["ok"] is True
    assert payload["data"]["value"] == 3
    assert receipt.ordinal == 0 and receipt.budget_left == 9
    lines = ctx.trace_path.read_text().splitlines()
    assert len(lines) == 1
    restored = Receipt.from_json(lines[0])
    assert restored == receipt


def test_unknown_verb_is_typed_and_counted(tmp_path):
    ctx = _ctx(tmp_path)
    payload, receipt = _registry().call(ctx, "nope", {})
    assert payload["ok"] is False
    assert payload["error"]["kind"] == "unknown_verb"
    assert receipt.budget_left == 9


def test_schema_violation_is_typed_and_forbids_extra_fields(tmp_path):
    ctx = _ctx(tmp_path)
    payload, _ = _registry().call(ctx, "echo", {"value": 1, "surprise": 2})
    assert payload["error"]["kind"] == "schema_violation"
    payload, _ = _registry().call(ctx, "echo", {"value": 0})
    assert payload["error"]["kind"] == "schema_violation"


def test_handler_exception_becomes_execution_error(tmp_path):
    payload, _ = _registry().call(_ctx(tmp_path), "boom", {})
    assert payload["ok"] is False
    assert payload["error"]["kind"] == "execution_error"
    assert "kaboom" in payload["error"]["message"]


def test_typed_failure_passes_through(tmp_path):
    payload, _ = _registry().call(_ctx(tmp_path), "typed", {})
    assert payload["error"] == {"kind": "not_found", "message": "nothing here"}


def test_not_implemented_is_typed(tmp_path):
    payload, _ = _registry().call(_ctx(tmp_path), "unimpl", {})
    assert payload["error"]["kind"] == "unimplemented"


def test_budget_exhaustion_refuses_without_going_negative(tmp_path):
    ctx = _ctx(tmp_path, budget=Budget(max_calls=2, finish_reserve_calls=0))
    assert _registry().call(ctx, "echo", {})[0]["ok"]
    assert _registry().call(ctx, "echo", {})[0]["ok"]
    payload, receipt = _registry().call(ctx, "echo", {})
    assert payload["error"]["kind"] == "budget_exhausted"
    assert receipt.budget_left == 0


def test_finish_reserve_restricts_non_export_verbs(tmp_path):
    ctx = _ctx(tmp_path, budget=Budget(max_calls=4, finish_reserve_calls=2))
    assert _registry().call(ctx, "echo", {})[0]["ok"]       # remaining 3
    assert _registry().call(ctx, "echo", {})[0]["ok"]       # remaining 2 -> reserve
    payload, _ = _registry().call(ctx, "echo", {})
    assert payload["error"]["kind"] == "finish_phase_restricted"
    payload, _ = _registry().call(ctx, "finish", {})
    assert payload["ok"] is True


def test_receipts_replay_in_order(tmp_path):
    ctx = _ctx(tmp_path)
    registry = _registry()
    calls = [{"value": 1}, {"value": 2}, {}, {"value": 4}, {}]
    verbs = ["echo", "echo", "typed", "echo", "finish"]
    for verb, args in zip(verbs, calls):
        registry.call(ctx, verb, args)
    receipts = [Receipt.from_json(line) for line in ctx.trace_path.read_text().splitlines()]
    assert [r.ordinal for r in receipts] == [0, 1, 2, 3, 4]
    assert all(r.role == "object_author" for r in receipts)
    assert [r.verb for r in receipts] == verbs
    # budget_left is non-increasing
    assert all(a.budget_left >= b.budget_left for a, b in zip(receipts, receipts[1:]))


def test_receipt_has_no_raw_arguments(tmp_path):
    ctx = _ctx(tmp_path)
    _registry().call(ctx, "echo", {"value": 7})
    line = ctx.trace_path.read_text()
    data = json.loads(line)
    assert "value" not in data  # only the digest, not the raw argument
