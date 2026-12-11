"""``python -m p2s.mcp_server``: list the verb surface or serve it over MCP.

    python -m p2s.mcp_server --list
    python -m p2s.mcp_server --serve --run-dir /mnt/E/pixel2sim/runs_p3/<run> \
        --role object_author --object <object_id>

``--list`` prints every registered verb with its strict input schema and does not
need FastMCP installed.  ``--serve`` starts a stdio MCP server.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from p2s.mcp_server.registry import Budget, ToolContext, build_registry


def _budget_defaults(role: str) -> tuple[int, int]:
    from p2s.agents.llm_client import load_agent_config

    config = load_agent_config()
    agents = config.get("agents") or {}
    entry = agents.get("scene_coordinator" if role == "coordinator" else "object_author", {})
    budget = entry.get("budget") or {}
    return int(budget.get("max_calls", 64 if role == "coordinator" else 24)), \
        int(budget.get("finish_reserve_calls", 8 if role == "coordinator" else 4))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Phase 3 FastMCP tool surface")
    parser.add_argument("--list", action="store_true",
                        help="print every registered verb and its input schema")
    parser.add_argument("--serve", action="store_true", help="serve over stdio MCP")
    parser.add_argument("--run-dir", default=None)
    parser.add_argument("--role", default=None,
                        choices=["coordinator", "object_author"])
    parser.add_argument("--object", default=None)
    parser.add_argument("--evidence-source", default="perceived",
                        choices=["perceived", "gt"])
    parser.add_argument("--max-calls", type=int, default=None)
    parser.add_argument("--finish-reserve", type=int, default=None)
    args = parser.parse_args(argv)

    registry = build_registry()

    if args.list or not args.serve:
        print(json.dumps({"name": "p2s-phase3", "role": args.role,
                          "verbs": registry.describe(args.role)},
                         indent=2, ensure_ascii=False))
        return 0

    if not args.run_dir:
        parser.error("--serve requires --run-dir")
    role = args.role or "object_author"
    max_calls, reserve = _budget_defaults(role)
    ctx = ToolContext(
        run_dir=Path(args.run_dir),
        role=role,
        object_id=args.object,
        evidence_source=args.evidence_source,
        budget=Budget(args.max_calls if args.max_calls is not None else max_calls,
                      args.finish_reserve if args.finish_reserve is not None else reserve),
    )
    ctx.ensure_dirs()
    from p2s.mcp_server.server import build_server

    server = build_server(ctx, registry)
    server.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
