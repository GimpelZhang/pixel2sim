"""Benchmark object selection for Phase 2 (P3 step 1).

Criteria, in priority order:

1. Link count <= 4 and no joint-level unresolved-mechanism marker.
2. At least 12 of the 19 domains represented.
3. At least 8 prismatic-joint objects, 10 revolute-joint objects, 1 no-joint.
4. Remaining places filled by category name in alphabetical order.

Dataset fact (2026-12-07): the 80 reference assets carry 2896 per-joint
mechanism entries, all with status "prior"; the 87 "unresolved" entries are
object-level mechanism checklists that name no joint.  Applying the literal
joint-level rule therefore excludes nothing; the check below is written so a
future dataset that does mark a joint unresolved will exclude that asset.
"""

from __future__ import annotations

import json
import os
import random
from collections import Counter
from pathlib import Path
from typing import Any

DEFAULT_DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
DATASET = Path("datasets/NeoWorld-10K")


def _joint_unresolved(joint: dict[str, Any]) -> bool:
    meta = joint.get("metadata") or {}
    return (meta.get("status") == "unresolved"
            or joint.get("resolution_status") == "unresolved"
            or meta.get("resolution_status") == "unresolved")


def load_candidates(data_root: Path) -> list[dict[str, Any]]:
    root = Path(data_root) / DATASET
    samples_path = root / "phase1_samples.jsonl"
    rows = [json.loads(line) for line in samples_path.read_text(encoding="utf-8").splitlines()
            if line.strip()]
    out = []
    for row in rows:
        annotation = json.loads((root / row["files"]["annotations"]).read_text(encoding="utf-8"))
        joints = annotation.get("joints", [])
        links = annotation.get("links", [])
        types = sorted({j.get("joint_type") for j in joints if j.get("joint_type")})
        axis_observed = bool(joints) and all(
            ((j.get("evidence") or {}).get("axis") or {}).get("status") == "observed"
            for j in joints)
        out.append({
            "object_id": row["object_id"],
            "category": row["category"],
            "category_name": row["category_name"],
            "domain": row["domain"],
            "link_count": len(links),
            "joint_count": len(joints),
            "joint_types": types,
            "no_joint": not joints,
            "axis_evidence": "observed" if axis_observed else "design_prior",
            "unresolved_joint": any(_joint_unresolved(j) for j in joints),
            "annotation": row["files"]["annotations"],
            "renders": row.get("renders", {}),
        })
    return out


def select_objects(data_root: str | Path | None = None, n: int = 30,
                   seed: int = 0) -> dict[str, Any]:
    data_root = Path(data_root) if data_root else DEFAULT_DATA_ROOT
    candidates = [c for c in load_candidates(data_root)
                  if c["link_count"] <= 4 and not c["unresolved_joint"]]
    # Deterministic order; the seed only shuffles ties with identical keys.
    rng = random.Random(seed)
    tie = {c["object_id"]: rng.random() for c in candidates}

    def sort_key(c: dict[str, Any], prefer_new_domain: bool = True):
        # p2s_design suggestion (2026-12-07): observed joint axes first, since
        # those programs are easier to write correctly.
        return (0 if (not prefer_new_domain or c["domain"] not in domains) else 1,
                0 if c["axis_evidence"] == "observed" else 1,
                c["category_name"].lower(), tie[c["object_id"]], c["object_id"])

    domains: set[str] = set()
    selected: list[dict[str, Any]] = []
    selected_ids: set[str] = set()

    def add(c: dict[str, Any], reason: str) -> None:
        if c["object_id"] in selected_ids:
            return
        c = dict(c)
        c["selection_reason"] = reason
        selected.append(c)
        selected_ids.add(c["object_id"])
        domains.add(c["domain"])

    def pick_until(predicate, count: int, reason: str) -> None:
        while sum(1 for c in selected if predicate(c)) < count:
            pool = [c for c in candidates
                    if c["object_id"] not in selected_ids and predicate(c)]
            if not pool:
                return
            add(min(pool, key=sort_key), reason)

    pick_until(lambda c: c["no_joint"], 1, "no_joint")
    pick_until(lambda c: "prismatic" in c["joint_types"], 8, "prismatic")
    pick_until(lambda c: "revolute" in c["joint_types"], 10, "revolute")
    while len(domains) < 12 and len(selected) < n:
        pool = [c for c in candidates
                if c["object_id"] not in selected_ids and c["domain"] not in domains]
        if not pool:
            break
        add(min(pool, key=lambda c: sort_key(c, prefer_new_domain=False)), "domain_coverage")
    while len(selected) < n:
        pool = [c for c in candidates if c["object_id"] not in selected_ids]
        if not pool:
            break
        add(min(pool, key=sort_key), "fill_alphabetical")

    joint_counter = Counter()
    for c in selected:
        for t in c["joint_types"]:
            joint_counter[t] += 1
    coverage = {
        "selected": len(selected),
        "domains": len(domains),
        "prismatic_objects": joint_counter.get("prismatic", 0),
        "revolute_objects": joint_counter.get("revolute", 0),
        "no_joint_objects": sum(1 for c in selected if c["no_joint"]),
        "candidates": len(candidates),
    }
    return {"objects": selected, "coverage": coverage,
            "criteria_met": {
                "count": len(selected) >= n,
                "domains": len(domains) >= 12,
                "prismatic": joint_counter.get("prismatic", 0) >= 8,
                "revolute": joint_counter.get("revolute", 0) >= 10,
                "no_joint": coverage["no_joint_objects"] >= 1,
            }}


def write_manifest(result: dict[str, Any], path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for obj in result["objects"]:
            fh.write(json.dumps(obj, ensure_ascii=False) + "\n")
    return path
