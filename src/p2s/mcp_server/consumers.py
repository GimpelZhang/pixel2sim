"""Second consumer projection of the tool registry (Phase 4 P7).

The same registry drives (a) the in-process function-calling loop (Anthropic
``tools`` entries) and (b) the external MCP transport.  Both projections are
derived from the pydantic input model; this module produces the MCP view and a
schema-consistency report used by the snapshot test.
"""

from __future__ import annotations

from typing import Any

from p2s.mcp_server.registry import ToolRegistry


def _normalize_schema(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _normalize_schema(item) for key, item in value.items()
                if key != "title"}
    if isinstance(value, list):
        return [_normalize_schema(item) for item in value]
    return value


def function_calling_specs(registry: ToolRegistry, role: str) -> list[dict[str, Any]]:
    return registry.tool_definitions(role)


def mcp_specs(registry: ToolRegistry, role: str) -> list[dict[str, Any]]:
    out = []
    for spec in registry.specs(role):
        out.append({
            "name": spec.name,
            "description": spec.description,
            "inputSchema": _normalize_schema(spec.input_model.model_json_schema()),
        })
    return out


def schema_consistency(registry: ToolRegistry, role: str) -> dict[str, Any]:
    function_calling = {entry["name"]: _normalize_schema(entry["input_schema"])
                        for entry in function_calling_specs(registry, role)}
    mcp = {entry["name"]: entry["inputSchema"] for entry in mcp_specs(registry, role)}
    names = sorted(set(function_calling) | set(mcp))
    per_verb = {}
    ok = True
    for name in names:
        same = function_calling.get(name) == mcp.get(name)
        ok = ok and same
        per_verb[name] = {"ok": same,
                          "function_calling": function_calling.get(name),
                          "mcp": mcp.get(name)}
    return {"ok": ok, "verbs": per_verb, "role": role,
            "count": len(names)}
