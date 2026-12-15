#!/usr/bin/env python3
"""Fetch NeoWorld-10K meshes/colliders for the P9 hybrid background categories.

Downloads one (or --per-category N) asset per category mapped in
``configs/quality.yaml`` hybrid.category_keywords, including part meshes and
dataset collision OBJs so ``import-neoworld`` can export them.

    P2S_RUN_NETWORK=host tools/run.sh python tools/phase4/fetch_hybrid_assets.py
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--per-category", type=int, default=1)
    parser.add_argument("--only", default=None)
    args = parser.parse_args(argv)
    from p2s.data.hf import _fetch_files, dataset_dir, load_manifest
    from p2s.quality import quality_section

    root = dataset_dir()
    manifest = {entry["object_id"]: entry for entry in load_manifest()}
    rules = quality_section("hybrid")
    categories = sorted({category
                         for values in (rules.get("category_keywords") or {}).values()
                         for category in values})
    if args.only:
        categories = [category for category in categories
                      if args.only in category]
    files: list[str] = []
    picked: dict[str, list[str]] = {}
    for category in categories:
        ids = sorted(object_id for object_id, entry in manifest.items()
                     if entry.get("category") == category)
        if not ids:
            print(f"[hybrid-fetch] {category}: no manifest entry")
            continue
        chosen = ids[:max(1, args.per_category)]
        picked[category] = chosen
        for object_id in chosen:
            entry = manifest[object_id]
            mesh = (entry.get("files") or {}).get("mesh")
            if mesh:
                files.append(mesh)
            files.extend(entry.get("parts") or [])
            files.extend(entry.get("collisions") or [])
    files = [path for path in files if path]
    print(f"[hybrid-fetch] categories={len(picked)} files={len(files)}", flush=True)
    result = _fetch_files(files, root, workers=8, label="hybrid-assets",
                          progress_every=50)
    print(json.dumps({"picked": picked, "downloaded": result["downloaded"],
                      "files": result["files"],
                      "failures": result["failures"][:5]}, indent=1))
    return 0 if not result["failures"] else 1


if __name__ == "__main__":
    sys.exit(main())
