#!/usr/bin/env python3
"""Phase 3 P3: build the 20-object test set.

Steps: select (seed 0, stratified) -> download the selected assets' part meshes
(network) -> render 4 views per object -> move all truth out of the input package
into ``_gt/<object_id>/``.

    P2S_RUN_NETWORK=host tools/watchdog/watchdog.py run --name p3-testset \\
        --timeout 7200 --stall-timeout 900 -- \\
        tools/run.sh python tools/phase3_build_testset.py

Input layout per object: ``rgb/<view>.png``, ``cameras.json``, ``object.json``.
Truth: ``_gt/<object_id>/gt/``, ``_gt/<object_id>/articulation.json``,
``_gt/<object_id>/meta.json``.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

DEFAULT_DATA_ROOT = Path("/mnt/E/pixel2sim")
DEFAULT_OUT = DEFAULT_DATA_ROOT / "testset_p3"


def _move_truth(out_dir: Path, gt_root: Path, object_id: str) -> None:
    target = gt_root / object_id
    target.mkdir(parents=True, exist_ok=True)
    for name in ("gt", "articulation.json", "meta.json", "result.json", ".render_job"):
        source = out_dir / name
        if source.exists():
            if (target / name).exists():
                shutil.rmtree(target / name) if (target / name).is_dir() else (target / name).unlink()
            shutil.move(str(source), str(target / name))
    # Keep only the public object prompt in the input package.
    meta = json.loads((target / "meta.json").read_text(encoding="utf-8")) \
        if (target / "meta.json").exists() else {}
    (out_dir / "object.json").write_text(json.dumps({
        "object_id": object_id,
        "category_name": meta.get("category_name") or meta.get("category"),
    }, indent=2) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-root", default=str(DEFAULT_DATA_ROOT))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--n", type=int, default=20)
    parser.add_argument("--skip-download", action="store_true")
    parser.add_argument("--skip-render", action="store_true")
    parser.add_argument("--only", default=None, help="comma-separated object ids")
    parser.add_argument("--resolution", type=int, default=768)
    parser.add_argument("--samples", type=int, default=32)
    parser.add_argument("--timeout", type=float, default=1800.0)
    args = parser.parse_args(argv)

    from p2s.eval_benchmark.p3.select import select_testset, write_selection

    data_root = Path(args.data_root)
    out_root = Path(args.out)
    print("[P3] selecting test objects", flush=True)
    result = select_testset(data_root, n=args.n, seed=args.seed)
    objects = result["objects"]
    if args.only:
        keep = set(args.only.split(","))
        objects = [o for o in objects if o["object_id"] in keep]
    out_root.mkdir(parents=True, exist_ok=True)
    selection = out_root / "selection.jsonl"
    write_selection({"summary": result["summary"], "objects": objects}, selection)
    print(f"[P3] {result['summary']} -> {selection}", flush=True)

    if not args.skip_download:
        from p2s.data.hf import fetch_asset_files

        print("[P3] downloading selected part meshes", flush=True)
        fetch = fetch_asset_files([o["object_id"] for o in objects],
                                  root=data_root / "datasets" / "NeoWorld-10K")
        print(f"[P3] meshes {fetch['downloaded']}/{fetch['files']} "
              f"failures={len(fetch['failures'])}", flush=True)
        if fetch["failures"]:
            for item in fetch["failures"][:10]:
                print(f"  FAIL {item['file']}: {item['error']}", file=sys.stderr)

    if not args.skip_render:
        from p2s.eval_benchmark.p2.render import render_benchmark

        dataset = data_root / "datasets" / "NeoWorld-10K" / "objects"
        gt_root = out_root / "_gt"
        for index, record in enumerate(objects, 1):
            object_id = record["object_id"]
            out_dir = out_root / object_id
            if (out_dir / "cameras.json").exists() and (out_dir / "rgb").is_dir():
                print(f"[P3] {index}/{len(objects)} {object_id}: render exists, skip",
                      flush=True)
            else:
                print(f"[P3] {index}/{len(objects)} {object_id}: rendering", flush=True)
                render_benchmark(dataset / object_id, out_dir,
                                 resolution=args.resolution, samples=args.samples,
                                 timeout=args.timeout)
            _move_truth(out_dir, gt_root, object_id)
        # Remove render internals from the input package if any remain.
        for record in objects:
            job = out_root / record["object_id"] / ".render_job"
            if job.exists():
                shutil.rmtree(job, ignore_errors=True)

    (out_root / "build_report.json").write_text(json.dumps({
        "summary": result["summary"], "n_rendered": len(objects),
        "seed": args.seed,
    }, indent=2) + "\n", encoding="utf-8")
    print(f"[P3] done: {len(objects)} objects -> {out_root}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
