#!/usr/bin/env python3
"""S2 spike: CoACD on a concave L-shaped mesh.

Confirms that `coacd.run_coacd` returns several convex hulls quickly, and
records parameter/timing behaviour.  Run inside the p2s env:

    python tools/spikes/s2_coacd.py
"""

from __future__ import annotations

import json
import time

import numpy as np
import trimesh

PARAMS = [
    {"threshold": 0.03, "max_convex_hull": 20, "max_ch_vertex": 64},
    {"threshold": 0.01, "max_convex_hull": 20, "max_ch_vertex": 64},
    {"threshold": 0.05, "max_convex_hull": 8, "max_ch_vertex": 32},
]


def l_shape() -> trimesh.Trimesh:
    """An L-shaped prism: genuinely concave, watertight."""
    # 2D L polygon extruded by trimesh's triangulation helper.
    w, t, h = 0.30, 0.08, 0.30
    poly = np.array([[0, 0], [w, 0], [w, t], [t, t], [t, h], [0, h]], dtype=float)
    # Fan triangulation is valid because the polygon is star-shaped from (0,0)? No:
    # at (t,t) the fan (0,0)-(w,t)-(t,t) leaves the polygon. Use a 3-box union instead
    # to stay independent of shape libraries.
    boxes = []
    b1 = trimesh.creation.box(extents=(w, t, h))
    b1.apply_translation((w / 2, t / 2, h / 2))
    b2 = trimesh.creation.box(extents=(t, h, h))
    b2.apply_translation((t / 2, h / 2, h / 2))
    mesh = trimesh.boolean.union([b1, b2], engine="manifold")
    mesh.process(validate=True)
    return mesh


def run_one(mesh: trimesh.Trimesh, params: dict) -> dict:
    import coacd
    cm = coacd.Mesh(np.asarray(mesh.vertices, dtype=np.float64),
                    np.asarray(mesh.faces, dtype=np.int32))
    t0 = time.perf_counter()
    hulls = coacd.run_coacd(cm, **params)
    dt = time.perf_counter() - t0
    vol_sum = 0.0
    for verts, faces in hulls:
        try:
            vol_sum += abs(float(trimesh.Trimesh(vertices=np.asarray(verts).reshape(-1, 3),
                                                 faces=np.asarray(faces).reshape(-1, 3)).volume))
        except Exception:
            pass
    return {
        "params": params,
        "seconds": round(dt, 3),
        "n_hulls": len(hulls),
        "vertex_counts": [len(np.asarray(h[0]).reshape(-1, 3)) for h in hulls],
        "all_triangles": all(len(np.asarray(h[1]).reshape(-1, 3)) * 3 == len(np.asarray(h[1]).reshape(-1)) for h in hulls),
        "hull_volume_sum": round(vol_sum, 6),
    }


def main() -> int:
    mesh = l_shape()
    result = {
        "input_watertight": bool(mesh.is_watertight),
        "input_triangles": int(len(mesh.faces)),
        "input_volume": float(mesh.volume),
        "runs": [],
    }
    for params in PARAMS:
        try:
            result["runs"].append(run_one(mesh, params))
        except Exception as exc:  # spike: record and continue
            result["runs"].append({"params": params, "error": repr(exc)})
    print(json.dumps(result, indent=2))
    ok = [r for r in result["runs"] if r.get("n_hulls", 0) >= 2 and r.get("seconds", 1e9) < 30]
    result["s2_pass"] = bool(ok)
    print(json.dumps({"s2_pass": result["s2_pass"],
                      "fastest": min((r["seconds"] for r in ok), default=None)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
