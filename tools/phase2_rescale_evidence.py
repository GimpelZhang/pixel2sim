#!/usr/bin/env python3
"""Re-align saved evidence depths with the visual-hull metric scales.

Does not re-run SAM 3 or MoGe: reads ``depth_raw``/``mask``, computes the
visual-hull scales, and rewrites ``depth`` plus the evidence meta.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from p2s.eval_benchmark.p2.cameras import root_inverse
from p2s.perception.align import visual_hull_scales


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default="/mnt/E/pixel2sim/benchmark_p2")
    parser.add_argument("--resolution", type=int, default=96)
    args = parser.parse_args()
    root = Path(args.root)
    rows = [json.loads(line) for line in (root / "selection.jsonl").read_text(
        encoding="utf-8").splitlines() if line.strip()]
    for row in rows:
        directory = root / row["object_id"]
        evidence = directory / "evidence"
        if not (evidence / "depth_raw").is_dir():
            continue
        meta = json.loads((evidence / "meta.json").read_text(encoding="utf-8"))
        cameras = json.loads((directory / "cameras.json").read_text(encoding="utf-8"))
        articulation = json.loads((directory / "articulation.json").read_text(
            encoding="utf-8"))
        m_inv = root_inverse(articulation)
        bbox = articulation["bbox_object"]
        lo = np.asarray(bbox["min"], dtype=float)
        hi = np.asarray(bbox["max"], dtype=float)
        corners = np.array([[x, y, z] for x in (lo[0], hi[0])
                            for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
        corners = corners @ m_inv[:3, :3].T + m_inv[:3, 3]
        masks = {p.stem: np.load(p).astype(bool)
                 for p in (evidence / "mask").glob("*.npy")}
        raw = {p.stem: np.load(p).astype(np.float32)
               for p in (evidence / "depth_raw").glob("*.npy")}
        alignment = visual_hull_scales(raw, cameras["views"], masks,
                                       corners.min(axis=0), corners.max(axis=0),
                                       resolution=args.resolution)
        for name, scale in alignment["scales"].items():
            keep = masks[name] & np.isfinite(raw[name]) & (raw[name] > 0)
            depth = np.where(keep, raw[name] * scale, 0.0).astype(np.float32)
            np.save(evidence / "depth" / f"{name}.npy", depth)
        meta["alignment_scales"] = alignment["scales"]
        meta["alignment_method"] = alignment["method"]
        meta["alignment_ratios"] = alignment["ratios"]
        meta["alignment_hull_points"] = alignment.get("hull_points")
        (evidence / "meta.json").write_text(json.dumps(meta, indent=2) + "\n",
                                            encoding="utf-8")
        print(json.dumps({"object": row["object_id"],
                          "scales": alignment["scales"],
                          "method": alignment["method"]}), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
