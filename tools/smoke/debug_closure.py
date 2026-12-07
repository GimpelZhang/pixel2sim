from __future__ import annotations

from collections import Counter

import torch
import trimesh

from p2s.dsl.twin.kernels import build_primitive, reset_topology_cache
from p2s.physics_export.mesh_integrity import inspect

reset_topology_cache()


def report(name, verts, faces):
    mesh = trimesh.Trimesh(vertices=verts.numpy(), faces=faces.numpy(), process=False)
    rep = inspect(mesh)
    print(name, rep.to_dict())
    edges = Counter()
    for tri in faces.numpy():
        for a, b in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])):
            edges[tuple(sorted((int(a), int(b))))] += 1
    bad = {e: c for e, c in edges.items() if c != 2}
    print(name, "bad edges", len(bad), list(bad.items())[:20])
    # duplicate undirected triangles
    tris = Counter(tuple(sorted(map(int, t))) for t in faces.numpy())
    print(name, "duplicate faces", [(t, c) for t, c in tris.items() if c > 1][:10])
    # zero area
    v = verts.numpy()
    area = 0.5 * abs(
        (v[faces[:, 1]] - v[faces[:, 0]])[:, None, :]
        @ ((v[faces[:, 2]] - v[faces[:, 0]])[:, None, :]).transpose(0, 2, 1)
    ) if False else None
    return rep


outer = [(-0.1, -0.1), (0.1, -0.1), (0.1, 0.1), (-0.1, 0.1)]
hole = [(-0.03, -0.03), (0.03, -0.03), (0.03, 0.03), (-0.03, 0.03)]
v, f = build_primitive("extrude", {"profile": outer, "holes": [hole], "height": 0.01},
                       {"topology_key": "dbg_extrude"})
report("extrude", v, f)

bottom = [(-0.1, -0.1), (0.1, -0.1), (0.1, 0.1), (-0.1, 0.1)]
top = [(-0.08, -0.08), (0.08, -0.08), (0.08, 0.08), (-0.08, 0.08)]
v, f = build_primitive("loft", {"profiles": [bottom, top], "z_positions": [0.0, 0.2]},
                       {"topology_key": "dbg_loft"})
report("loft", v, f)
