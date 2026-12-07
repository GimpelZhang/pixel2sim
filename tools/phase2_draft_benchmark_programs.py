#!/usr/bin/env python3
"""Draft P4 benchmark programs from Phase 1 imported specs.

For every object in the P3 selection manifest, read
``runs/phase1_reference/<object_id>/spec.json`` (link-local Z-up visual meshes
plus joint frames) and emit one primitive per Link:

* a ``cylinder`` when the local bounding box is disc- or rod-like, otherwise
* a ``box``.

Three size parameters (box) or two (cylinder) are declared with ``p.param``;
the total is kept within the plan's 4-20 range.  Every joint is copied.  These
are starting points: P4 step 3 measures the initial IoU and refines structure
where needed.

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
from scipy.spatial.transform import Rotation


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


def _classify(size: np.ndarray):
    """Return ('box', None) or ('cylinder', (axis, radius, height))."""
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


def draft(object_id: str, spec_path: Path, source_dir: Path) -> str:
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    infos = []
    for link in spec["links"]:
        solid = link["solids"][0] if link.get("solids") else None
        path = (source_dir / solid["params"]["path"]
                if solid and solid.get("primitive") == "mesh_file" else None)
        if path is not None and path.exists():
            lo, hi = _bbox(path)
            center = 0.5 * (lo + hi)
            size = np.maximum(hi - lo, 1e-4)
        else:
            center, size = np.zeros(3), np.full(3, 1e-3)
        kind, info = _classify(size)
        infos.append({"link": link, "center": center, "size": size,
                      "kind": kind, "info": info})

    # Parameter budget: 3 per box, 2 per cylinder; pad tiny programs to 4.
    n_params = sum(3 if i["kind"] == "box" else 2 for i in infos)
    extras = ["cz", "cx", "cy"]
    extra_count = max(0, 4 - n_params)
    while n_params > 20:
        for i in infos:
            if i["kind"] == "box" and i.get("drop", 0) < 2:
                i["drop"] = i.get("drop", 0) + 1
                n_params -= 1
                break
        else:
            break

    lines = ["from p2s.dsl import Program", "", f'p = Program("{spec["asset_id"]}")', ""]
    first = True
    for info in infos:
        link = info["link"]
        name = link["name"]
        prefix = _ident(name)
        center = [float(v) for v in info["center"]]
        if info["kind"] == "box":
            rpy = (0.0, 0.0, 0.0)
        else:
            rpy = _RPY[info["info"][0]]
        if first and extra_count:
            for axis, label in ((2, "cz"), (0, "cx"), (1, "cy"))[:extra_count]:
                lines.append(f"{prefix}_{label} = p.param(\"{prefix}_{label}\", "
                             f"{_fmt(center[axis])})")
                center[axis] = f"{prefix}_{label}"
            first = False
        material = link.get("material") or "default"
        center_text = ", ".join(
            c if isinstance(c, str) else _fmt(float(c)) for c in center)
        if info["kind"] == "box":
            size = info["size"]
            drop = info.get("drop", 0)
            size_expr = []
            for axis in range(3):
                if axis < 3 - drop:
                    lines.append(f"{prefix}_s{axis} = p.param(\"{prefix}_s{axis}\", "
                                 f"{_fmt(size[axis])})")
                    size_expr.append(f"{prefix}_s{axis}")
                else:
                    size_expr.append(_fmt(size[axis]))
            extra = f", rpy={_vec(rpy)}" if any(abs(float(v)) > 1e-12 for v in rpy) else ""
            lines.append(
                f'p.link("{name}", material="{material}").box('
                f'size=({", ".join(size_expr)}), center=({center_text}){extra})')
        else:
            _axis, radius, height = info["info"]
            lines.append(f"{prefix}_r = p.param(\"{prefix}_r\", {_fmt(radius)})")
            lines.append(f"{prefix}_h = p.param(\"{prefix}_h\", {_fmt(height)})")
            lines.append(
                f'p.link("{name}", material="{material}").cylinder('
                f'radius={prefix}_r, height={prefix}_h, '
                f'center=({center_text}), rpy={_vec(rpy)})')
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
