#!/usr/bin/env python3
"""P4 step 3: build/export/parity + initial IoU for benchmark programs.

Run inside the Phase 2 container after P3 rendering:

    tools/run.sh python tools/phase2_verify_benchmark.py
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import numpy as np


def _load_mask(path: Path) -> np.ndarray:
    from PIL import Image
    return np.asarray(Image.open(path).convert("L")) > 127


def _downsample(mask: np.ndarray, size: int) -> np.ndarray:
    from PIL import Image
    return np.asarray(Image.fromarray(mask.astype(np.uint8) * 255).resize(
        (size, size), Image.NEAREST)) > 127


def initial_iou(program: Path, cameras_path: Path, gt_root: Path,
                size: int = 256) -> dict:
    from p2s.dsl.twin.scene import TwinProgram
    from p2s.eval_benchmark.p2.cameras import iou, silhouette

    scene = TwinProgram(program).evaluate()
    cameras = json.loads(cameras_path.read_text(encoding="utf-8"))
    views = cameras["views"]
    origin = cameras.get("resolution", [size, size])
    sx, sy = size / float(origin[0]), size / float(origin[1])
    values = []
    for view in views:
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
        target = _downsample(_load_mask(gt_root / f"{name}.png"), size)
        values.append(iou(pred, target))
    return {"mean_iou": float(np.mean(values)), "per_view": values}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--selection", default=None)
    parser.add_argument("--root", default=None)
    parser.add_argument("--size", type=int, default=256)
    parser.add_argument("--skip-parity", action="store_true")
    parser.add_argument("--skip-export", action="store_true")
    args = parser.parse_args()
    data_root = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
    root = Path(args.root) if args.root else data_root / "benchmark_p2"
    selection = Path(args.selection) if args.selection else root / "selection.jsonl"
    rows = [json.loads(line) for line in selection.read_text(encoding="utf-8").splitlines()
            if line.strip()]

    from p2s.blender_worker.client import build
    from p2s.eval_benchmark.p2.parity import run_parity

    results = []
    for row in rows:
        object_id = row["object_id"]
        directory = root / object_id
        program = directory / "program.py"
        if not program.exists():
            print(f"missing program: {object_id}")
            continue
        build_dir = directory / ".build"
        build(program, build_dir)
        if not args.skip_export:
            from p2s.physics_export.export import export_asset
            export_asset(build_dir)
        parity = None
        if not args.skip_parity and (directory / "cameras.json").exists():
            parity = run_parity(build_dir, cameras_path=directory / "cameras.json")
        iou = None
        if (directory / "gt" / "mask").is_dir():
            iou = initial_iou(program, directory / "cameras.json",
                              directory / "gt" / "mask", size=args.size)
        result = {"object_id": object_id, "parity": parity, "initial_iou": iou}
        results.append(result)
        print(json.dumps(result), flush=True)
    out = root / "verify_initial.json"
    out.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
