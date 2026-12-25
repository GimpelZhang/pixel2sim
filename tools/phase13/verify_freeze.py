#!/usr/bin/env python3
"""Phase 13 P0/P5: verify the 9-file frozen manifest (with amendments log).

Compares current file hashes against ``docs/phase13/p0_freeze.json``; if the
manifest records justified amendments (``amendments``), both the original P0
hash and the amended hash are checked and reported.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _resolve(key: str) -> Path:
    p = Path(key)
    return p if p.is_absolute() else ROOT / key


def main() -> int:
    manifest = json.loads((ROOT / "docs" / "phase13" / "p0_freeze.json")
                          .read_text(encoding="utf-8"))
    files = manifest.get("files") or {}
    amendments = manifest.get("amendments") or {}
    results = {}
    ok = True
    for rel, expected in files.items():
        current = sha(_resolve(rel))
        if current == expected:
            results[rel] = {"ok": True, "hash": current, "status": "unchanged"}
            continue
        amend = (amendments.get(rel) or {})
        if amend.get("current_hash") == current:
            results[rel] = {"ok": True, "hash": current, "status": "amended",
                            "reason": amend.get("reason")}
        else:
            results[rel] = {"ok": False, "hash": current,
                            "expected": expected, "status": "changed"}
            ok = False
    out = {"ok": ok, "files": results,
           "n_files": len(files), "n_amended": sum(
               1 for r in results.values() if r.get("status") == "amended")}
    out_path = ROOT / "docs" / "phase13" / "freeze_verify.json"
    out_path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=1))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
