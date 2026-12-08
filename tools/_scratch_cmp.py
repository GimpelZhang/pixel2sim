import json
from pathlib import Path

truth = {
    "bowl_revolve": {"r_in": 0.020, "r_base": 0.080, "r_rim": 0.100, "z_mid": 0.060,
                     "z_top": 0.100, "r_inner": 0.090, "r_bottom": 0.070, "z_floor": 0.010},
    "piston": {"guide_w": 0.02, "guide_l": 0.30, "guide_h": 0.08, "guide_x": 0.03,
               "z0": 0.10, "rod_w": 0.04, "rod_l": 0.35, "rod_h": 0.05, "travel": 0.10},
    "bottle_cylinder": {"R": 0.045, "H": 0.20, "neck_r": 0.014, "neck_h": 0.05},
}
strong = {"bowl_revolve": ["r_base", "r_rim", "z_top"],
          "piston": ["guide_w", "guide_l", "guide_h", "guide_x", "z0", "rod_l"],
          "bottle_cylinder": ["R", "H"]}
for prog, names in strong.items():
    print("==", prog)
    for seed in range(5):
        out = []
        for label, path in (("base", f"runs/phase2/dev_gt/{prog}/seed{seed}.json"),
                            ("cos", f"runs/phase2/experiments/cos300/{prog}_seed{seed}.json")):
            try:
                d = json.load(open(path))
            except FileNotFoundError:
                out.append(f"{label}: missing"); continue
            errs = {k: abs(d["parameters"][k] - truth[prog][k]) / truth[prog][k] for k in names}
            worst = max(errs, key=errs.get)
            out.append(f"{label}: {worst} {errs[worst]:.0%} loss={d['search_loss']:.3f} "
                       f"framed={d['framed_iou']:.3f} dur={d['duration_s']:.1f}")
        print(f"  seed{seed} " + " | ".join(out))
