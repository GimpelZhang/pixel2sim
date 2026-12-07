#!/usr/bin/env python3
"""Draft P4 benchmark programs from Phase 1 imported specs.

For every object in the P3 selection manifest, read
``runs/phase1_reference/<object_id>/spec.json`` (link-local Z-up visual meshes
plus joint frames) and emit one ``box`` per Link with three fitted size
parameters, copying every joint.  These are starting points: P4 step 3 measures
the initial IoU and refines structure where needed.

Existing programs are never overwritten unless ``--force`` is given.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import numpy as np
import trimesh


def _ident(name: str) -> str:
    return re.sub(r"[^0-9A-Za-z_]", "_", name)


def _fmt(v: float) -> str:
    return f"{float(v):.6g}"


def _vec(values) -> str:
    return "(" + ", ".join(_fmt(v) for v in values) + ")"


def _bbox(path: Path):
    mesh = trimesh.load(path, force="mesh", process=False)
    lo, hi = np.asarray(mesh.bounds[0]), np.asarray(mesh.bounds[1])
    return lo, hi


def draft(object_id: str, spec_path: Path, source_dir: Path) -> str:
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    lines = ["from p2s.dsl import Program", "", f'p = Program("{spec["asset_id"]}")', ""]
    sizes = {}
    link_count = max(1, len(spec["links"]))
    per_link = max(1, min(3, 20 // link_count))
    extra_center = 4 - per_link * link_count  # bring small programs to >= 4 params
    first = True
    for link in spec["links"]:
        name = link["name"]
        solid = link["solids"][0] if link.get("solids") else None
        path = source_dir / solid["params"]["path"] if solid and solid.get("primitive") == "mesh_file" else None
        if path is not None and path.exists():
            lo, hi = _bbox(path)
            center = 0.5 * (lo + hi)
            size = np.maximum(hi - lo, 1e-4)
        else:
            center, size = np.zeros(3), np.full(3, 1e-3)
        prefix = _ident(name)
        size_expr = []
        for axis, value in enumerate(size):
            if axis < per_link:
                lines.append(f"{prefix}_s{axis} = p.param(\"{prefix}_s{axis}\", "
                             f"{_fmt(value)})")
                size_expr.append(f"{prefix}_s{axis}")
            else:
                size_expr.append(_fmt(value))
        center_expr = [ _fmt(v) for v in center ]
        if first and extra_center > 0:
            lines.append(f"{prefix}_cz = p.param(\"{prefix}_cz\", {_fmt(center[2])})")
            center_expr[2] = f"{prefix}_cz"
        first = False
        material = link.get("material") or "default"
        lines.append(
            f'p.link("{name}", material="{material}").box('
            f'size=({", ".join(size_expr)}), center=({", ".join(center_expr)}))')
        sizes[name] = size
        lines.append("")
    for joint in spec["joints"]:
        args = [f'"{joint["name"]}"',
                f'parent="{joint["parent"]}"', f'child="{joint["child"]}"',
                f'type="{joint["type"]}"', f'axis={_vec(joint["axis"])}',
                f'origin={_vec(joint["origin_xyz"])}']
        rpy = joint.get("origin_rpy", (0, 0, 0))
        if any(abs(float(v)) > 0 for v in rpy):
            args.append(f'rpy={_vec(rpy)}')
        if joint.get("limits") is not None:
            args.append(f'limits={_vec(joint["limits"])}')
        args.append(f'q0={_fmt(joint.get("q0", 0.0))}')
        mimic = joint.get("mimic")
        if mimic:
            args.append(f'mimic_joint="{mimic["joint"]}"')
            args.append(f'mimic_multiplier={_fmt(mimic.get("multiplier", 1.0))}')
            args.append(f'mimic_offset={_fmt(mimic.get("offset", 0.0))}')
        lines.append("p.joint(" + ", ".join(args) + ")")
    lines += ["p.build()", ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--selection", default="/mnt/E/pixel2sim/benchmark_p2/selection.jsonl")
    parser.add_argument("--reference", default="runs/phase1_reference")
    parser.add_argument("--out-root", default="/mnt/E/pixel2sim/benchmark_p2")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    rows = [json.loads(line) for line in Path(args.selection).read_text(encoding="utf-8").splitlines()
            if line.strip()]
    reference = Path(args.reference)
    out_root = Path(args.out_root)
    written = 0
    for row in rows:
        object_id = row["object_id"]
        spec_path = reference / object_id / "spec.json"
        if not spec_path.exists():
            print(f"missing spec: {object_id}")
            continue
        out = out_root / object_id / "program.py"
        if out.exists() and not args.force:
            print(f"exists, skipped: {out}")
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(draft(object_id, spec_path, spec_path.parent), encoding="utf-8")
        written += 1
        print(f"drafted {out}")
    print(f"written: {written}/{len(rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
