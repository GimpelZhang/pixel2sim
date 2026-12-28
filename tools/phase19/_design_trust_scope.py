"""Design-side: how many base-arm objects qualify as 'trust' (P2 scope predictor)."""
import json, glob, sys
from pathlib import Path
import numpy as np
REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from tools.phase19.mask_gates import _reprojection_consistency
from p2s.perception.prompt_regen import resolve_masks
from tools.phase19.common import gt_depths, gt_views  # may differ; fallback below

BASE = Path('/mnt/E/pixel2sim/runs_p17/p0/off_arm_repaired')
SCENES = sorted(p.name for p in BASE.glob('robocasa_*'))
trust_n = 0; total = 0; cons_vals = []
per_scene = {}
for scene in SCENES:
    plan = json.loads((BASE/scene/'scene'/'plan.json').read_text())
    plan_map = {str(e.get('object_id')): e for e in plan.get('objects') or []}
    try:
        depths = gt_depths(scene); views = gt_views(scene)
    except Exception as e:
        print('skip', scene, e); continue
    n_t = 0
    for oid in plan_map:
        try:
            res = resolve_masks(BASE/scene/'objects'/oid, force_source='original')
        except Exception:
            continue
        masks = res.get('masks') if isinstance(res, dict) else res
        if not isinstance(masks, dict) or not masks:
            continue
        total += 1
        nonempty = sum(1 for m in masks.values() if m is not None and np.asarray(m).any())
        cv = _reprojection_consistency(masks, depths, views)
        med = cv.get('median')
        if med is not None:
            cons_vals.append(med)
        ok = (nonempty >= 3) and (med is not None and med >= 0.6)
        n_t += int(ok)
    trust_n += n_t
    per_scene[scene[-12:]] = n_t
print('trust-eligible objects:', trust_n, '/', total)
import statistics as st
if cons_vals:
    print('consistency median/p25/p75 on base masks:', round(st.median(cons_vals),3),
          round(float(np.percentile(cons_vals,25)),3), round(float(np.percentile(cons_vals,75)),3))
print('per scene:', per_scene)
