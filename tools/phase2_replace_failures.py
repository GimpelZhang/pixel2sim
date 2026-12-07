#!/usr/bin/env python3
"""P4 step 4: replace benchmark objects whose drafted initial IoU is < 0.50.

Reads the current selection, the initial-IoU results for it and for the
replacement pool, and writes a new manifest.  Replacements prefer the same
domain, then the same joint type, then the highest initial IoU.
"""

from __future__ import annotations

import argparse
import json
import shutil
from collections import Counter
from pathlib import Path


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default="/mnt/E/pixel2sim/benchmark_p2")
    parser.add_argument("--threshold", type=float, default=0.50)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    root = Path(args.root)
    selection = [json.loads(line) for line in (root / "selection.jsonl").read_text(
        encoding="utf-8").splitlines() if line.strip()]
    pool = [json.loads(line) for line in (root / "unused.jsonl").read_text(
        encoding="utf-8").splitlines() if line.strip()]
    iou = load_json(root / "initial_iou.json")
    pool_iou_path = root / "initial_iou_pool.json"
    pool_iou = load_json(pool_iou_path) if pool_iou_path.exists() else {}

    def score(item, table):
        return float(table.get(item["object_id"], {}).get("mean_iou", 0.0))

    failed = [c for c in selection if score(c, iou) < args.threshold]
    kept = [c for c in selection if score(c, iou) >= args.threshold]
    used = {c["object_id"] for c in kept}
    replacements = []
    print(f"failed {len(failed)}: {[c['object_id'] for c in failed]}")
    for bad in failed:
        candidates = [p for p in pool if p["object_id"] not in used
                      and score(p, pool_iou) >= args.threshold]
        candidates.sort(key=lambda p: (
            p["domain"] != bad["domain"],
            not bool(set(p["joint_types"]) & set(bad["joint_types"])),
            -score(p, pool_iou),
            p["category_name"].lower()))
        if not candidates:
            print(f"  no replacement for {bad['object_id']}")
            continue
        pick = dict(candidates[0])
        pick["selection_reason"] = f"replacement_for:{bad['object_id']}"
        used.add(pick["object_id"])
        replacements.append(pick)
        print(f"  {bad['object_id']} -> {pick['object_id']} "
              f"(iou={score(pick, pool_iou):.3f}, domain={pick['domain']})")

    new = kept + replacements
    # Fill if a replacement was impossible.
    for candidate in sorted(pool, key=lambda p: (-score(p, pool_iou),
                                                 p["category_name"].lower())):
        if len(new) >= len(selection):
            break
        if candidate["object_id"] in used or score(candidate, pool_iou) < args.threshold:
            continue
        item = dict(candidate)
        item["selection_reason"] = "replacement_fill"
        used.add(item["object_id"])
        new.append(item)

    joint = Counter()
    for c in new:
        for t in c["joint_types"]:
            joint[t] += 1
    domains = {c["domain"] for c in new}
    coverage = {"selected": len(new), "domains": len(domains),
                "prismatic": joint.get("prismatic", 0),
                "revolute": joint.get("revolute", 0),
                "no_joint": sum(1 for c in new if c["no_joint"])}
    criteria = {"count": len(new) >= len(selection),
                "domains": len(domains) >= 12,
                "prismatic": joint.get("prismatic", 0) >= 8,
                "revolute": joint.get("revolute", 0) >= 10,
                "no_joint": coverage["no_joint"] >= 1,
                "unique": len({c["object_id"] for c in new}) == len(new)}
    print(json.dumps({"coverage": coverage, "criteria": criteria}, indent=2))
    if args.write and all(criteria.values()):
        backup = root / "selection_before_replacement.jsonl"
        shutil.copy2(root / "selection.jsonl", backup)
        (root / "selection.jsonl").write_text(
            "\n".join(json.dumps(c, ensure_ascii=False) for c in new) + "\n",
            encoding="utf-8")
        print(f"wrote {root/'selection.jsonl'} (backup {backup})")
    return 0 if all(criteria.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
