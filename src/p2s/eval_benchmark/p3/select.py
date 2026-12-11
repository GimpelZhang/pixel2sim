"""Phase 3 test-set selection (P3).

Selects 20 unseen NeoWorld-10K objects, stratified per the plan:
revolute >= 6, prismatic >= 6, rigid >= 3, Link count <= 8, at least 8 domains.
Assets already used by Phase 1/2 (the 80 reference samples and the 30 (+15
candidate) benchmark objects) are excluded.
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

DEFAULT_DATA_ROOT = Path("/mnt/E/pixel2sim")
DATASET = Path("datasets/NeoWorld-10K")


def _used_ids(data_root: Path) -> set[str]:
    root = data_root / DATASET
    used: set[str] = set()
    samples = root / "phase1_samples.jsonl"
    if samples.exists():
        for line in samples.read_text(encoding="utf-8").splitlines():
            if line.strip():
                used.add(json.loads(line)["object_id"])
    for selection in (data_root / "benchmark_p2" / "selection.jsonl",
                      data_root / "benchmark_p2" / "selection_before_replacement.jsonl"):
        if selection.exists():
            for line in selection.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    used.add(json.loads(line)["object_id"])
    benchmark = data_root / "benchmark_p2"
    if benchmark.is_dir():
        used.update(p.name for p in benchmark.iterdir() if p.is_dir())
    return used


def _candidate(root: Path, entry: dict[str, Any]) -> dict[str, Any] | None:
    annotation_rel = (entry.get("files") or {}).get("annotations")
    if not annotation_rel:
        return None
    annotation_path = root / annotation_rel
    if not annotation_path.exists():
        return None
    annotation = json.loads(annotation_path.read_text(encoding="utf-8"))
    joints = annotation.get("joints") or []
    links = annotation.get("links") or []
    types = sorted({j.get("joint_type") for j in joints if j.get("joint_type")})
    return {
        "object_id": entry["object_id"],
        "category": entry.get("category"),
        "category_name": entry.get("category_name"),
        "domain": entry.get("domain"),
        "family": entry.get("family"),
        "subfamily": entry.get("subfamily"),
        "link_count": len(links),
        "joint_count": len(joints),
        "joint_types": types,
        "no_joint": not joints,
        "annotation": annotation_rel,
        "renders": entry.get("renders") or {},
        "parts": entry.get("parts") or [],
        "mesh": (entry.get("files") or {}).get("mesh"),
    }


def _pick(candidates: list[dict[str, Any]], chosen: list[dict[str, Any]],
          predicate, quota: int) -> None:
    while quota > 0:
        taken = {x["object_id"] for x in chosen}
        available = [c for c in candidates
                     if c["object_id"] not in taken and predicate(c)]
        if not available:
            return
        domains = {c["domain"] for c in chosen}
        available.sort(key=lambda c: (c["domain"] in domains, c["object_id"]))
        chosen.append(available[0])
        quota -= 1


def select_testset(data_root: str | Path = DEFAULT_DATA_ROOT, n: int = 20,
                   seed: int = 0) -> dict[str, Any]:
    data_root = Path(data_root)
    root = data_root / DATASET
    used = _used_ids(data_root)
    rng = random.Random(seed)
    candidates: list[dict[str, Any]] = []
    for line in (root / "manifest.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        entry = json.loads(line)
        if entry["object_id"] in used:
            continue
        candidate = _candidate(root, entry)
        if candidate is None or candidate["link_count"] > 8:
            continue
        candidates.append(candidate)
    candidates.sort(key=lambda c: c["object_id"])

    chosen: list[dict[str, Any]] = []
    _pick(candidates, chosen, lambda c: "revolute" in c["joint_types"], 6)
    _pick(candidates, chosen, lambda c: "prismatic" in c["joint_types"], 6)
    _pick(candidates, chosen, lambda c: c["no_joint"], 3)
    _pick(candidates, chosen, lambda c: True, max(0, n - len(chosen)))
    # Domain coverage: replace a duplicate-domain pick when still short of 8.
    while len({c["domain"] for c in chosen}) < 8 and len(chosen) >= n:
        taken = {x["object_id"] for x in chosen}
        missing = [c for c in candidates if c["object_id"] not in taken]
        if not missing:
            break
        counts: dict[str, int] = {}
        for c in chosen:
            counts[c["domain"]] = counts.get(c["domain"], 0) + 1
        duplicate = next((c for c in reversed(chosen) if counts.get(c["domain"], 0) > 1), None)
        if duplicate is None:
            break
        have = {x["domain"] for x in chosen}
        missing.sort(key=lambda c: (c["domain"] in have, c["object_id"]))
        chosen.remove(duplicate)
        chosen.append(missing[0])

    chosen = chosen[:n]
    summary = {
        "seed": seed, "n": len(chosen),
        "domains": len({c["domain"] for c in chosen}),
        "revolute": sum("revolute" in c["joint_types"] for c in chosen),
        "prismatic": sum("prismatic" in c["joint_types"] for c in chosen),
        "rigid": sum(c["no_joint"] for c in chosen),
        "max_links": max((c["link_count"] for c in chosen), default=0),
        "excluded_used": len(used),
        "candidates": len(candidates),
        "seed_tie": {c["object_id"]: round(rng.random(), 6) for c in chosen},
    }
    return {"summary": summary, "objects": chosen}


def write_selection(result: dict[str, Any], path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for record in result["objects"]:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    (path.parent / "selection_summary.json").write_text(
        json.dumps(result["summary"], indent=2) + "\n", encoding="utf-8")
    return path
