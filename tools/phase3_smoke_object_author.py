#!/usr/bin/env python3
"""Phase 3 P5 smoke: run the real Object Author on one prepared dev object."""

from __future__ import annotations

import argparse
import json
import sys

from p2s.agents.object_author import ObjectAuthor
from p2s.mcp_server.registry import Budget


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--object-id", required=True)
    parser.add_argument("--evidence", default="perceived", choices=["perceived", "gt"])
    parser.add_argument("--max-calls", type=int, default=None)
    parser.add_argument("--finish-reserve", type=int, default=None)
    args = parser.parse_args(argv)
    budget = None
    if args.max_calls is not None:
        budget = Budget(args.max_calls,
                        args.finish_reserve if args.finish_reserve is not None
                        else min(2, args.max_calls))
    author = ObjectAuthor(args.run_dir, args.object_id,
                          evidence_source=args.evidence, budget=budget)
    summary = author.run()
    print(json.dumps(summary, indent=2))
    return 0 if summary.get("finished") else 1


if __name__ == "__main__":
    sys.exit(main())
