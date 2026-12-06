"""Verify downloaded sample files against manifest.jsonl (T1 step 5)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

SKIP_SUFFIXES = (".usdz", ".blend")


def expected_paths(entry: dict[str, Any]) -> list[str]:
    paths = [p for p in entry.get("files", {}).values() if isinstance(p, str)]
    paths += list(entry.get("parts") or [])
    paths += list(entry.get("collisions") or [])
    paths += list((entry.get("renders") or {}).values())
    out, seen = [], set()
    for p in paths:
        if p.lower().endswith(SKIP_SUFFIXES) or p in seen:
            continue
        seen.add(p)
        out.append(p)
    return out


def actual_paths(dataset: Path, object_id: str) -> set[str]:
    root = dataset / "objects" / object_id
    if not root.is_dir():
        return set()
    out = set()
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(dataset).as_posix()
        if "/.cache/" in "/" + rel:
            continue
        out.add(rel)
    return out


def verify(dataset: str | Path, samples: list[dict[str, Any]]) -> dict[str, Any]:
    dataset = Path(dataset)
    failures: list[dict[str, Any]] = []
    for entry in samples:
        oid = entry["object_id"]
        expected = expected_paths(entry)
        actual = actual_paths(dataset, oid)
        missing = [p for p in expected if p not in actual]
        empty = [p for p in expected if p in actual
                 and (dataset / p).stat().st_size == 0]
        extra = sorted(actual - set(expected))
        if missing or empty or extra:
            failures.append({"object_id": oid, "missing": missing, "empty": empty,
                             "extra": extra})
    complete = len(samples) - len(failures)
    return {"assets": len(samples), "complete": complete, "failures": failures,
            "ok": complete == len(samples)}
