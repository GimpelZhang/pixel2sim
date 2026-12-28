"""Design-side independent check: P1 delta stratification + direction sanity."""
import json, glob, statistics as st
from pathlib import Path
import numpy as np
import sys
REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from tools.phase17.identity_binding_audit import GT_ROOT

def gt_centers(scene):
    g = json.loads((GT_ROOT / scene / 'gt_objects.json').read_text())
    return {str(o['id']): np.asarray(o.get('center') or ((np.asarray(o['bbox_min'],float)+np.asarray(o['bbox_max'],float))/2), float) for o in g['objects']}

rows = []
for p in sorted(glob.glob('/mnt/E/pixel2sim/runs_p19/p1/arm_build/robocasa_*.json')):
    d = json.load(open(p))
    scene = d['scene_id']
    gc = gt_centers(scene)
    garr = np.stack(list(gc.values())) if gc else None
    for oid, e in (d.get('ledger') or {}).items():
        ro, rn = e.get('raw_orig') or {}, e.get('raw_new') or {}
        c0 = ro.get('center'); c1 = rn.get('center')
        if not c0 or not c1:
            continue
        c0 = np.asarray(c0, float); c1 = np.asarray(c1, float)
        d0 = np.min(np.linalg.norm(garr - c0, axis=1)) if garr is not None else None
        d1 = np.min(np.linalg.norm(garr - c1, axis=1)) if garr is not None else None
        rows.append({
            'scene': scene[-12:], 'oid': oid,
            'delta_m': e.get('delta_m'), 'size_shift': bool(e.get('size_shift_untransplanted')),
            'mask_fallback': (e.get('mask_source') or {}).get('counts', {}).get('mask_fallback_original', 0),
            'd0': d0, 'd1': d1, 'improved': (d1 < d0) if (d0 is not None and d1 is not None) else None,
        })

def grp(f):
    s = [r for r in rows if f(r)]
    dm = [r['delta_m'] for r in s if r['delta_m'] is not None]
    imp = [r['improved'] for r in s if r['improved'] is not None]
    return dict(n=len(s), delta_med=round(st.median(dm),3) if dm else None,
                delta_p90=round(sorted(dm)[int(0.9*len(dm))-1],3) if len(dm)>=2 else None,
                improved_frac=round(sum(imp)/len(imp),3) if imp else None)

print('ALL          :', grp(lambda r: True))
print('size_shift=T :', grp(lambda r: r['size_shift']))
print('size_shift=F :', grp(lambda r: not r['size_shift']))
imp = [r['improved'] for r in rows if r['improved'] is not None]
print('direction_sanity = improved/all =', round(sum(imp)/len(imp),3) if imp else None, f'({sum(imp)}/{len(imp)})')
fb = [r for r in rows if r['mask_fallback'] and r['mask_fallback'] > 0]
print('rows with fallback views:', len(fb), '/', len(rows))
