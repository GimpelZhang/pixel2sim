#!/usr/bin/env python3
"""Smoke-test P2 materialization with the existing p2s-blender:4.2.9 image.

Builds one box pair (spec.json + meshes/twin/body.npz), lets Blender materialize
and export it, then runs the tensor-vs-OBJ parity check.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]


def box_mesh(size=(0.2, 0.3, 0.4), center=(0.0, 0.0, 0.2)):
    hx, hy, hz = (s / 2 for s in size)
    cx, cy, cz = center
    verts = np.array([
        [cx - hx, cy - hy, cz - hz], [cx + hx, cy - hy, cz - hz],
        [cx + hx, cy + hy, cz - hz], [cx - hx, cy + hy, cz - hz],
        [cx - hx, cy - hy, cz + hz], [cx + hx, cy - hy, cz + hz],
        [cx + hx, cy + hy, cz + hz], [cx - hx, cy + hy, cz + hz],
    ], dtype=np.float64)
    quads = [[0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4],
             [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]]
    faces = []
    for q in quads:
        faces += [[q[0], q[1], q[2]], [q[0], q[2], q[3]]]
    return verts, np.array(faces, dtype=np.int64)


def main() -> int:
    sys.path.insert(0, str(REPO / "src"))
    from p2s.dsl.spec import AssetSpec, Link, Pose, Solid

    out = Path(tempfile.mkdtemp(prefix="p2s_p2_smoke_"))
    (out / "meshes" / "twin").mkdir(parents=True)
    verts, faces = box_mesh()
    np.savez(out / "meshes" / "twin" / "body.npz", verts=verts, faces=faces)

    spec = AssetSpec("smoke")
    link = Link(name="body", material="wood")
    link.solids.append(Solid("box", {"size": (0.2, 0.3, 0.4)},
                             Pose((0.0, 0.0, 0.2), (0.0, 0.0, 0.0)), "wood"))
    spec.links.append(link)
    spec.validate()
    spec.to_json(out / "spec.json")
    request = {"mode": "materialize", "spec": "/job_out/spec.json",
               "twin": "/job_out/meshes/twin", "out": "/job_out",
               "render_views": False}
    (out / "request.json").write_text(json.dumps(request, indent=2), encoding="utf-8")

    cmd = [
        "docker", "run", "--rm", "--network", "none",
        "--user", f"{os.getuid()}:{os.getgid()}",
        "-e", "HOME=/tmp", "-e", "PYTHONDONTWRITEBYTECODE=1",
        "-v", f"{REPO / 'src' / 'p2s'}:/opt/p2s/src/p2s:ro",
        "-v", f"{out}:/job_out",
        "p2s-blender:4.2.9", "/opt/blender/blender", "--background",
        "--python", "/opt/p2s/src/p2s/blender_worker/entry.py", "--",
        "--request", "/job_out/request.json",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    payload = json.loads((out / "result.json").read_text(encoding="utf-8")) \
        if (out / "result.json").exists() else {}
    if proc.returncode != 0 or not payload.get("ok"):
        print((proc.stdout or "") + (proc.stderr or ""))
        print(json.dumps(payload, indent=2))
        return 1

    from p2s.eval_benchmark.p2.parity import run_parity
    parity = run_parity(out)
    print(json.dumps({"materialize": payload, "parity": parity,
                      "out": str(out)}, indent=2))
    return 0 if parity["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
