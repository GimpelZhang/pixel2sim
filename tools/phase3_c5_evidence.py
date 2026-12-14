import json
from pathlib import Path
from p2s.scene.assembly import export_scene

dirs = [
    "/mnt/E/pixel2sim/runs_p3/p8_scene_relax/robocasa_layout02_style01",
    "/mnt/E/pixel2sim/runs_p3/p8_scenes_relax4/robocasa_layout04_style03",
    "/mnt/E/pixel2sim/runs_p3/p8_scenes_relax4/robocasa_layout05_style05",
    "/mnt/E/pixel2sim/runs_p3/p8_scenes_relax79/robocasa_layout07_style07",
    "/mnt/E/pixel2sim/runs_p3/p8_scenes_relax79/robocasa_layout09_style09",
]
out = {}
for d in dirs:
    run = Path(d)
    meta = run / "scene" / "free_objects.json"
    meta.write_text(json.dumps({"free_objects": ["counter_box", "counter_cylinder"],
                                "source": "planner plan: 2 movable counter objects"},
                               indent=2) + "\n", encoding="utf-8")
    report = export_scene(run)
    scan = report["scan"]
    out[d] = {k: scan.get(k) for k in (
        "total_pairs", "exempt_pairs", "checked_pairs", "penetrating_pairs",
        "penetrating_pairs_no_exempt", "ppen_percent", "ppen_percent_checked",
        "ppen_percent_no_exempt", "exempt_by_reason", "max_penetration_m",
        "max_penetration_all_m", "tol_m")}
    out[d]["passed"] = report["passed"]
    out[d]["objects"] = [o["object_id"] for o in report.get("objects", [])]
    out[d]["exempt_list"] = scan.get("exempt_list", [])
    out[d]["details"] = scan.get("details", [])
    print(json.dumps({Path(d).name: {k: v for k, v in out[d].items()
                                     if k not in ("exempt_list", "details")}},
                     ensure_ascii=False), flush=True)
Path("/mnt/E/pixel2sim/runs_p3/c5_evidence.json").write_text(
    json.dumps(out, indent=2, ensure_ascii=False) + "\n")
print("WROTE /mnt/E/pixel2sim/runs_p3/c5_evidence.json")
