#!/usr/bin/env python3
"""Phase 3 P8 preparation: precompute perceived evidence for the test set.

Runs SAM 3 + MoGe-3 on each test object's 4 rendered views (staging dir with the
truth files that `perceive` needs), then copies only the predicted evidence into
the agent-visible input directory.  Ground truth (``_gt/``) stays separate.

    P2S_RUN_NETWORK=host tools/run.sh python tools/phase3_perceive_testset.py
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

DEFAULT_ROOT = Path("/mnt/E/pixel2sim/testset_p3")
DEFAULT_DATASET = Path("/mnt/E/pixel2sim/datasets/NeoWorld-10K/objects")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=str(DEFAULT_ROOT))
    parser.add_argument("--dataset", default=str(DEFAULT_DATASET))
    parser.add_argument("--device", default="cuda")
    parser.add_argument("--timeout", type=float, default=900.0)
    parser.add_argument("--only", default=None,
                        help="comma-separated object ids")
    parser.add_argument("--skip-existing", action="store_true",
                        help="skip objects whose evidence/mask already exists")
    args = parser.parse_args(argv)

    from p2s.perception.pipeline import PerceptionError, perceive

    root = Path(args.root)
    dataset = Path(args.dataset)
    records = [json.loads(line) for line in
               (root / "selection.jsonl").read_text(encoding="utf-8").splitlines()
               if line.strip()]
    if args.only:
        keep = set(args.only.split(","))
        records = [r for r in records if r["object_id"] in keep]
    staging_root = root / "_perceived"
    results = []
    for index, record in enumerate(records, 1):
        object_id = record["object_id"]
        source = dataset / object_id
        input_dir = root / object_id
        if args.skip_existing and any((input_dir / "evidence" / "mask").glob("*.npy")):
            results.append({"object_id": object_id, "ok": True, "skipped": True})
            print(f"[{index}/{len(records)}] {object_id}: evidence exists, skip",
                  flush=True)
            continue
        staging = staging_root / object_id
        staging.mkdir(parents=True, exist_ok=True)
        for name in ("articulation.json", "meta.json"):
            if (source / name).exists():
                shutil.copy2(source / name, staging / name)
        for name in ("cameras.json",):
            if (input_dir / name).exists():
                shutil.copy2(input_dir / name, staging / name)
        rgb_src = input_dir / "rgb"
        rgb_dst = staging / "rgb"
        if rgb_dst.exists():
            shutil.rmtree(rgb_dst)
        shutil.copytree(rgb_src, rgb_dst)
        try:
            result = perceive(staging, out_dir=staging / "evidence",
                              device=args.device, timeout=args.timeout)
        except PerceptionError as exc:
            print(f"[{index}/{len(records)}] {object_id}: FAILED {exc}",
                  file=sys.stderr)
            results.append({"object_id": object_id, "ok": False, "error": str(exc)})
            continue
        evidence_src = staging / "evidence"
        evidence_dst = input_dir / "evidence"
        if evidence_dst.exists():
            shutil.rmtree(evidence_dst)
        shutil.copytree(evidence_src, evidence_dst)
        results.append({"object_id": object_id, "ok": True,
                        "scales": result.get("scales"),
                        "missing_part_masks": result.get("missing_part_masks")})
        print(f"[{index}/{len(records)}] {object_id}: evidence ready", flush=True)
    out = root / "perceived_report.json"
    out.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    failures = [r for r in results if not r["ok"]]
    print(f"perceived evidence: {len(results) - len(failures)}/{len(results)} ok -> {out}")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
