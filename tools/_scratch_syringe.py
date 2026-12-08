import json
from pathlib import Path
from p2s.dsl.twin.scene import TwinProgram, run_program
from p2s.optimizer.fit import _unit_initial, _make_scene
from p2s.optimizer.params import all_bounds
from p2s.eval_benchmark.p2.perturb import perturb
import torch

d = Path('/mnt/E/pixel2sim/benchmark_p2/med_manual_injection_syringe-ba31d38111--00001')
program = TwinProgram(d/'program.py')
spec = run_program(d/'program.py', None)
bounds = all_bounds(program, 0.25, 0.025)
u0 = _unit_initial(bounds).to('cpu')
s0 = _make_scene(program, bounds, u0, torch.full((5,),0.5, device='cpu'), device='cpu')
print('initial', [ (l.name, l.verts.shape[0]) for l in s0.links ])
p = perturb(d/'program.py', 0)
u1 = _unit_initial(bounds, p['parameters']).to('cpu')
from p2s.optimizer.params import pose_to_unit
pose = pose_to_unit(p['pose']['rpy'], p['pose']['xyz']).to('cpu')
s1 = _make_scene(program, bounds, u1, pose, device='cpu')
print('perturbed', [ (l.name, l.verts.shape[0]) for l in s1.links ])
print('params', {k: round(v,4) for k,v in p['parameters'].items()})
