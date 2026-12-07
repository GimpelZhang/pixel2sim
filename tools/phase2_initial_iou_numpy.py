#!/usr/bin/env python3
"""P4 initial IoU of the drafted programs, without torch.

Evaluates the draft's boxes and joint poses with numpy, rasterizes the
silhouette with the same CPU rasterizer used by `p2s parity`, and compares to
the P3 GT masks at 256x256.
"""

from __future__ import annotations

import argparse
import json
import math
import runpy
from pathlib import Path

import numpy as np

from p2s.eval_benchmark.p2.cameras import iou, silhouette
from p2s.physics_export.transforms import rotation_matrix


def _box(size, center, rpy):
    hx, hy, hz = (float(v) / 2 for v in size)
    verts = np.array([[-hx, -hy, -hz], [hx, -hy, -hz], [hx, hy, -hz], [-hx, hy, -hz],
                      [-hx, -hy, hz], [hx, -hy, hz], [hx, hy, hz], [-hx, hy, hz]])
    rot = rotation_matrix(rpy)
    verts = verts @ rot.T + np.asarray(center, dtype=float)
    quads = [[0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4],
             [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]]
    faces = []
    for q in quads:
        faces += [[q[0], q[1], q[2]], [q[0], q[2], q[3]]]
    return verts, np.array(faces, dtype=np.int64)


def _cylinder(radius, height, center, rpy, segments=32):
    radius, height = float(radius), float(height)
    angles = np.arange(segments) * (2 * math.pi / segments)
    ring = np.stack([radius * np.cos(angles), radius * np.sin(angles)], axis=1)
    bot = np.concatenate([ring, np.full((segments, 1), -height / 2)], axis=1)
    top = np.concatenate([ring, np.full((segments, 1), height / 2)], axis=1)
    bc = np.array([[0.0, 0.0, -height / 2]])
    tc = np.array([[0.0, 0.0, height / 2]])
    verts = np.concatenate([bc, tc, bot, top], axis=0)
    faces = []
    for k in range(segments):
        k2 = (k + 1) % segments
        faces.append([2 + k, 2 + k2, 2 + segments + k2])
        faces.append([2 + k, 2 + segments + k2, 2 + segments + k])
        faces.append([0, 2 + k2, 2 + k])
        faces.append([1, 2 + segments + k, 2 + segments + k2])
    faces = np.array(faces, dtype=np.int64)
    rot = rotation_matrix(rpy)
    verts = verts @ rot.T + np.asarray(center, dtype=float)
    return verts, faces


def _motion(joint):
    q0 = float(joint.q0)
    ident = np.eye(4)
    axis = np.asarray(joint.axis, dtype=float)
    axis /= max(np.linalg.norm(axis), 1e-12)
    if joint.type in ("revolute", "continuous") and abs(q0) > 0:
        k = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]],
                      [-axis[1], axis[0], 0]])
        rot = np.eye(3) + np.sin(q0) * k + (1 - np.cos(q0)) * (k @ k)
        ident[:3, :3] = rot
    elif joint.type == "prismatic" and abs(q0) > 0:
        ident[:3, 3] = axis * q0
    return ident


def _link_poses(spec):
    by_child = {j.child: j for j in spec.joints}
    cache = {}

    def pose(name, depth=0):
        if name in cache:
            return cache[name]
        joint = by_child.get(name)
        if joint is None:
            out = np.eye(4)
        else:
            origin = np.eye(4)
            origin[:3, :3] = rotation_matrix(joint.origin_rpy)
            origin[:3, 3] = joint.origin_xyz
            out = pose(joint.parent, depth + 1) @ origin @ _motion(joint)
        cache[name] = out
        return out

    return {link.name: pose(link.name) for link in spec.links}


def evaluate(program: Path, cameras: dict, size: int = 256) -> dict:
    spec = runpy.run_path(str(program))["p"].spec
    poses = _link_poses(spec)
    verts_all, faces_all, offset = [], [], 0
    for link in spec.links:
        for solid in link.solids:
            if solid.primitive == "box":
                verts, faces = _box(solid.params["size"], solid.pose.xyz,
                                    solid.pose.rpy)
            elif solid.primitive == "cylinder":
                verts, faces = _cylinder(solid.params["radius"],
                                         solid.params["height"],
                                         solid.pose.xyz, solid.pose.rpy)
            else:
                continue
            pose = poses[link.name]
            verts = verts @ pose[:3, :3].T + pose[:3, 3]
            verts_all.append(verts)
            faces_all.append(faces + offset)
            offset += len(verts)
    if not verts_all:
        return {"mean_iou": 0.0}
    verts = np.concatenate(verts_all)
    faces = np.concatenate(faces_all)
    values = []
    from PIL import Image
    origin = cameras.get("resolution", [size, size])
    sx, sy = size / float(origin[0]), size / float(origin[1])
    for view in cameras["views"]:
        scaled = dict(view)
        k = np.asarray(view["K"], dtype=float).copy()
        k[0, 0] *= sx
        k[0, 2] *= sx
        k[1, 1] *= sy
        k[1, 2] *= sy
        scaled["K"] = k.tolist()
        pred = silhouette(verts, faces, scaled, size)
        target = np.asarray(Image.open(Path(cameras["_dir"]) / "gt" / "mask"
                                       / f"{view['name']}.png").convert("L").resize(
                                            (size, size), Image.NEAREST)) > 127
        values.append(iou(pred, target))
    return {"mean_iou": float(np.mean(values)),
            "per_view": {v["name"]: float(x) for v, x in zip(cameras["views"], values)}}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default="/mnt/E/pixel2sim/benchmark_p2")
    parser.add_argument("--selection", default=None)
    parser.add_argument("--size", type=int, default=256)
    parser.add_argument("--out", default="/mnt/E/pixel2sim/benchmark_p2/initial_iou.json")
    args = parser.parse_args()
    root = Path(args.root)
    selection = Path(args.selection) if args.selection else root / "selection.jsonl"
    rows = [json.loads(line) for line in selection.read_text(
        encoding="utf-8").splitlines() if line.strip()]
    results = {}
    for row in rows:
        directory = root / row["object_id"]
        if not (directory / "cameras.json").exists() or not (directory / "gt" / "mask").is_dir():
            continue
        cameras = json.loads((directory / "cameras.json").read_text(encoding="utf-8"))
        cameras["_dir"] = str(directory)
        if not all((directory / "gt" / "mask" / f"{v['name']}.png").exists()
                   for v in cameras["views"]):
            continue
        result = evaluate(directory / "program.py", cameras, args.size)
        results[row["object_id"]] = result
        print(f"{result['mean_iou']:.4f} {row['object_id']}", flush=True)
    Path(args.out).write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    below = [k for k, v in results.items() if v["mean_iou"] < 0.50]
    print(f"below 0.50: {len(below)}/{len(results)}")
    for name in below:
        print("  ", name, results[name]["mean_iou"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
