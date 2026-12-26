"""Phase 4 P7: generation credential, oversized records, malicious cases."""

from __future__ import annotations

from pathlib import Path

from p2s.mcp_server.registry import (Budget, StrictModel, ToolContext,
                                     ToolRegistry, ToolResult, ToolSpec,
                                     build_registry)


def _ctx(tmp_path: Path, **kwargs) -> ToolContext:
    kwargs.setdefault("run_dir", tmp_path / "run")
    kwargs.setdefault("role", "object_author")
    kwargs.setdefault("object_id", "obj")
    kwargs.setdefault("budget", Budget(max_calls=10, finish_reserve_calls=0))
    return ToolContext(**kwargs)


def test_finish_requires_matching_generation(tmp_path):
    registry = build_registry()
    ctx = _ctx(tmp_path, generation_id="abcd1234", require_generation=True)
    payload, _ = registry.call(ctx, "finish", {"summary": "done"})
    assert payload["error"]["kind"] == "credential_missing"
    payload, _ = registry.call(ctx, "finish", {"summary": "done",
                                               "generation_id": "wrong"})
    assert payload["error"]["kind"] == "generation_mismatch"
    payload, _ = registry.call(ctx, "finish", {"summary": "done",
                                               "generation_id": "abcd1234"})
    assert payload["ok"]
    assert (tmp_path / "run" / "objects" / "obj" / "report.json").exists()


class _BigInput(StrictModel):
    pass


def _big(_ctx, _args):
    return ToolResult(data={"blob": "x" * 1000})


def test_oversized_record_is_refused(tmp_path):
    registry = ToolRegistry(enforce_role_surface=False)
    registry.register(ToolSpec("big", "test", "big record", _BigInput, _big))
    ctx = _ctx(tmp_path, max_record_bytes=100)
    payload, receipt = registry.call(ctx, "big", {})
    assert payload["error"]["kind"] == "record_too_large"
    assert receipt.error["kind"] == "record_too_large"


def test_write_program_rejects_unsafe_source_with_typed_error(tmp_path):
    registry = build_registry()
    ctx = _ctx(tmp_path)
    payload, _ = registry.call(ctx, "write_program",
                               {"source": "import os\nos.system('true')\n"})
    assert payload["error"]["kind"] == "ast_violation"
    assert not (tmp_path / "run" / "objects" / "obj" / "program.py").exists()


def test_write_program_invalidates_stale_artifacts(tmp_path, monkeypatch):
    import p2s.mcp_server.tools_program as tp

    class _Admission:
        inspection = {"ok": True, "imports": [], "errors": []}
        stages = [{"stage": "receipt", "ok": True}]

    monkeypatch.setattr(tp, "admit_source",
                        lambda source, execute=True: _Admission())
    registry = build_registry()
    ctx = _ctx(tmp_path)
    obj_dir = tmp_path / "run" / "objects" / "obj"
    obj_dir.mkdir(parents=True)
    for name in ("spec.json", "build_status.json", "object.xml",
                 "object.urdf", "physics.json", "report.json",
                 "export_findings.json"):
        (obj_dir / name).write_text("{}", encoding="utf-8")
    payload, _ = registry.call(ctx, "write_program", {"source": "x = 1"})
    assert payload["ok"] is True, payload
    assert payload["data"]["invalidated"]
    for name in ("spec.json", "build_status.json", "object.xml",
                 "object.urdf", "physics.json", "report.json",
                 "export_findings.json"):
        assert not (obj_dir / name).exists(), name
    assert (obj_dir / "program.py").exists()
