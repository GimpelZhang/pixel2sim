"""Stratified selection of 80 Phase 1 reference assets (T1 step 3)."""

from __future__ import annotations

import json
import random
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

JOINT_TYPES = ("prismatic", "revolute", "continuous", "fixed")
JOINT_COUNT_BINS = (("0", 0, 0), ("1", 1, 1), ("2", 2, 2), ("3", 3, 3),
                    ("4-5", 4, 5), ("6+", 6, 10**6))
TYPE_QUOTA = 10
FEATURE_QUOTAS = {"drawer": 4, "door": 4, "lid": 3, "knob": 3, "mimic": 2}
FEATURES = tuple(FEATURE_QUOTAS)


def _asset_dir(dataset: Path, object_id: str) -> Path:
    return dataset / "objects" / object_id


def _read_text(path: Path, limit: int = 4_000_000) -> str:
    try:
        with path.open("rb") as fh:
            return fh.read(limit).decode("utf-8", "replace")
    except OSError:
        return ""


def build_record(entry: dict[str, Any], dataset: Path) -> dict[str, Any]:
    object_id = entry["object_id"]
    adir = _asset_dir(dataset, object_id)
    art_path = adir / "articulation.json"
    phys_path = adir / "physics.json"
    light = [art_path, phys_path, adir / "meta.json", adir / "object.urdf"]
    record: dict[str, Any] = {
        "object_id": object_id,
        "domain": entry.get("domain", ""),
        "category": entry.get("category", ""),
        "category_name": entry.get("category_name", ""),
        "joint_count": int(entry.get("joint_count") or 0),
        "light_ok": all(p.exists() and p.stat().st_size > 0 for p in light),
        "joint_types": [],
        "flags": {f: False for f in FEATURES},
        "reasons": [],
        "entry": entry,
    }
    if not record["light_ok"]:
        return record
    try:
        art = json.loads(art_path.read_text(encoding="utf-8"))
        record["joint_types"] = sorted({str(j.get("joint_type") or "").lower()
                                        for j in art.get("joints", [])} - {""})
    except (ValueError, OSError):
        record["light_ok"] = False
        return record

    haystack = " ".join([record["category"], record["category_name"], object_id]).lower()
    record["flags"]["drawer"] = "drawer" in haystack
    record["flags"]["door"] = "door" in haystack
    record["flags"]["lid"] = ("lid" in haystack) or ("cover" in haystack)
    record["flags"]["knob"] = ("knob" in haystack) or ("dial" in haystack)
    # Precise mimic detection: URDF <mimic> tags, articulation joint metadata,
    # or the dataset's mjc_mimic_solver physics path.  A raw substring search
    # over the whole JSON matches prose in every file, so it is not used.
    urdf_text = (adir / "object.urdf").read_text(encoding="utf-8", errors="replace")
    phys_text = phys_path.read_text(encoding="utf-8", errors="replace").lower()
    meta_mimic = any("mimic" in json.dumps(j.get("metadata") or {}).lower()
                     for j in art.get("joints", []))
    record["flags"]["mimic"] = ("<mimic" in urdf_text
                                or "mjc_mimic_solver" in phys_text
                                or meta_mimic)
    return record


def select(records: list[dict[str, Any]], n: int = 80, seed: int = 0) -> dict[str, Any]:
    candidates = [r for r in records if r["light_ok"]]
    if len(candidates) < n:
        raise ValueError(f"only {len(candidates)} assets have complete light files, need {n}")

    rng = random.Random(seed)
    selected: dict[str, dict[str, Any]] = {}

    def add(rec: dict[str, Any], reason: str) -> None:
        rec["reasons"].append(reason)
        selected.setdefault(rec["object_id"], rec)

    def count(pred) -> int:
        return sum(1 for r in selected.values() if pred(r))

    # 1. joint-type coverage: at least 10 assets per type, or all that exist.
    type_available = {jt: sum(1 for r in candidates if jt in r["joint_types"]) for jt in JOINT_TYPES}
    type_quota = {jt: min(TYPE_QUOTA, type_available[jt]) for jt in JOINT_TYPES}
    for jt in JOINT_TYPES:
        order = sorted((r for r in candidates if jt in r["joint_types"]),
                       key=lambda r: (-r["joint_count"], r["object_id"]))
        for rec in order:
            if count(lambda r, jt=jt: jt in r["joint_types"]) >= type_quota[jt]:
                break
            add(rec, f"joint_type:{jt}")

    # 2. joint-count bins, each represented (0-joint assets are useful rigid refs).
    for name, lo, hi in JOINT_COUNT_BINS:
        avail = [r for r in candidates if lo <= r["joint_count"] <= hi]
        if not avail:
            continue
        if any(lo <= r["joint_count"] <= hi for r in selected.values()):
            continue
        pick = sorted(avail, key=lambda r: (-r["joint_count"], r["object_id"]))[0]
        add(pick, f"joint_count:{name}")

    # 3. required object archetypes.
    feature_available = {f: sum(1 for r in candidates if r["flags"][f]) for f in FEATURES}
    for feature in FEATURES:
        avail = [r for r in candidates if r["flags"][feature]]
        quota = min(FEATURE_QUOTAS[feature], len(avail))
        order = sorted(avail, key=lambda r: (-r["joint_count"], r["object_id"]))
        for rec in order:
            if count(lambda r, f=feature: r["flags"][f]) >= quota:
                break
            add(rec, f"feature:{feature}")

    # 4. every domain at least once.
    by_domain: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rec in candidates:
        by_domain[rec["domain"]].append(rec)
    for domain in sorted(by_domain):
        if any(r["domain"] == domain for r in selected.values()):
            continue
        pool = sorted(by_domain[domain], key=lambda r: r["object_id"])
        add(pool[0], f"domain:{domain}")

    # 5. fill remaining slots proportional to domain sizes, seeded.
    domain_total = {d: len(v) for d, v in by_domain.items()}
    grand_total = sum(domain_total.values())
    remaining = n - len(selected)
    if remaining < 0:
        raise ValueError(f"required coverage already exceeds n={n} ({len(selected)})")
    quotas = {d: remaining * domain_total[d] / grand_total for d in by_domain}
    alloc = {d: int(q) for d, q in quotas.items()}
    leftovers = remaining - sum(alloc.values())
    for d, _ in sorted(quotas.items(), key=lambda kv: (-(kv[1] - int(kv[1])), kv[0]))[:leftovers]:
        alloc[d] += 1

    for domain in sorted(by_domain):
        need = alloc[domain]
        if need <= 0:
            continue
        pool = sorted((r for r in by_domain[domain] if r["object_id"] not in selected),
                      key=lambda r: r["object_id"])
        take = min(need, len(pool))
        for rec in rng.sample(pool, take):
            add(rec, f"fill:{domain}")

    # If some domains were exhausted, top up from any remaining candidate.
    if len(selected) < n:
        pool = sorted((r for r in candidates if r["object_id"] not in selected),
                      key=lambda r: r["object_id"])
        for rec in rng.sample(pool, min(n - len(selected), len(pool))):
            add(rec, "fill:exhausted-domain")

    if len(selected) != n:
        raise ValueError(f"selected {len(selected)} assets, expected {n}")

    chosen = sorted(selected.values(), key=lambda r: r["object_id"])
    coverage = {
        "joint_types": {jt: sum(1 for r in chosen if jt in r["joint_types"])
                        for jt in JOINT_TYPES},
        "joint_types_available": type_available,
        "joint_count_bins": {name: sum(1 for r in chosen if lo <= r["joint_count"] <= hi)
                             for name, lo, hi in JOINT_COUNT_BINS},
        "features": {f: sum(1 for r in chosen if r["flags"][f]) for f in FEATURES},
        "domains": dict(sorted(Counter(r["domain"] for r in chosen).items())),
        "domains_available": dict(sorted(Counter(r["domain"] for r in candidates).items())),
    }

    # Hard assertions mirroring the plan's completion criteria.  Other strata
    # can pull extra assets into a group, so every check is a lower bound.
    for jt in JOINT_TYPES:
        if coverage["joint_types"][jt] < type_quota[jt]:
            raise AssertionError(f"joint type {jt}: {coverage['joint_types'][jt]} "
                                 f"< quota {type_quota[jt]}")
    for name, lo, hi in JOINT_COUNT_BINS:
        if any(lo <= r["joint_count"] <= hi for r in candidates) and coverage["joint_count_bins"][name] == 0:
            raise AssertionError(f"joint-count bin {name} missing")
    for f in FEATURES:
        need = min(FEATURE_QUOTAS[f], feature_available[f])
        if coverage["features"][f] < need:
            raise AssertionError(f"feature {f}: {coverage['features'][f]} < quota {need}")
    missing_domains = [d for d in coverage["domains_available"] if coverage["domains"][d] == 0]
    if missing_domains:
        raise AssertionError(f"domains missing: {missing_domains}")

    samples = []
    for rec in chosen:
        row = dict(rec["entry"])
        row["joint_types"] = rec["joint_types"]
        row["flags"] = rec["flags"]
        row["sample_reasons"] = rec["reasons"]
        samples.append(row)
    return {"samples": samples, "coverage": coverage,
            "type_quota": type_quota, "n": len(samples)}


def write_samples(samples: list[dict[str, Any]], out: str | Path) -> Path:
    path = Path(out)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for row in samples:
            fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return path
