import json
from pathlib import Path

a = json.load(open('runs/phase2/dev_gt/summary_gt14.json'))
b = json.load(open('runs/phase2/dev_gt/summary.json'))
by = {p['program']: p for p in b['programs']}
print(f"{'program':26s} {'gt14 min':>8s} {'gt14 rec':>8s} {'gt15 min':>8s} {'gt15 rec':>8s}")
for p in a['programs']:
    q = by.get(p['program'])
    if not q:
        continue
    print(f"{p['program']:26s} {min(s['framed_iou'] for s in p['seeds']):8.3f} "
          f"{p['param_recovered']:8d} {min(s['framed_iou'] for s in q['seeds']):8.3f} "
          f"{q['param_recovered']:8d}")
print('gt14 totals', a['totals'])
print('gt15 totals', b['totals'])
