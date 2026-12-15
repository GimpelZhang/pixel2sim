#!/usr/bin/env python3
"""Phase 4 P5/D6 (CP2 follow-up): five-state articulation metrics.

Renders GT part masks at five synchronized motion states with the same Blender
renderer that produced the rest-state GT masks, renders the reconstructed
program at the same joint fractions with MuJoCo, then computes:

  * AS-gIoU over the five states (Hungarian part matching per view);
  * AOR: mean geodesic rotation error between matched part PCA frames, over
    states (minimum over the 24 proper axis permutations, because part local
    frames are arbitrary).

    tools/run.sh python tools/phase4/articulation_eval.py --render-gt \
        --set /mnt/E/pixel2sim/testset_p3 --dataset /mnt/E/pixel2sim/datasets/NeoWorld-10K
    tools/run.sh python tools/phase4/articulation_eval.py --evaluate \
        --out /mnt/E/pixel2sim/runs_p4/metrics/articulation.json
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
TESTSET = DATA_ROOT / "testset_p3"
DATASET = DATA_ROOT / "datasets" / "NeoWorld-10K"
GT_RUN = DATA_ROOT / "runs_p3" / "p8_gt_fixed"
PERCEIVED_RUN = DATA_ROOT / "runs_p3" / "p8_perceived_20261212_055334"
STATES = 5
FRACTIONS = [0.0, 0.25, 0.5, 0.75, 1.0]
VIEW_ORDER = ["front", "isometric", "side", "top_front_30"]


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def _rotation_about_axis(axis: np.ndarray, angle: float) -> np.ndarray:
    axis = np.asarray(axis, dtype=float)
    norm = np.linalg.norm(axis)
    if norm < 1e-12:
        return np.eye(4)
    x, y, z = axis / norm
    c, s = math.cos(angle), math.sin(angle)
    c1 = 1.0 - c
    return np.array([
        [c + x * x * c1, x * y * c1 - z * s, x * z * c1 + y * s, 0.0],
        [y * x * c1 + z * s, c + y * y * c1, y * z * c1 - x * s, 0.0],
        [z * x * c1 - y * s, z * y * c1 + x * s, c + z * z * c1, 0.0],
        [0.0, 0.0, 0.0, 1.0]])


def _translation(axis: np.ndarray, distance: float) -> np.ndarray:
    out = np.eye(4)
    axis = np.asarray(axis, dtype=float)
    norm = np.linalg.norm(axis)
    if norm > 1e-12:
        out[:3, 3] = axis / norm * float(distance)
    return out


def _joint_value(joint: dict[str, Any], fraction: float) -> float:
    limits = joint.get("limits") or [0.0, 0.5]
    low, high = float(limits[0]), float(limits[1])
    q0 = float(joint.get("q0") or 0.0)
    # Move from q0 toward the far limit so every joint sweeps its range.
    target = high if abs(high - q0) >= abs(q0 - low) else low
    return q0 + (target - q0) * float(fraction)


def gt_link_transforms(articulation: dict[str, Any], fraction: float
                       ) -> dict[str, np.ndarray]:
    """World-from-link matrices in the object frame at one motion fraction."""
    from p2s.eval_benchmark.p2.cameras import root_inverse

    m_inv = root_inverse(articulation)
    links = {link["name"]: link for link in articulation.get("links") or []}
    rest = {name: m_inv @ np.asarray(link.get("world_from_link_at_rest") or np.eye(4),
                                     dtype=float)
            for name, link in links.items()}
    root = articulation.get("root_link")
    if root is None:
        children = {joint.get("child") for joint in articulation.get("joints") or []}
        root = next((name for name in links if name not in children), None)
    joints_by_parent: dict[str, list[dict[str, Any]]] = {}
    for joint in articulation.get("joints") or []:
        joints_by_parent.setdefault(joint.get("parent"), []).append(joint)
    deltas: dict[str, np.ndarray] = {root: np.eye(4)}

    def visit(parent: str) -> None:
        delta_parent = deltas.get(parent, np.eye(4))
        for joint in joints_by_parent.get(parent, []):
            child = joint.get("child")
            if child not in rest:
                continue
            origin = joint.get("origin_object_xyz")
            axis = joint.get("axis_object_xyz") or joint.get("axis_xyz")
            if origin is None:
                origin = (joint.get("frame") or {}).get("origin_xyz") or (0, 0, 0)
            if axis is None:
                continue
            origin_world = delta_parent[:3, :3] @ np.asarray(origin, dtype=float) \
                + delta_parent[:3, 3]
            axis_world = delta_parent[:3, :3] @ np.asarray(axis, dtype=float)
            value = _joint_value(joint, fraction)
            relative = np.eye(4)
            relative[:3, 3] = origin_world
            if str(joint.get("joint_type", "")).lower().startswith("prismatic"):
                motion = _translation(axis_world, value)
            else:
                motion = _rotation_about_axis(axis_world, value)
            delta_child = relative @ motion @ np.linalg.inv(relative) @ delta_parent
            deltas[child] = delta_child
            visit(child)

    if root is not None:
        visit(root)
    # Links not reached by a joint keep their rest transform.
    return {name: deltas.get(name, np.eye(4)) @ rest[name] for name in rest}


def render_gt_states(object_id: str, testset: Path, dataset: Path,
                     *, force: bool = False) -> dict[str, Any]:
    from p2s.eval_benchmark.p2.render import _restore_mask_orientation, _run_render

    gt_root = testset / "_gt" / object_id
    articulation = json.loads((gt_root / "articulation.json").read_text(encoding="utf-8"))
    cameras = testset / object_id / "cameras.json"
    meshes_by_link = {}
    for link in articulation["links"]:
        mesh = link.get("mesh")
        if not mesh:
            continue
        path = dataset / "objects" / object_id / mesh
        if not path.exists():
            raise FileNotFoundError(str(path))
        meshes_by_link[link["name"]] = [str(path)]
    results = []
    for index, fraction in enumerate(FRACTIONS[:STATES]):
        state_dir = gt_root / "states" / f"state{index}"
        marker = state_dir / "gt" / "mask_parts"
        if marker.is_dir() and not force:
            results.append({"state": index, "path": str(state_dir), "skipped": True})
            continue
        if state_dir.exists():
            shutil.rmtree(state_dir)
        state_dir.mkdir(parents=True)
        transforms = gt_link_transforms(articulation, fraction)
        links = [{"name": name, "meshes": meshes_by_link[name],
                  "matrix": transforms[name].tolist()}
                 for name in meshes_by_link]
        request = {"mode": "render", "out": str(state_dir.resolve()),
                   "cameras": str(cameras.resolve()), "links": links,
                   "render_rgb": False, "samples": 1}
        payload = _run_render(request, state_dir, timeout=1800.0)
        _restore_mask_orientation(state_dir)
        results.append({"state": index, "fraction": fraction,
                        "path": str(state_dir), "ok": bool(payload.get("ok"))})
        print(f"[articulation] {object_id} state {index} rendered", flush=True)
    return {"object_id": object_id, "states": results}


def _load_png_mask(path: Path) -> np.ndarray:
    from PIL import Image

    return np.asarray(Image.open(path).convert("L")) > 127


def _gt_state_masks(gt_root: Path) -> list[dict[str, dict[str, Any]]]:
    states = []
    for index in range(STATES):
        state_dir = gt_root / "states" / f"state{index}" / "gt" / "mask_parts"
        per_view: dict[str, dict[str, Any]] = {}
        if not state_dir.is_dir():
            states.append(per_view)
            continue
        for part_dir in sorted(state_dir.iterdir()):
            if not part_dir.is_dir():
                continue
            for view in VIEW_ORDER:
                path = part_dir / f"{view}.png"
                if path.exists():
                    per_view.setdefault(view, {})[part_dir.name] = _load_png_mask(path)
        states.append(per_view)
    return states


def _recon_state_masks(object_dir: Path, *, fractions: list[float],
                       asset_dir: Path | None = None,
                       cameras_path: Path | None = None,
                       pose_path: Path | None = None
                       ) -> list[dict[str, dict[str, Any]]]:
    """Render reconstructed part masks at the given joint fractions (MuJoCo)."""
    os.environ.setdefault("MUJOCO_GL", "egl")
    import mujoco

    from p2s.metrics.render_object import _link_masks, prepare_object_xml
    from p2s.dsl.twin.scene import run_program

    asset_dir = asset_dir or object_dir
    program = object_dir / "program.py"
    if not program.exists():
        program = asset_dir / "program.py"
    spec = run_program(program, None)
    joint_info = {}
    for joint in spec.joints:
        name = joint.name
        limits = joint.limits
        if limits is None:
            low, high = -0.5, 0.5
        else:
            low, high = float(limits[0]), float(limits[1])
        q0 = float(joint.q0)
        target = high if abs(high - q0) >= abs(q0 - low) else low
        joint_info[name] = (q0, target)
    cameras_path = cameras_path or (object_dir / "cameras.json")
    cameras = json.loads(cameras_path.read_text(encoding="utf-8"))
    width = int((cameras.get("resolution") or [768, 768])[0])
    height = int((cameras.get("resolution") or [768, 768])[1])
    xml_path, _, _ = prepare_object_xml(asset_dir, cameras_path,
                                        out_path=asset_dir / "_art_render.xml",
                                        pose_path=pose_path)
    try:
        model = mujoco.MjModel.from_xml_path(str(xml_path))
        data = mujoco.MjData(model)
        renderer = mujoco.Renderer(model, height=height, width=width)
        joint_adr = {}
        for joint_id in range(model.njnt):
            name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_JOINT, joint_id)
            if name in joint_info:
                joint_adr[name] = (int(model.jnt_qposadr[joint_id]),
                                   int(model.jnt_type[joint_id]))
        states = []
        for fraction in fractions:
            data.qpos[:] = model.qpos0
            for name, (q0, target) in joint_info.items():
                if name not in joint_adr:
                    continue
                adr, jtype = joint_adr[name]
                if jtype in (int(mujoco.mjtJoint.mjJNT_HINGE),
                             int(mujoco.mjtJoint.mjJNT_SLIDE)):
                    data.qpos[adr] = q0 + (target - q0) * float(fraction)
            mujoco.mj_forward(model, data)
            per_view: dict[str, dict[str, Any]] = {}
            for view in cameras.get("views") or []:
                name = str(view["name"])
                renderer.update_scene(data, camera=name)
                renderer.enable_segmentation_rendering()
                segmentation = np.asarray(renderer.render())
                per_view[name] = _link_masks(model, segmentation)
            states.append(per_view)
        renderer.close()
        return states
    finally:
        try:
            xml_path.unlink()
        except OSError:
            pass


_MESH_CACHE: dict[str, np.ndarray] = {}


def _load_mesh_vertices(path: Path) -> np.ndarray:
    import trimesh

    key = str(path)
    if key not in _MESH_CACHE:
        loaded = trimesh.load(path, force="mesh", process=False)
        _MESH_CACHE[key] = np.asarray(loaded.vertices, dtype=float)
    return _MESH_CACHE[key]


def _pca_frame(vertices: np.ndarray) -> np.ndarray:
    if len(vertices) > 20000:
        step = max(1, len(vertices) // 20000)
        vertices = vertices[::step]
    centered = vertices - vertices.mean(axis=0)
    covariance = centered.T @ centered
    _, eigenvectors = np.linalg.eigh(covariance)
    order = np.argsort(np.linalg.eigvalsh(covariance))[::-1]
    frame = eigenvectors[:, order]
    if np.linalg.det(frame) < 0:
        frame[:, 2] *= -1.0
    return frame


def _min_axis_permutation_angle(first: np.ndarray, second: np.ndarray,
                                permutations: list[np.ndarray]) -> float:
    best = math.pi
    for permutation in permutations:
        relative = first.T @ second @ permutation
        cosine = max(-1.0, min(1.0, (float(np.trace(relative)) - 1.0) / 2.0))
        best = min(best, math.acos(cosine))
    return best


def _signed_permutations() -> list[np.ndarray]:
    out = []
    for perm in itertools.permutations(range(3)):
        for signs in itertools.product((-1.0, 1.0), repeat=3):
            matrix = np.zeros((3, 3))
            for row, (col, sign) in enumerate(zip(perm, signs)):
                matrix[row, col] = sign
            if np.linalg.det(matrix) > 0:
                out.append(matrix)
    return out


def evaluate_object(object_id: str, run_root: Path, *,
                    gt_masks: list[dict[str, dict[str, Any]]]) -> dict[str, Any]:
    from p2s.metrics.articulation import aor, match_parts
    from p2s.metrics.render_object import _link_masks
    from p2s.metrics.similarity import hungarian_match

    object_dir = run_root / "objects" / object_id
    result: dict[str, Any] = {"object_id": object_id,
                              "as_giou_5state": None, "aor": None,
                              "states": [], "error": None}
    if not (object_dir / "program.py").exists():
        result["error"] = "program missing"
        return result
    asset_dir = object_dir
    if not (asset_dir / "object.xml").exists() and (
            object_dir / "score_build" / "object.xml").exists():
        asset_dir = object_dir / "score_build"
    cameras_path = object_dir / "cameras.json"
    pose_path = object_dir / "fit.json"
    try:
        recon_states = _recon_state_masks(
            object_dir, fractions=FRACTIONS, asset_dir=asset_dir,
            cameras_path=cameras_path, pose_path=pose_path)
        # AS-gIoU over the five states.
        state_ious = []
        for index in range(STATES):
            view_values = []
            for view in VIEW_ORDER:
                gt_view = gt_masks[index].get(view) if index < len(gt_masks) else None
                recon_view = recon_states[index].get(view) if index < len(recon_states) else None
                if not gt_view or not recon_view:
                    continue
                matched = match_parts(recon_view, gt_view)
                if matched["mean_iou"] is not None:
                    view_values.append(matched["mean_iou"])
            state_value = float(np.mean(view_values)) if view_values else None
            state_ious.append(state_value)
            result["states"].append({"state": index,
                                     "as_giou": state_value})
        valid = [value for value in state_ious if value is not None]
        result["as_giou_5state"] = float(np.mean(valid)) if valid else None
    except Exception as exc:
        result["error"] = f"as_giou: {type(exc).__name__}: {exc}"
    try:
        # AOR: PCA frames of matched part meshes over the five states.
        articulation = json.loads((TESTSET / "_gt" / object_id / "articulation.json")
                                  .read_text(encoding="utf-8"))
        gt_meshes = {}
        for link in articulation.get("links") or []:
            mesh = link.get("mesh")
            if not mesh:
                continue
            path = DATASET / "objects" / object_id / mesh
            if path.exists():
                gt_meshes[link["name"]] = _load_mesh_vertices(path)
        recon_meshes = {}
        for path in sorted((asset_dir / "meshes" / "visual").glob("*.obj")):
            recon_meshes[path.stem] = _load_mesh_vertices(path)
        # Match part names at the rest state using masks.
        rest_gt = gt_masks[0].get(VIEW_ORDER[0]) if gt_masks else None
        rest_recon = _recon_state_masks(
            object_dir, fractions=[0.0], asset_dir=asset_dir,
            cameras_path=cameras_path, pose_path=pose_path)[0].get(VIEW_ORDER[0])
        pairs = []
        if rest_gt and rest_recon:
            pairs = [(recon, gt) for recon, gt, _iou in
                     match_parts(rest_recon, rest_gt)["pairs"]]
        permutations = _signed_permutations()
        aor_values = []
        for fraction in FRACTIONS[:STATES]:
            transforms = gt_link_transforms(articulation, fraction)
            # GT part PCA frames.
            gt_frames = {}
            for name, vertices in gt_meshes.items():
                matrix = transforms.get(name)
                if matrix is None:
                    continue
                world = vertices @ matrix[:3, :3].T + matrix[:3, 3]
                gt_frames[name] = _pca_frame(world)
            recon_frames = _recon_frames_for_fraction(
                object_dir, fraction, recon_meshes, asset_dir=asset_dir,
                cameras_path=cameras_path, pose_path=pose_path)
            state_values = []
            for recon_name, gt_name in pairs:
                if recon_name not in recon_frames or gt_name not in gt_frames:
                    continue
                state_values.append(_min_axis_permutation_angle(
                    recon_frames[recon_name], gt_frames[gt_name], permutations))
            if state_values:
                aor_values.extend(state_values)
        result["aor"] = float(np.mean(aor_values)) if aor_values else None
    except Exception as exc:
        result["error"] = ((result.get("error") or "") +
                           f" aor: {type(exc).__name__}: {exc}").strip()
    return result


def _recon_frames_for_fraction(object_dir: Path, fraction: float,
                               meshes: dict[str, np.ndarray], *,
                               asset_dir: Path | None = None,
                               cameras_path: Path | None = None,
                               pose_path: Path | None = None
                               ) -> dict[str, np.ndarray]:
    """PCA frame of each reconstructed link mesh at one joint fraction."""
    os.environ.setdefault("MUJOCO_GL", "egl")
    import mujoco

    from p2s.dsl.twin.scene import run_program
    from p2s.metrics.render_object import prepare_object_xml

    asset_dir = asset_dir or object_dir
    program = object_dir / "program.py"
    if not program.exists():
        program = asset_dir / "program.py"
    spec = run_program(program, None)
    joint_info = {}
    for joint in spec.joints:
        limits = joint.limits or (-0.5, 0.5)
        low, high = float(limits[0]), float(limits[1])
        q0 = float(joint.q0)
        target = high if abs(high - q0) >= abs(q0 - low) else low
        joint_info[joint.name] = (q0, target)
    cameras_path = cameras_path or (object_dir / "cameras.json")
    xml_path, _, _ = prepare_object_xml(asset_dir, cameras_path,
                                        out_path=asset_dir / "_art_frames.xml",
                                        pose_path=pose_path)
    try:
        model = mujoco.MjModel.from_xml_path(str(xml_path))
        data = mujoco.MjData(model)
        data.qpos[:] = model.qpos0
        for joint_id in range(model.njnt):
            name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_JOINT, joint_id)
            if name not in joint_info:
                continue
            jtype = int(model.jnt_type[joint_id])
            if jtype not in (int(mujoco.mjtJoint.mjJNT_HINGE),
                             int(mujoco.mjtJoint.mjJNT_SLIDE)):
                continue
            q0, target = joint_info[name]
            data.qpos[int(model.jnt_qposadr[joint_id])] = q0 + (target - q0) * float(fraction)
        mujoco.mj_forward(model, data)
        frames = {}
        for body_id in range(1, model.nbody):
            name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, body_id) or ""
            if name not in meshes:
                continue
            rotation = np.asarray(data.xmat[body_id], dtype=float).reshape(3, 3)
            position = np.asarray(data.xpos[body_id], dtype=float)
            world = meshes[name] @ rotation.T + position
            frames[name] = _pca_frame(world)
        return frames
    finally:
        try:
            xml_path.unlink()
        except OSError:
            pass


def render_all(testset: Path, dataset: Path, limit: int | None = None,
               objects: set[str] | None = None) -> int:
    rows = [json.loads(line) for line in
            (testset / "selection.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()]
    if objects:
        rows = [row for row in rows if row["object_id"] in objects]
    if limit:
        rows = rows[:limit]
    summaries = []
    for row in rows:
        try:
            summary = render_gt_states(row["object_id"], testset, dataset)
            summaries.append(summary)
        except Exception as exc:
            print(f"[articulation] {row['object_id']} failed: "
                  f"{type(exc).__name__}: {exc}", flush=True)
            summaries.append({"object_id": row["object_id"], "error": str(exc)})
    return 0


def evaluate_all(testset: Path, out_path: Path, limit: int | None = None,
                 objects: set[str] | None = None) -> int:
    rows = [json.loads(line) for line in
            (testset / "selection.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()]
    if objects:
        rows = [row for row in rows if row["object_id"] in objects]
    if limit:
        rows = rows[:limit]
    records = []
    for row in rows:
        object_id = row["object_id"]
        partial = out_path.with_name(f".{object_id}.partial.json")
        cmd = [sys.executable, str(Path(__file__).resolve()), "--object", object_id,
               "--set", str(testset), "--partial-out", str(partial)]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if partial.exists():
            record = json.loads(partial.read_text(encoding="utf-8"))
            partial.unlink()
        else:
            record = {"object_id": object_id, "error":
                      f"child failed rc={proc.returncode}: "
                      f"{(proc.stdout + proc.stderr)[-500:]}"}
        records.append(record)
        gt = record.get("gt") or {}
        perceived = record.get("perceived") or {}
        print(f"[articulation] {object_id}: "
              f"as5_gt={gt.get('as_giou_5state')} aor_gt={gt.get('aor')} "
              f"as5_perc={perceived.get('as_giou_5state')} "
              f"aor_perc={perceived.get('aor')}", flush=True)
    _write_json(out_path, {"schema_version": 1, "states": STATES,
                           "fractions": FRACTIONS, "objects": records})
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--set", default=str(TESTSET))
    parser.add_argument("--dataset", default=str(DATASET))
    parser.add_argument("--render-gt", action="store_true")
    parser.add_argument("--evaluate", action="store_true")
    parser.add_argument("--object", default=None, help="evaluate one object (child mode)")
    parser.add_argument("--partial-out", default=None)
    parser.add_argument("--out", default=str(DATA_ROOT / "runs_p4" / "metrics"
                                             / "articulation.json"))
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--objects", default=None)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)
    if args.object:
        gt_masks = _gt_state_masks(Path(args.set) / "_gt" / args.object)
        record = {"object_id": args.object}
        for mode, run_root in (("gt", GT_RUN), ("perceived", PERCEIVED_RUN)):
            record[mode] = evaluate_object(args.object, run_root,
                                           gt_masks=gt_masks)
        if args.partial_out:
            _write_json(Path(args.partial_out), record)
        else:
            print(json.dumps(record, indent=1)[:2000])
        return 0
    objects = set(args.objects.split(",")) if args.objects else None
    if args.render_gt:
        # render_gt_states honours --force through the env-free path below.
        rows = [json.loads(line) for line in
                (Path(args.set) / "selection.jsonl").read_text(encoding="utf-8")
                .splitlines() if line.strip()]
        if objects:
            rows = [row for row in rows if row["object_id"] in objects]
        if args.limit:
            rows = rows[:args.limit]
        for row in rows:
            try:
                render_gt_states(row["object_id"], Path(args.set),
                                 Path(args.dataset), force=args.force)
            except Exception as exc:
                print(f"[articulation] {row['object_id']} failed: "
                      f"{type(exc).__name__}: {exc}", flush=True)
        return 0
    if args.evaluate:
        return evaluate_all(Path(args.set), Path(args.out), args.limit, objects)
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
