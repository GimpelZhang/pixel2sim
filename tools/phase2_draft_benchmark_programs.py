#!/usr/bin/env python3
"""Draft P4 benchmark programs from Phase 1 imported specs.

Each Link is split into up to three connected components (largest first).  A
component becomes a ``cylinder`` when its local bounding box is disc- or
rod-like, otherwise a ``box``.  The total number of declared constants is kept
within the plan's 4-20 range by reducing smaller components to a single uniform
scale parameter.  Every joint is copied.

Benchmark renders are normalized to the root-link frame (see
`p2s.eval_benchmark.p2.cameras.root_inverse`), so the programs use link-local
geometry directly.

Existing programs are never overwritten unless ``--force`` is given.
"""

from __future__ import annotations

import argparse
import json
import math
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


def _classify(size: np.ndarray):
    order = np.argsort(size)
    s, m, l = (float(size[i]) for i in order)
    small, _mid, large = (int(i) for i in order)

    def close(a, b):
        return abs(a - b) <= 0.12 * max(a, b, 1e-9)

    if l >= 1.5 * m and close(s, m):
        return "cylinder", (large, (s + m) / 4.0, l)
    if m >= 1.5 * s and close(m, l):
        return "cylinder", (small, (m + l) / 4.0, s)
    return "box", None


_RPY = {0: (0.0, math.pi / 2.0, 0.0),
        1: (-math.pi / 2.0, 0.0, 0.0),
        2: (0.0, 0.0, 0.0)}


def _parts(path: Path | None, max_parts: int = 3):
    if path is None or not path.exists():
        return [{"center": np.zeros(3), "size": np.full(3, 1e-3)}]
    mesh = trimesh.load(path, force="mesh", process=False)
    # Splitting very large meshes is expensive and rarely worth it.
    if len(mesh.faces) > 200_000:
        pieces = [mesh]
    else:
        try:
            pieces = mesh.split(only_watertight=False)
        except Exception:
            pieces = [mesh]
    pieces = [p for p in pieces if p is not None and len(p.faces) > 0]
    pieces.sort(key=lambda m: float(np.prod(m.bounds[1] - m.bounds[0])), reverse=True)
    out = []
    for piece in pieces[:max_parts]:
        lo, hi = piece.bounds
        out.append({"center": 0.5 * (lo + hi),
                    "size": np.maximum(hi - lo, 1e-4)})
    return out


def _full_count(kind: str) -> int:
    return 3 if kind == "box" else 2


def draft(object_id: str, spec_path: Path, source_dir: Path) -> str:
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    link_infos = []
    for link in spec["links"]:
        solid = link["solids"][0] if link.get("solids") else None
        path = (source_dir / solid["params"]["path"]
                if solid and solid.get("primitive") == "mesh_file" else None)
        parts = _parts(path)
        for part in parts:
            kind, info = _classify(part["size"])
            part["kind"], part["info"] = kind, info
            part["alloc"] = _full_count(kind)
        link_infos.append({"link": link, "parts": parts})

    total = sum(p["alloc"] for li in link_infos for p in li["parts"])
    while total > 20:
        candidates = [p for li in link_infos for p in li["parts"] if p["alloc"] > 1]
        if not candidates:
            break
        smallest = min(candidates, key=lambda p: float(np.prod(p["size"])))
        smallest["alloc"] -= 1
        total -= 1
    extras = max(0, 4 - total)

    lines = ["from p2s.dsl import Program", "", f'p = Program("{spec["asset_id"]}")', ""]
    extra_labels = ["cz", "cx", "cy"]
    extra_index = 0
    for li in link_infos:
        link = li["link"]
        name = link["name"]
        prefix = _ident(name)
        material = link.get("material") or "default"
        lines.append(f'link_{prefix} = p.link("{name}", material="{material}")')
        for index, part in enumerate(li["parts"]):
            center = [float(v) for v in part["center"]]
            center_expr = [_fmt(v) for v in center]
            if extra_index < extras:
                axis = (2, 0, 1)[extra_index]
                label = extra_labels[extra_index]
                pname = f"{prefix}_p{index}_{label}"
                lines.append(f'{pname} = p.param("{pname}", {_fmt(center[axis])})')
                center_expr[axis] = pname
                extra_index += 1
            kind = part["kind"]
            alloc = part["alloc"]
            tag = f"{prefix}_p{index}"
            if kind == "box":
                size = part["size"]
                if alloc >= 3:
                    names = []
                    for axis in range(3):
                        pname = f"{tag}_s{axis}"
                        lines.append(f'{pname} = p.param("{pname}", {_fmt(size[axis])})')
                        names.append(pname)
                    size_expr = ", ".join(names)
                elif alloc == 2:
                    sx, sy = (f"{tag}_s0", f"{tag}_s1")
                    lines.append(f'{sx} = p.param("{sx}", {_fmt(size[0])})')
                    lines.append(f'{sy} = p.param("{sy}", {_fmt(size[1])})')
                    size_expr = f"{sx}, {sy}, {_fmt(size[2])}"
                else:
                    scale = f"{tag}_scale"
                    lines.append(f'{scale} = p.param("{scale}", 1.0)')
                    size_expr = (f"{scale} * {_fmt(size[0])}, "
                                 f"{scale} * {_fmt(size[1])}, "
                                 f"{scale} * {_fmt(size[2])}")
                lines.append(f'link_{prefix}.box(size=({size_expr}), '
                             f'center=({", ".join(center_expr)}))')
            else:
                axis, radius, height = part["info"]
                if alloc >= 2:
                    pr, ph = f"{tag}_r", f"{tag}_h"
                    lines.append(f'{pr} = p.param("{pr}", {_fmt(radius)})')
                    lines.append(f'{ph} = p.param("{ph}", {_fmt(height)})')
                    cyl = f"radius={pr}, height={ph}"
                else:
                    scale = f"{tag}_scale"
                    lines.append(f'{scale} = p.param("{scale}", 1.0)')
                    cyl = (f"radius={scale} * {_fmt(radius)}, "
                           f"height={scale} * {_fmt(height)}")
                lines.append(f'link_{prefix}.cylinder({cyl}, '
                             f'center=({", ".join(center_expr)}), '
                             f'rpy={_vec(_RPY[axis])})')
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
