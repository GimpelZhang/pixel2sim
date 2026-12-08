#!/usr/bin/env python3
"""P8 edit loop: initial mean IoU of one benchmark program against GT.

CPU-only (numpy silhouette), so it can run while a fit job owns the GPU.

    tools/run.sh python tools/phase2_p8_check.py --object <object_id>
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import numpy as np


def initial_iou(program: Path, cameras_path: Path, gt_root: Path,
                size: int = 256) -> dict:
    from p2s.dsl.twin.scene import TwinProgram
    from p2s.eval_benchmark.p2.cameras import iou, silhouette

    scene = TwinProgram(program).evaluate()
    cameras = json.loads(cameras_path.read_text(encoding="utf-8"))
    origin = cameras.get("resolution", [size, size])
    sx, sy = size / float(origin[0]), size / float(origin[1])
    values = []
    for view in cameras["views"]:
        view = dict(view)
        k = np.asarray(view["K"], dtype=float).copy()
        k[0, 0] *= sx
        k[0, 2] *= sx
        k[1, 1] *= sy
        k[1, 2] *= sy
        view["K"] = k.tolist()
        name = view["name"]
        verts = np.concatenate([link.world_verts().detach().cpu().numpy()
                                for link in scene.links], axis=0)
        faces_parts = []
        off = 0
        for link in scene.links:
            faces_parts.append(link.faces.detach().cpu().numpy() + off)
            off += link.verts.shape[0]
        faces = np.concatenate(faces_parts, axis=0)
        pred = silhouette(verts, faces, view, size)
        from PIL import Image
        target = np.asarray(Image.open(gt_root / f"{name}.png").convert("L")
                            .resize((size, size), Image.NEAREST)) > 127
        values.append(iou(pred, target))
    return {"mean_iou": float(np.mean(values)), "per_view": values}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--object", required=True)
    parser.add_argument("--program", default=None)
    parser.add_argument("--root", default=None)
    parser.add_argument("--size", type=int, default=256)
    args = parser.parse_args()
    data_root = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
    root = Path(args.root) if args.root else data_root / "benchmark_p2"
    directory = root / args.object
    program = Path(args.program) if args.program else directory / "program.py"
    result = initial_iou(program, directory / "cameras.json",
                         directory / "gt" / "mask", size=args.size)
    print(json.dumps({"object": args.object,
                      "mean_iou": round(result["mean_iou"], 4),
                      "per_view": [round(v, 4) for v in result["per_view"]]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
