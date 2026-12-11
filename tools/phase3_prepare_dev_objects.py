#!/usr/bin/env python3
"""Phase 3 P5: prepare the 5 dev objects for the C3 closed-loop smoke.

Renders 4 views with known cameras, moves truth out of the input package, then
runs SAM 3 + MoGe-3 and copies only the predicted evidence into the input.

    P2S_RUN_NETWORK=host tools/run.sh python tools/phase3_prepare_dev_objects.py
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

DEFAULT_DATASET = Path("/mnt/E/pixel2sim/datasets/NeoWorld-10K/objects")
DEFAULT_OUT = Path("/mnt/E/pixel2sim/dev_objects_p3")
DEV_OBJECTS = [
    "hh_folding_laundry_hamper-ed38261b22--00005",
    "bath_hinged_soap_case-8a272545d3--00001",
    "carry_captive_sliding_cover_case-92af1dac23--00004",
    "ce_tv_set_top_box_rigid_controls-00da53b610--00003",
    "ce_switched_power_strip-e147270f78--00002",
]


def _move_truth(out_dir: Path, gt_root: Path, object_id: str) -> dict:
    target = gt_root / object_id
    target.mkdir(parents=True, exist_ok=True)
    for name in ("gt", "articulation.json", "meta.json", "result.json", ".render_job"):
        source = out_dir / name
        if source.exists():
            dest = target / name
            if dest.exists():
                shutil.rmtree(dest) if dest.is_dir() else dest.unlink()
            shutil.move(str(source), str(dest))
    meta = json.loads((target / "meta.json").read_text(encoding="utf-8")) \
        if (target / "meta.json").exists() else {}
    (out_dir / "object.json").write_text(json.dumps({
        "object_id": object_id,
        "category_name": meta.get("category_name") or meta.get("category"),
    }, indent=2) + "\n", encoding="utf-8")
    return meta


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", default=str(DEFAULT_DATASET))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--skip-render", action="store_true")
    parser.add_argument("--skip-perceive", action="store_true")
    parser.add_argument("--only", default=None, help="comma-separated object ids")
    parser.add_argument("--resolution", type=int, default=768)
    parser.add_argument("--samples", type=int, default=32)
    args = parser.parse_args(argv)

    from p2s.eval_benchmark.p2.render import render_benchmark

    dataset = Path(args.dataset)
    out_root = Path(args.out)
    objects = DEV_OBJECTS
    if args.only:
        keep = set(args.only.split(","))
        objects = [o for o in objects if o in keep]
    gt_root = out_root / "_gt"
    results = []
    for index, object_id in enumerate(objects, 1):
        out_dir = out_root / object_id
        if not args.skip_render:
            rgb_ok = ((out_dir / "rgb").is_dir()
                      and len(list((out_dir / "rgb").glob("*.png"))) >= 4)
            if not (out_dir / "cameras.json").exists() or not rgb_ok:
                print(f"[dev {index}/{len(objects)}] rendering {object_id}", flush=True)
                render_benchmark(dataset / object_id, out_dir,
                                 resolution=args.resolution, samples=args.samples,
                                 timeout=1800.0)
            _move_truth(out_dir, gt_root, object_id)
        results.append({"object_id": object_id})
    (out_root / "selection.jsonl").write_text(
        "\n".join(json.dumps(r) for r in results) + "\n", encoding="utf-8")

    if not args.skip_perceive:
        from p2s.perception.pipeline import PerceptionError, perceive

        staging_root = out_root / "_perceived"
        for record in results:
            object_id = record["object_id"]
            source = dataset / object_id
            input_dir = out_root / object_id
            staging = staging_root / object_id
            staging.mkdir(parents=True, exist_ok=True)
            if not (input_dir / "rgb").is_dir():
                print(f"[dev] {object_id}: no rgb, skip perception", file=sys.stderr)
                continue
            for name in ("articulation.json", "meta.json"):
                shutil.copy2(source / name, staging / name)
            shutil.copy2(input_dir / "cameras.json", staging / "cameras.json")
            if (staging / "rgb").exists():
                shutil.rmtree(staging / "rgb")
            shutil.copytree(input_dir / "rgb", staging / "rgb")
            try:
                result = perceive(staging, out_dir=staging / "evidence",
                                  timeout=900.0)
            except PerceptionError as exc:
                print(f"[dev] {object_id}: perceive failed: {exc}", file=sys.stderr)
                continue
            if (input_dir / "evidence").exists():
                shutil.rmtree(input_dir / "evidence")
            shutil.copytree(staging / "evidence", input_dir / "evidence")
            record["scales"] = result.get("scales")
            print(f"[dev] {object_id}: evidence ready", flush=True)
    (out_root / "selection.jsonl").write_text(
        "\n".join(json.dumps(r) for r in results) + "\n", encoding="utf-8")
    print(f"dev objects ready -> {out_root}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
