#!/usr/bin/env python3
"""Phase 10 P0: deduplicated model-call receipt counting (resume-safe).

Long runners resumed after a native crash or watchdog timeout may append the
same logical model call again.  Counts and budget breakers use the dedup key
``(object_id, round, role, call_seq)`` and report raw/duplicate line counts
for audit.  See ``docs/phase10/runner_norm.md`` §2.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


def _dedup_key(record: dict[str, Any], line_no: int) -> tuple[Any, ...]:
    if all(k in record for k in ("object_id", "round", "role", "call_seq")):
        return ("key", str(record["object_id"]), int(record["round"]),
                str(record["role"]), int(record["call_seq"]))
    payload = json.dumps(
        {k: record.get(k) for k in ("timestamp", "ts", "role", "model", "object_id", "round")},
        sort_keys=True, ensure_ascii=False)
    return ("hash", hashlib.sha256(payload.encode("utf-8")).hexdigest())


def read_receipts(path: str | Path) -> list[dict[str, Any]]:
    path = Path(path)
    out: list[dict[str, Any]] = []
    if not path.exists():
        return out
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict):
            out.append({"record": record, "line_no": line_no})
    return out


def count_receipts(run_dir: str | Path) -> dict[str, Any]:
    """Deduplicated call count for one run directory."""
    path = Path(run_dir) / "traces" / "tool_receipts.jsonl"
    rows = read_receipts(path)
    seen: set[tuple[Any, ...]] = set()
    by_role: dict[str, int] = {}
    unique = 0
    duplicates = 0
    for row in rows:
        key = _dedup_key(row["record"], row["line_no"])
        if key in seen:
            duplicates += 1
            continue
        seen.add(key)
        unique += 1
        role = str(row["record"].get("role") or "unknown")
        by_role[role] = by_role.get(role, 0) + 1
    return {
        "receipts_file": str(path),
        "raw_lines": len(rows),
        "unique_calls": unique,
        "duplicate_lines": duplicates,
        "by_role": by_role,
        "dedup_key": ["object_id", "round", "role", "call_seq"],
    }


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir")
    args = parser.parse_args(argv)
    print(json.dumps(count_receipts(args.run_dir), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
