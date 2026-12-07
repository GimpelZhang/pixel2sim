#!/usr/bin/env python3
"""Smoke-test the P3 renderer (RGB + IndexOB + Depth) with p2s-blender:4.2.9."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]


def main() -> int:
    sys.path.insert(0, str(REPO / "src"))
    import trimesh
    from p2s.eval_benchmark.p2.cameras import cameras_for_bbox, save_cameras

    out = Path(tempfile.mkdtemp(prefix="p2s_p3_smoke_"))
    obj_path = out / "body.obj"
    trimesh.creation.box(extents=(0.2, 0.3, 0.4)).export(obj_path)
    cameras = cameras_for_bbox([-0.1, -0.15, -0.2], [0.1, 0.15, 0.2],
                               resolution=256)
    save_cameras(cameras, out / "cameras.json")
    request = {"mode": "render", "out": "/job_out",
               "cameras": "/job_out/cameras.json",
               "links": [{"name": "body", "obj": "/job_out/body.obj",
                          "matrix": [[1, 0, 0, 0], [0, 1, 0, 0],
                                     [0, 0, 1, 0], [0, 0, 0, 1]]}],
               "render_rgb": True, "samples": 1}
    (out / "request.json").write_text(json.dumps(request, indent=2), encoding="utf-8")
    cmd = [
        "docker", "run", "--rm", "--network", "none",
        "--user", f"{os.getuid()}:{os.getgid()}",
        "-e", "HOME=/tmp", "-e", "PYTHONDONTWRITEBYTECODE=1",
        "-v", f"{REPO / 'src' / 'p2s'}:/opt/p2s/src/p2s:ro",
        "-v", f"{out}:/job_out",
        "p2s-blender:4.2.9", "/opt/blender/blender", "--background",
        "--python", "/opt/p2s/src/p2s/blender_worker/render_entry.py", "--",
        "--request", "/job_out/request.json",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    payload = json.loads((out / "result.json").read_text(encoding="utf-8")) \
        if (out / "result.json").exists() else {}
    if proc.returncode != 0 or not payload.get("ok"):
        print((proc.stdout or "") + (proc.stderr or ""))
        print(json.dumps(payload, indent=2))
        return 1

    checks = {}
    for view in cameras["views"]:
        name = view["name"]
        rgb = out / "rgb" / f"{name}.png"
        mask = out / "gt" / "mask" / f"{name}.png"
        part = out / "gt" / "mask_parts" / "body" / f"{name}.png"
        depth = out / "gt" / "depth" / f"{name}.npy"
        checks[name] = {
            "rgb": rgb.exists(), "mask": mask.exists(),
            "part": part.exists(), "depth": depth.exists()}
        if depth.exists():
            from PIL import Image
            data = np.load(depth).astype(float)
            checks[name]["depth_finite_inside"] = bool(np.isfinite(data).any())
            checks[name]["depth_shape"] = list(data.shape)
            checks[name]["mask_nonempty"] = bool(
                np.asarray(Image.open(mask).convert("L")).astype(bool).any()) \
                if mask.exists() else False
    ok = all(all(v for k, v in item.items() if isinstance(v, bool))
             for item in checks.values())
    print(json.dumps({"payload": payload, "checks": checks, "out": str(out)},
                     indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
