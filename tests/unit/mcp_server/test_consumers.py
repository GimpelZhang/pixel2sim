"""Phase 4 P7: second consumer (function-calling vs MCP) schema consistency."""

from __future__ import annotations

from p2s.mcp_server.consumers import (function_calling_specs, mcp_specs,
                                      schema_consistency)
from p2s.mcp_server.registry import build_registry


def test_both_consumers_derive_from_one_registry():
    registry = build_registry()
    for role in ("object_author", "coordinator"):
        consistency = schema_consistency(registry, role)
        assert consistency["ok"], [
            name for name, entry in consistency["verbs"].items()
            if not entry["ok"]]
        assert consistency["count"] == len(registry.specs(role))
        assert len(function_calling_specs(registry, role)) == len(
            mcp_specs(registry, role))


def test_mcp_specs_shape_matches_function_calling():
    registry = build_registry()
    function_calling = {entry["name"]: entry
                        for entry in function_calling_specs(registry,
                                                            "object_author")}
    for spec in mcp_specs(registry, "object_author"):
        assert spec["name"] in function_calling
        assert spec["description"] == function_calling[spec["name"]]["description"]
        assert "inputSchema" in spec
        assert spec["inputSchema"]["type"] == "object"
