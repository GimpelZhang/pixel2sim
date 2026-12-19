#!/usr/bin/env python3
"""Phase 7 P7: det FD double-basin probe (root-cause + guard evidence).

Runs repeated det fits (N>=4, same seed) and multi-eps FD fits (plus the
``fd_adaptive`` experimental control, default config unchanged) on the test
objects' stored programs, quantifying Framed / parameter double-basin
sensitivity.  Evidence is written under the Phase 7 root; Phase 3/4/5/6
evidence is read-only.

    tools/run.sh python tools/phase7/det_basin_probe.py \
        --out /mnt/E/pixel2sim/runs_p7/p7/det_basin \
        [--objects all|sensitive|comma-list] [--repeats 4]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))
DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
TESTSET = DATA_ROOT / "testset_p3"
STORED_OBJECT_RUN = DATA_ROOT / "runs_p3" / "p8_perceived_20261212_055334"


def _all_objects() -> list[str]:
    rows = [json.loads(line) for line in
            (TESTSET / "selection.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()]
    return [row["object_id"] for row in rows]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",
                        default=str(DATA_ROOT / "runs_p7" / "p7" / "det_basin"))
    parser.add_argument("--objects", default="all",
                        help="all | sensitive | comma-separated object ids")
    parser.add_argument("--repeats", type=int, default=4)
    parser.add_argument("--eps", default="1e-3,2e-3,5e-3")
    parser.add_argument("--no-adaptive", action="store_true")
    parser.add_argument("--guard-config",
                        default=str(ROOT / "configs" / "det_guard.yaml"))
    parser.add_argument("--det-config",
                        default=str(ROOT / "configs" / "optimizer.det.yaml"))
    parser.add_argument("--max-seconds", type=float, default=30.0)
    args = parser.parse_args(argv)
    from p2s.io.legacy_guard import assert_writable, write_json
    from p2s.optimizer.det_guard import load_config, probe_object

    guard_config = load_config(args.guard_config)
    if args.objects == "all":
        objects = _all_objects()
    elif args.objects == "sensitive":
        objects = list(guard_config.get("sensitive_objects") or [])
    else:
        objects = [item.strip() for item in args.objects.split(",")
                   if item.strip()]
    eps_values = tuple(float(v) for v in args.eps.split(",") if v.strip())
    out_root = assert_writable(Path(args.out))
    out_root.mkdir(parents=True, exist_ok=True)
    summaries = []
    for object_id in objects:
        program = STORED_OBJECT_RUN / "objects" / object_id / "program.py"
        evidence = TESTSET / object_id / "evidence"
        cameras = TESTSET / object_id / "cameras.json"
        if not program.exists() or not evidence.is_dir():
            summaries.append({"object_id": object_id,
                              "error": "stored program or evidence missing"})
            continue
        print(f"[det_probe] {object_id}: probe start", flush=True)
        summary = probe_object(
            object_id, program, evidence, cameras, out_root,
            config_path=args.det_config, repeats=args.repeats,
            eps_values=eps_values,
            adaptive_control=not args.no_adaptive,
            seed=int((guard_config.get("probe") or {}).get("seed", 0)),
            max_seconds=args.max_seconds,
            rules=guard_config.get("rules"))
        summaries.append(summary)
        print(f"[det_probe] {object_id}: basin={summary['basin_detected']} "
              f"framed={[run['framed_iou'] for run in summary['runs']]}",
              flush=True)
    payload = {
        "schema_version": 1,
        "objects": summaries,
        "basin_sensitive": [item["object_id"] for item in summaries
                            if item.get("basin_detected")],
        "sensitive_config": guard_config.get("sensitive_objects") or [],
    }
    write_json(out_root / "probe_summary.json", payload)
    print(json.dumps({
        "objects": len(summaries),
        "basin_sensitive": payload["basin_sensitive"],
        "out": str(out_root),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
