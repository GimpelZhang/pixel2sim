#!/usr/bin/env python3
"""Merge parallel reference shards into one runs/phase1_reference directory.

Each shard writes runs/phase1_reference/shard<N>/<asset>/ and
runs/phase1_reference/shard<N>/summary.json.  This moves the asset directories
up one level and rebuilds the aggregate summary.json.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path


def main(root: str) -> int:
    root = Path(root)
    shard_dirs = sorted(p for p in root.glob("shard*") if p.is_dir())
    if not shard_dirs:
        print(f"no shard directories under {root}")
        return 1
    entries = []
    for shard in shard_dirs:
        summary_path = shard / "summary.json"
        if summary_path.exists():
            entries.extend(json.loads(summary_path.read_text(encoding="utf-8"))
                           .get("entries", []))
        for child in sorted(shard.iterdir()):
            if not child.is_dir():
                continue
            target = root / child.name
            if target.exists():
                shutil.rmtree(target)
            shutil.move(str(child), str(target))
        shutil.rmtree(shard)
    for entry in entries:
        if entry.get("name"):
            entry["report"] = str(root / entry["name"] / "report.json")
    summary = {"out": str(root), "entries": entries,
               "passed": sum(1 for e in entries if e.get("passed")),
               "total": len(entries)}
    (root / "summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"merged {len(entries)} entries: {summary['passed']}/{summary['total']} passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else "runs/phase1_reference"))
