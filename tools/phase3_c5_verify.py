#!/usr/bin/env python3
"""Verify the five delivered scene.xml files against the C5 evidence table.

Loads each combined scene, counts bodies/joints/free objects, and re-runs the
P-Pen scan directly on that file (no re-export) so the numbers are tied to the
delivered artifact rather than an intermediate run directory.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

RUNS = [
    "/mnt/E/pixel2sim/runs_p3/p8_scene_relax/robocasa_layout02_style01",
    "/mnt/E/pixel2sim/runs_p3/p8_scenes_relax4/robocasa_layout04_style03",
    "/mnt/E/pixel2sim/runs_p3/p8_scenes_relax4/robocasa_layout05_style05",
    "/mnt/E/pixel2sim/runs_p3/p8_scenes_relax79/robocasa_layout07_style07",
    "/mnt/E/pixel2sim/runs_p3/p8_scenes_relax79/robocasa_layout09_style09",
]


def main(argv: list[str] | None = None) -> int:
    import mujoco

    from p2s.scene.assembly import _fixture_exemptions, _load_free_objects
    from p2s.scene.scan import scene_scan

    out = {}
    for run_dir in RUNS:
        run = Path(run_dir)
        xml = run / "scene" / "scene.xml"
        model = mujoco.MjModel.from_xml_path(str(xml))
        names = [mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, i) or ""
                 for i in range(model.nbody)]
        object_bodies = sorted({name.split("__", 1)[0] for name in names
                                if "__" in name})
        free = _load_free_objects(run, object_bodies)
        free_present = sorted(oid for oid in free if oid in object_bodies)
        joints = {"free": 0, "hinge": 0, "slide": 0, "other": 0}
        for joint_id in range(model.njnt):
            jtype = int(model.jnt_type[joint_id])
            if jtype == int(mujoco.mjtJoint.mjJNT_FREE):
                joints["free"] += 1
            elif jtype == int(mujoco.mjtJoint.mjJNT_HINGE):
                joints["hinge"] += 1
            elif jtype == int(mujoco.mjtJoint.mjJNT_SLIDE):
                joints["slide"] += 1
            else:
                joints["other"] += 1
        exempt = _fixture_exemptions(object_bodies, free)
        scan = scene_scan(xml, exempt_objects=exempt, free_objects=free)
        report_path = run / "scene" / "scene_report.json"
        report = json.loads(report_path.read_text(encoding="utf-8")) \
            if report_path.exists() else {}
        recorded = report.get("scan") or {}
        interaction_path = run / "scene" / "interaction_report.json"
        interaction = (json.loads(interaction_path.read_text(encoding="utf-8"))
                       if interaction_path.exists() else None)
        out[run_dir] = {
            "scene_xml": str(xml),
            "bytes": xml.stat().st_size,
            "object_bodies": len(object_bodies),
            "objects": object_bodies,
            "bodies_total_including_world": int(model.nbody),
            "joints": joints,
            "joints_movable_total": joints["hinge"] + joints["slide"],
            "free_objects_present": free_present,
            "scan_from_file": {k: scan.get(k) for k in (
                "total_pairs", "exempt_pairs", "checked_pairs",
                "penetrating_pairs", "ppen_percent", "max_penetration_m",
                "ppen_percent_no_exempt")},
            "scan_matches_scene_report": all(
                scan.get(k) == recorded.get(k) for k in
                ("total_pairs", "exempt_pairs", "checked_pairs",
                 "penetrating_pairs", "ppen_percent", "max_penetration_m")),
            "interaction_report": (str(interaction_path)
                                   if interaction is not None else None),
            "interaction": ({
                "ok": interaction.get("ok"),
                "joints_checked": interaction.get("joints_checked"),
                "free_bodies_pushed": interaction.get("free_bodies_pushed"),
                "failures": interaction.get("failures"),
                "joint_checks": interaction.get("joint_checks"),
                "free_body_checks": interaction.get("free_body_checks"),
            } if interaction else None),
        }
        print(json.dumps({run.name: out[run_dir]}, ensure_ascii=False),
              flush=True)
    Path("/mnt/E/pixel2sim/runs_p3/c5_verify.json").write_text(
        json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("WROTE /mnt/E/pixel2sim/runs_p3/c5_verify.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
