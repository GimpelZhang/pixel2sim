#!/usr/bin/env python3
"""Predict scene-view depth with MoGe-3 for the P3 frame check.

Phase 3 scene inputs are RGB-only.  The repair loop needs an observed depth map
per view; this tool runs the same MoGe-3 worker used for object evidence and
stores ``depth/<view>.npy`` + ``valid/<view>.npy`` next to the scene inputs.

    tools/run.sh python tools/phase4/perceive_scene_depth.py \
        --scenes /mnt/E/pixel2sim/scenes_p3 --out-root /mnt/E/pixel2sim/scenes_p3
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
SCENES = [
    "robocasa_layout02_style01",
    "robocasa_layout04_style03",
    "robocasa_layout05_style05",
    "robocasa_layout07_style07",
    "robocasa_layout09_style09",
]


def _moGe_checkpoint() -> Path:
    return Path(os.environ.get(
        "P2S_MOGE_CHECKPOINT",
        str(DATA_ROOT / "models" / "moge-3-vitl" / "model.pt")))


def process_scene(scene_dir: Path, checkpoint: Path) -> dict:
    import numpy as np

    from p2s.perception.workers import run_moge

    cameras = json.loads((scene_dir / "cameras.json").read_text(encoding="utf-8"))
    views = []
    for view in cameras.get("views") or []:
        name = str(view["name"])
        image = scene_dir / "rgb" / f"{name}.png"
        if not image.exists():
            image = scene_dir / "observations" / f"{name}.png"
        if not image.exists():
            raise FileNotFoundError(f"missing scene image for {name}")
        k = view["K"]
        width = float((view.get("image_size") or cameras.get("resolution") or [512, 512])[0])
        fov_x = float(np.degrees(2.0 * np.arctan(width / (2.0 * float(k[0][0])))))
        views.append({"name": name, "image": str(image), "fov_x_deg": fov_x})
    tmp = scene_dir / "_depth_worker"
    result = run_moge({"checkpoint": str(checkpoint), "device": "cuda",
                       "out": str(tmp), "views": views})
    target = scene_dir / "depth"
    valid_target = scene_dir / "valid"
    target.mkdir(exist_ok=True)
    valid_target.mkdir(exist_ok=True)
    for view in views:
        name = view["name"]
        (tmp / "depth" / f"{name}.npy").replace(target / f"{name}.npy")
        if (tmp / "valid" / f"{name}.npy").exists():
            (tmp / "valid" / f"{name}.npy").replace(valid_target / f"{name}.npy")
    (scene_dir / "depth_meta.json").write_text(
        json.dumps({"source": "moge-3", "checkpoint": str(checkpoint),
                    "views": [view["name"] for view in views],
                    "diagnostics": result.get("diagnostics")},
                   indent=2) + "\n", encoding="utf-8")
    return {"scene": scene_dir.name, "views": len(views),
            "diagnostics": result.get("diagnostics")}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenes", default=str(DATA_ROOT / "scenes_p3"))
    parser.add_argument("--names", default=None,
                        help="comma-separated subset of scene ids")
    args = parser.parse_args(argv)
    root = Path(args.scenes)
    names = ([name.strip() for name in args.names.split(",")]
             if args.names else SCENES)
    checkpoint = _moGe_checkpoint()
    if not checkpoint.exists():
        raise SystemExit(f"MoGe checkpoint missing: {checkpoint}")
    for name in names:
        scene_dir = root / name
        if not (scene_dir / "cameras.json").exists():
            print(f"[scene_depth] skip {name}: missing cameras.json")
            continue
        print(f"[scene_depth] {name}: running MoGe depth", flush=True)
        result = process_scene(scene_dir, checkpoint)
        print(json.dumps(result), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
