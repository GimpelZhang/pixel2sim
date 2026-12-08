#!/usr/bin/env python3
"""P8 handover: replace program.py with program_refined.py (with a backup).

Dry-run by default; pass --apply to copy.  The autodraft is kept as
program_autodraft.py (never overwritten if it already exists).

    tools/run.sh python tools/phase2_apply_refined.py [--apply] [--objects ...]
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default="/mnt/E/pixel2sim/benchmark_p2")
    parser.add_argument("--objects", nargs="*", default=None)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    root = Path(args.root)
    ids = [json.loads(line)["object_id"] for line in
           (root / "selection.jsonl").read_text(encoding="utf-8").splitlines()
           if line.strip()]
    if args.objects:
        wanted = set(args.objects)
        ids = [object_id for object_id in ids if object_id in wanted]
    touched = []
    for object_id in ids:
        directory = root / object_id
        refined = directory / "program_refined.py"
        program = directory / "program.py"
        if not refined.exists():
            continue
        touched.append(object_id)
        if not args.apply:
            print(f"would replace {object_id}")
            continue
        backup = directory / "program_autodraft.py"
        if not backup.exists():
            shutil.copy2(program, backup)
        shutil.copy2(refined, program)
        print(f"replaced {object_id}")
    print(f"{len(touched)} object(s) {'replaced' if args.apply else 'would be replaced'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
