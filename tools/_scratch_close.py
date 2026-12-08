import numpy as np
import torch
from p2s.dsl.twin.kernels import build_primitive
from p2s.physics_export.mesh_integrity import inspect
import trimesh

def check(label, params):
    verts, faces = build_primitive('extrude', params)
    mesh = trimesh.Trimesh(vertices=verts.detach().cpu().numpy(),
                           faces=faces.detach().cpu().numpy(), process=False)
    r = inspect(mesh)
    print(label, 'closed', r.closed, 'boundary', r.boundary_edges, 'volume', round(r.volume,8))

# dev perforated: square outer 0.2, square hole 0.06, height 0.01
outer = [[-0.1,-0.1],[0.1,-0.1],[0.1,0.1],[-0.1,0.1]]
hole = [[-0.03,-0.03],[0.03,-0.03],[0.03,0.03],[-0.03,0.03]]
check('perforated', {'profile': outer, 'holes': [hole], 'height': 0.01})

# comb-like: 28-point rounded outer with a 6-point window
import math
outer28 = [(0.031*math.cos(2*math.pi*i/28), 0.2 + 0.012*math.sin(2*math.pi*i/28)) for i in range(28)]
win = [(0.004,0.08),(0.012,0.08),(0.012,0.1),(0.004,0.1)]
check('comb-like', {'profile': outer28, 'holes': [win], 'height': 0.004})
