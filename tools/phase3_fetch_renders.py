#!/usr/bin/env python3
"""Phase 3 P2: download the render images for every NeoWorld-10K asset.

Run with network access, ideally inside the container:

    P2S_RUN_NETWORK=host tools/run.sh python tools/phase3_fetch_renders.py

Already-present files are skipped.  Progress lines keep the watchdog's stall
detector informed.  A JSON report is written to
``$P2S_DATA_ROOT/runs_p3/p2_fetch_renders.json``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from p2s.data.hf import DEFAULT_DATA_ROOT, dataset_dir, fetch_renders


def main() -> int:
    result = fetch_renders()
    out = Path(DEFAULT_DATA_ROOT) / "runs_p3" / "p2_fetch_renders.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    missing = [f for f in result["failures"]]
    print(f"renders: {result['downloaded']}/{result['files']} ok, "
          f"{len(missing)} failures -> {out}")
    if missing:
        for item in missing[:20]:
            print(f"  FAIL {item['file']}: {item['error']}", file=sys.stderr)
    rendered = sum(1 for _ in dataset_dir().glob("objects/*/renders/front.png"))
    print(f"assets with renders: {rendered}")
    return 0 if not missing else 1


if __name__ == "__main__":
    sys.exit(main())
