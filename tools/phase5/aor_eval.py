#!/usr/bin/env python3
"""Phase 5 P4: AOR per paper E.3.2 (predicted sibling-part box IoU).

For each test object and each mode (gt / perceived) evaluate the predicted
object at the five synchronized motion states (joint fraction 0, 0.25, 0.5,
0.75, 1 toward the far joint limit), take each link's visual mesh
axis-aligned bounding box in the object's own frame (before any reference
scale alignment), and average box IoU over predicted sibling-part pairs
(children of the same parent link) and states.  An object with no eligible
sibling pair scores 0.0.

    tools/run.sh python tools/phase5/aor_eval.py \
        --out /mnt/E/pixel2sim/runs_p5/metrics/aor_v2.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
TESTSET = DATA_ROOT / "testset_p3"
GT_RUN = DATA_ROOT / "runs_p3" / "p8_gt_fixed"
PERCEIVED_RUN = DATA_ROOT / "runs_p3" / "p8_perceived_20261212_055334"
FRACTIONS = [0.0, 0.25, 0.5, 0.75, 1.0]


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def _joint_target(joint: Any) -> tuple[float, float]:
    limits = getattr(joint, "limits", None)
    low, high = (-0.5, 0.5) if limits is None else (float(limits[0]), float(limits[1]))
    q0 = float(joint.q0)
    target = high if abs(high - q0) >= abs(q0 - low) else low
    return q0, target


def _body_visual_meshes(model: Any) -> dict[str, list[int]]:
    """body name -> visual mesh vertex arrays (world vertices computed later)."""
    import mujoco

    out: dict[str, list[int]] = {}
    for geom_id in range(model.ngeom):
        if int(model.geom_type[geom_id]) != int(mujoco.mjtGeom.mjGEOM_MESH):
            continue
        if int(model.geom_contype[geom_id]) != 0 or int(model.geom_conaffinity[geom_id]) != 0:
            continue
        body_id = int(model.geom_bodyid[geom_id])
        body_name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, body_id) or ""
        mesh_id = int(model.geom_dataid[geom_id])
        if not body_name or mesh_id < 0:
            continue
        out.setdefault(body_name, []).append(geom_id)
    return out


def _mesh_vertices(model: Any, data: Any, geom_id: int) -> np.ndarray:
    import mujoco

    mesh_id = int(model.geom_dataid[geom_id])
    start = int(model.mesh_vertadr[mesh_id])
    count = int(model.mesh_vertnum[mesh_id])
    verts = np.asarray(model.mesh_vert[start:start + count], dtype=float)
    geom_pos = np.asarray(data.geom_xpos[geom_id], dtype=float)
    geom_rot = np.asarray(data.geom_xmat[geom_id], dtype=float).reshape(3, 3)
    return verts @ geom_rot.T + geom_pos


def _state_boxes(model: Any, data: Any, body_geoms: dict[str, list[int]]
                 ) -> dict[str, list[list[list[float]]]]:
    boxes: dict[str, list[list[list[float]]]] = {}
    for body, geoms in body_geoms.items():
        points = np.concatenate([_mesh_vertices(model, data, g) for g in geoms], axis=0)
        boxes[body] = [points.min(axis=0).tolist(), points.max(axis=0).tolist()]
    return boxes


def evaluate_mode(object_id: str, run_root: Path) -> dict[str, Any]:
    import mujoco

    from p2s.dsl.twin.scene import run_program
    from p2s.metrics.articulation import average_overlap_ratio

    object_dir = run_root / "objects" / object_id
    asset_dir = object_dir
    if not (asset_dir / "object.xml").exists() and (
            object_dir / "score_build" / "object.xml").exists():
        asset_dir = object_dir / "score_build"
    result: dict[str, Any] = {"object_id": object_id, "aor": None,
                              "states": [], "pairs": [], "error": None}
    if not (object_dir / "program.py").exists():
        result["error"] = "program missing"
        return result
    program = object_dir / "program.py"
    try:
        spec = run_program(program, None)
        link_names = [link.name for link in spec.links]
        parent_of: dict[str, str | None] = {name: None for name in link_names}
        joint_targets: dict[str, tuple[float, float]] = {}
        for joint in spec.joints:
            parent_of[joint.child] = joint.parent
            joint_targets[joint.name] = _joint_target(joint)
        xml_path = asset_dir / "object.xml"
        model = mujoco.MjModel.from_xml_path(str(xml_path))
        data = mujoco.MjData(model)
        body_geoms = _body_visual_meshes(model)
        joint_adr: dict[str, int] = {}
        for jid in range(model.njnt):
            name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_JOINT, jid) or ""
            joint_adr[name] = jid
        state_boxes = []
        for fraction in FRACTIONS:
            data.qpos[:] = model.qpos0
            for name, (q0, target) in joint_targets.items():
                jid = joint_adr.get(name)
                if jid is None:
                    continue
                jtype = int(model.jnt_type[jid])
                if jtype not in (int(mujoco.mjtJoint.mjJNT_HINGE),
                                 int(mujoco.mjtJoint.mjJNT_SLIDE)):
                    continue
                data.qpos[int(model.jnt_qposadr[jid])] = q0 + (target - q0) * fraction
            mujoco.mj_forward(model, data)
            state_boxes.append(_state_boxes(model, data, body_geoms))
        summary = average_overlap_ratio(state_boxes, parent_of, link_names)
        result["aor"] = round(float(summary["aor"]), 4)
        result["pairs"] = summary["pairs"]
        result["states"] = [float(f) for f in FRACTIONS]
        result["state_boxes"] = state_boxes
    except Exception as exc:  # report per object, never break the table
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(DATA_ROOT / "runs_p5" / "metrics"
                                             / "aor_v2.json"))
    parser.add_argument("--only", default=None)
    args = parser.parse_args(argv)
    rows = [json.loads(line) for line in
            (TESTSET / "selection.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()]
    if args.only:
        wanted = set(args.only.split(","))
        rows = [row for row in rows if row["object_id"] in wanted]
    records = []
    for row in rows:
        object_id = row["object_id"]
        gt = evaluate_mode(object_id, GT_RUN)
        perceived = evaluate_mode(object_id, PERCEIVED_RUN)
        records.append({"object_id": object_id, "gt": gt, "perceived": perceived})
        print(f"[aor] {object_id}: gt={gt['aor']} perceived={perceived['aor']} "
              f"pairs={perceived['pairs']} err={perceived['error']}", flush=True)
    payload = {"schema_version": 2, "definition": "paper E.3.2 sibling box IoU",
               "fractions": FRACTIONS, "objects": records}
    _write_json(Path(args.out), payload)
    gt_values = [r["gt"]["aor"] for r in records if r["gt"]["aor"] is not None]
    perceived_values = [r["perceived"]["aor"] for r in records
                        if r["perceived"]["aor"] is not None]
    print(json.dumps({
        "objects": len(records),
        "gt_mean": round(float(np.mean(gt_values)), 4) if gt_values else None,
        "perceived_mean": (round(float(np.mean(perceived_values)), 4)
                           if perceived_values else None),
        "with_pairs": sum(1 for r in records if r["perceived"]["pairs"]),
    }, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
