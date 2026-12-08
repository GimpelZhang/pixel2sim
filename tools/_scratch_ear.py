import math
import numpy as np
from p2s.dsl.twin.kernels import _merge_hole_indexed, _earclip, _signed_area

outer = [(0.031*math.cos(2*math.pi*i/28), 0.2 + 0.012*math.sin(2*math.pi*i/28)) for i in range(28)]
win = [(0.004,0.08),(0.012,0.08),(0.012,0.1),(0.004,0.1)]
outer = np.asarray(outer, float); hole = np.asarray(win, float)
pts, idx = _merge_hole_indexed(outer, list(range(len(outer))), hole, list(range(len(outer), len(outer)+len(hole))))
print('merged n', len(pts), 'area', _signed_area(pts), 'unique ids', len(set(idx)))
tris = _earclip(pts)
print('tris', len(tris), 'expected', len(pts)-2)
# coverage check: total signed area of the triangles vs the polygon
area = 0.0
for t in tris:
    a,b,c = pts[t[0]], pts[t[1]], pts[t[2]]
    area += 0.5*abs((b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]))
print('tri area', area, 'poly area', abs(_signed_area(pts)))
