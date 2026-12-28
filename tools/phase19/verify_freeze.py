#!/usr/bin/env python3
"""Phase 19 P0/P5: verify the 9-file frozen manifest (with amendments log)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _resolve(key: str) -> Path:
    p = Path(key)
    if p.is_absolute():
        return p
    repo = ROOT / key
    if repo.exists():
        return repo
    data = Path("/mnt/E/pixel2sim") / key
    if data.exists():
        return data
    return repo


def main() -> int:
    manifest = json.loads((ROOT / "docs" / "phase19" / "p0_freeze.json")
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
    attached = manifest.get("attached_files") or {}
    attached_results = {}
    for rel, expected in attached.items():
        current = sha(_resolve(rel))
        if current == expected:
            attached_results[rel] = {"ok": True, "hash": current,
                                     "status": "unchanged"}
        elif (amendments.get(rel) or {}).get("current_hash") == current:
            attached_results[rel] = {"ok": True, "hash": current,
                                     "status": "amended",
                                     "reason": amendments[rel].get("reason")}
        else:
            attached_results[rel] = {"ok": False, "hash": current,
                                     "expected": expected,
                                     "status": "changed"}
            ok = False
    out = {"ok": ok, "files": results, "attached_files": attached_results,
           "n_files": len(files), "n_amended": sum(
               1 for r in results.values() if r.get("status") == "amended")}
    out_path = ROOT / "docs" / "phase19" / "freeze_verify.json"
    out_path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=1))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
