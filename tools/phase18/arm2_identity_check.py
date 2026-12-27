"""Assignment-free vs assignment-based ARM2 comparison (zero calls).
Identity pairing: each planned object -> the GT that the OFF-ARM (delivered)
assignment maps it to; then count GT whose paired SAM box is within Obj tol.
"""
import sys, json
from pathlib import Path
import numpy as np
REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))
from tools.phase18.gap_budget import (BASE, GT_ROOT, P2_ROOT, OFF_ARM, GT_DEPTH_CACHE,
    SCENES, _backproject, _read, _robust_box, _tol, _gt_center, _views)
from tools.phase14.entity_eval import _alignment
from tools.phase8.gap_closure_eval import (assign_predictions_to_gt, transform_box,
    predicted_object_boxes)

tot=0; pass_id=0; pass_assign=0; pair_bad=0
for scene in SCENES:
    gt_objects=_read(GT_ROOT/scene/'gt_objects.json').get('objects') or []
    run_dir=OFF_ARM/scene
    plan=_read(run_dir/'scene'/'plan.json')
    plan_map={str(e.get('object_id')):e for e in plan.get('objects') or []}
    alignment=_alignment(scene)
    gt_views=_views(_read(GT_ROOT/scene/'cameras.json'))
    # SAM boxes (GT depth + GT cameras, same as ARM2)
    preds={}
    for oid in plan_map:
        obj_dir=run_dir/'objects'/oid
        md,dd=obj_dir/'evidence'/'mask',obj_dir/'evidence'/'depth'
        if not md.is_dir(): continue
        pts=[]
        for mp in sorted(md.glob('*.npy')):
            v=mp.stem; dp=dd/f'{v}.npy'; gdp=GT_DEPTH_CACHE/scene/f'{v}.npy'
            if not dp.exists() or not gdp.exists(): continue
            view=gt_views.get(v)
            if view is None: continue
            p=_backproject(np.load(mp), np.load(gdp), view)
            if len(p): pts.append(p)
        if not pts: continue
        box=_robust_box(np.concatenate(pts,axis=0))
        if box is None: continue
        preds[oid]={'center':((box[0]+box[1])/2.0).tolist(),'min':box[0].tolist(),'max':box[1].tolist()}
    # reference pairing: OFF-ARM delivered boxes -> frozen assignment
    raw=predicted_object_boxes(run_dir/'scene'/'scene.xml')
    delivered={oid:transform_box(b,alignment) for oid,b in raw.items()}
    ref=assign_predictions_to_gt(gt_objects, delivered, plan_map, version='semantic_v2')
    # SAM boxes assignment
    got=assign_predictions_to_gt(gt_objects, preds, plan_map, version='semantic_v2')
    for gt in gt_objects:
        gid=str(gt['id']); gc=_gt_center(gt); tol=_tol(gt)
        tot+=1
        # identity: the prediction(s) the REFERENCE assignment gives this GT
        comps=[c for c in ref['assignments'].get(gid,[]) if c in preds]
        ok_id=False
        if comps:
            cs=[np.asarray(preds[c]['center'],float) for c in comps]
            c=np.mean(cs,axis=0)
            ok_id=float(np.linalg.norm(c-gc))<=tol
        pass_id+=int(ok_id)
        row=(got['merged'] or {}).get(gid)
        ok_as=False
        if row and row.get('center') is not None:
            ok_as=float(np.linalg.norm(np.asarray(row['center'],float)-gc))<=tol
        pass_assign+=int(ok_as)
        if ok_id!=ok_as: pair_bad+=1
print(f'ARM2 identity-paired : {pass_id}/{tot} = {pass_id/tot:.4f}')
print(f'ARM2 assignment-based: {pass_assign}/{tot} = {pass_assign/tot:.4f}')
print(f'differing GTs: {pair_bad}')
