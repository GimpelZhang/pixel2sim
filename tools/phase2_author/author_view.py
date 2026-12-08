#!/usr/bin/env python3
"""Authoring aid for the Phase 2 benchmark programs (design session).

Prints, for one benchmark object, the geometry an author needs in order to
write or refine its parametric program, and renders a contact sheet:

  row 1  the four rendered views;
  row 2  the same views with the ground-truth part masks tinted per link;
  row 3  (only with --program) predicted outline (red) over the target
          outline (green), plus per-view and per-link IoU on the console.

CPU only (numpy silhouette rasterizer), so it can run while a fit job owns
the GPU:

    tools/run.sh python tools/phase2_author/inspect.py --object <object_id>
    tools/run.sh python tools/phase2_author/inspect.py --object <id> --program <program.py>
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import numpy as np

VIEWS = ("front", "side", "top_front_30", "isometric")
PALETTE = [
    (230, 60, 60), (60, 170, 230), (80, 200, 90), (240, 190, 50), (190, 90, 220),
    (250, 130, 40), (40, 200, 200), (220, 80, 150), (130, 130, 240), (160, 200, 40),
    (200, 160, 110), (110, 110, 110), (255, 255, 255), (120, 60, 200), (60, 120, 80),
    (240, 120, 120), (120, 240, 200), (200, 200, 80), (80, 80, 200), (200, 80, 200),
]


def _rpy_matrix(rpy) -> np.ndarray:
    r, p, y = (float(v) for v in rpy)
    cr, sr, cp, sp, cy, sy = np.cos(r), np.sin(r), np.cos(p), np.sin(p), np.cos(y), np.sin(y)
    rx = np.array([[1, 0, 0], [0, cr, -sr], [0, sr, cr]])
    ry = np.array([[cp, 0, sp], [0, 1, 0], [-sp, 0, cp]])
    rz = np.array([[cy, -sy, 0], [sy, cy, 0], [0, 0, 1]])
    return rz @ ry @ rx


def _homogeneous(xyz, rpy) -> np.ndarray:
    t = np.eye(4)
    t[:3, :3] = _rpy_matrix(rpy)
    t[:3, 3] = [float(v) for v in xyz]
    return t


def _link_world_poses(spec: dict) -> dict[str, np.ndarray]:
    joints_by_child = {j["child"]: j for j in spec["joints"]}
    out: dict[str, np.ndarray] = {}

    def pose_of(name: str) -> np.ndarray:
        if name in out:
            return out[name]
        joint = joints_by_child.get(name)
        if joint is None:
            out[name] = np.eye(4)
        else:
            local = _homogeneous(joint["origin_xyz"], joint.get("origin_rpy", (0, 0, 0)))
            out[name] = pose_of(joint["parent"]) @ local
        return out[name]

    for link in spec["links"]:
        pose_of(link["name"])
    return out


def _shell_report(mesh) -> list[dict]:
    import trimesh
    parts = mesh.split(only_watertight=False, repair=False)
    if isinstance(parts, trimesh.Trimesh):
        parts = [parts]
    out = []
    for part in parts:
        lo, hi = part.bounds
        dims = hi - lo
        try:
            volume = abs(float(part.volume)) if part.is_watertight else float("nan")
        except Exception:
            volume = float("nan")
        bbox_volume = float(np.prod(dims))
        out.append({"min": lo, "max": hi, "dims": dims, "volume": volume,
                    "fill": volume / bbox_volume if bbox_volume > 0 else float("nan"),
                    "faces": int(len(part.faces))})
    out.sort(key=lambda s: -float(np.prod(s["dims"])))
    return out


def print_geometry(object_id: str, spec_path: Path, mesh_root: Path,
                   profile_links=None, profile_bands: int = 10) -> None:
    import trimesh
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    poses = _link_world_poses(spec)
    print(f"== {object_id}")
    for link in spec["links"]:
        name = link["name"]
        world = poses[name]
        solid = link["solids"][0] if link.get("solids") else None
        path = mesh_root / solid["params"]["path"] if solid else None
        print(f"\n[link] {name}   (frame origin in object coords: "
              f"{np.round(world[:3, 3], 4).tolist()})")
        if not path or not Path(path).exists():
            print("   (no mesh)")
            continue
        mesh = trimesh.load(path, force="mesh", process=False)
        verts = np.asarray(mesh.vertices, dtype=float) @ world[:3, :3].T + world[:3, 3]
        lo, hi = verts.min(axis=0), verts.max(axis=0)
        print(f"   world bbox min {np.round(lo, 4).tolist()}  max {np.round(hi, 4).tolist()}"
              f"  dims {np.round(hi - lo, 4).tolist()}")
        if profile_links is not None and name in profile_links:
            print_profile(mesh, world, profile_bands)
        shells = _shell_report(mesh)
        shown = [s for s in shells if float(np.prod(s["dims"])) > 1e-6][:8]
        print(f"   {len(shells)} shells; the largest by bounding box:")
        for i, shell in enumerate(shown):
            c = (shell["min"] + shell["max"]) / 2
            print(f"   shell {i}: local centre {np.round(c, 4).tolist()}  dims "
                  f"{np.round(shell['dims'], 4).tolist()}  fill {shell['fill']:.2f}"
                  f"  faces {shell['faces']}")
    print()
    for joint in spec["joints"]:
        print(f"[joint] {joint['name']}: {joint['type']}  {joint['parent']} -> {joint['child']}"
              f"  origin(local) {np.round(joint['origin_xyz'], 4).tolist()}"
              f"  axis {joint['axis']}  limits {joint.get('limits')}  q0 {joint.get('q0')}")


def print_profile(mesh, world: np.ndarray, bands: int = 10) -> None:
    """Per-height-band horizontal extents of a link mesh (object coords)."""
    verts = np.asarray(mesh.vertices, dtype=float) @ world[:3, :3].T + world[:3, 3]
    lo, hi = verts.min(axis=0), verts.max(axis=0)
    print(f"   height profile of {mesh.metadata.get('name', 'link')} (object coords),"
          f" {bands} bands from z={lo[2]:.4f} to z={hi[2]:.4f}:")
    edges = np.linspace(lo[2], hi[2], bands + 1)
    for a, b in zip(edges[:-1], edges[1:]):
        sel = verts[(verts[:, 2] >= a) & (verts[:, 2] <= b)]
        if len(sel) == 0:
            print(f"     z {a:+.4f}..{b:+.4f}: (empty)")
            continue
        smin, smax = sel.min(axis=0), sel.max(axis=0)
        print(f"     z {a:+.4f}..{b:+.4f}: x {smin[0]:+.4f}..{smax[0]:+.4f}"
              f"  y {smin[1]:+.4f}..{smax[1]:+.4f}")


def _load_rgb(path: Path, size: int) -> np.ndarray:
    from PIL import Image
    return np.asarray(Image.open(path).convert("RGB").resize((size, size), Image.LANCZOS))


def _load_mask(path: Path, size: int) -> np.ndarray:
    from PIL import Image
    if not path.exists():
        return np.zeros((size, size), dtype=bool)
    return np.asarray(Image.open(path).convert("L").resize((size, size), Image.NEAREST)) > 127


def _outline(mask: np.ndarray) -> np.ndarray:
    padded = np.pad(mask, 1)
    neighbours = (padded[:-2, 1:-1] | padded[2:, 1:-1] | padded[1:-1, :-2] | padded[1:-1, 2:])
    return mask & ~neighbours


def make_sheet(object_id: str, obj_dir: Path, spec_path: Path, size: int,
               program: Path | None, out_path: Path) -> dict:
    from PIL import Image, ImageDraw
    from p2s.dsl.twin.scene import TwinProgram
    from p2s.eval_benchmark.p2.cameras import iou, silhouette

    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    link_names = [link["name"] for link in spec["links"]]
    colors = {name: PALETTE[i % len(PALETTE)] for i, name in enumerate(link_names)}
    cameras = json.loads((obj_dir / "cameras.json").read_text(encoding="utf-8"))
    origin = cameras.get("resolution", [size, size])
    scene = None
    if program is not None:
        scene = TwinProgram(program).evaluate()

    rows = [[], [], []]
    report: dict = {"per_view": [], "per_link": {}}
    link_ious: dict[str, list] = {name: [] for name in link_names}
    for view in cameras["views"]:
        name = view["name"]
        rgb = _load_rgb(obj_dir / "rgb" / f"{name}.png", size)
        rows[0].append(rgb)
        tinted = rgb.astype(float)
        for link_name in link_names:
            mask = _load_mask(obj_dir / "gt" / "mask_parts" / link_name / f"{name}.png", size)
            if not mask.any():
                continue
            color = np.asarray(colors[link_name], dtype=float)
            tinted[mask] = 0.45 * tinted[mask] + 0.55 * color
        rows[1].append(tinted.astype(np.uint8))

        target = _load_mask(obj_dir / "gt" / "mask" / f"{name}.png", size)
        overlay = rgb.astype(float)
        overlay[target] = 0.5 * overlay[target] + 0.5 * np.asarray((0, 200, 0))
        if scene is not None:
            scaled = dict(view)
            k = np.asarray(view["K"], dtype=float).copy()
            k[0, 0] *= size / float(origin[0]); k[0, 2] *= size / float(origin[0])
            k[1, 1] *= size / float(origin[1]); k[1, 2] *= size / float(origin[1])
            scaled["K"] = k.tolist()
            union = np.zeros((size, size), dtype=bool)
            for link in scene.links:
                verts = link.world_verts().detach().cpu().numpy()
                faces = link.faces.detach().cpu().numpy()
                if len(faces) == 0:
                    continue
                pred = silhouette(verts, faces, scaled, size)
                union |= pred
                gt_part = _load_mask(obj_dir / "gt" / "mask_parts" / link.name / f"{name}.png", size)
                if gt_part.any():
                    link_ious[link.name].append(iou(pred, gt_part))
            extra = union & ~target
            overlay[union & target] = 0.5 * overlay[union & target] + 0.5 * np.asarray((200, 200, 0))
            overlay[extra] = 0.5 * overlay[extra] + 0.5 * np.asarray((255, 0, 0))
            report["per_view"].append(round(iou(union, target), 4))
        rows[2].append(overlay.astype(np.uint8))

    n_rows = 3 if scene is not None else 2
    sheet = np.full((n_rows * size + 18, 4 * size, 3), 255, dtype=np.uint8)
    for r in range(n_rows):
        for c in range(4):
            sheet[r * size:r * size + size, c * size:(c + 1) * size] = rows[r][c]
    image = Image.fromarray(sheet)
    draw = ImageDraw.Draw(image)
    draw.text((4, n_rows * size + 2),
              "  |  ".join(f"{n}={colors[n]}" for n in link_names)[:300], fill=(0, 0, 0))
    image.save(out_path)
    report["per_link"] = {n: round(float(np.mean(v)), 4) for n, v in link_ious.items() if v}
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--object", required=True)
    parser.add_argument("--program", default=None)
    parser.add_argument("--size", type=int, default=384)
    parser.add_argument("--profile", default=None,
                        help="comma-separated link names: print their height profile")
    parser.add_argument("--bands", type=int, default=10)
    args = parser.parse_args()

    repo = Path(os.environ.get("P2S_REPO_ROOT", "/workspace"))
    obj_dir = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim")) / "benchmark_p2" / args.object
    spec_dir = repo / "runs" / "phase1_reference" / args.object

    print_geometry(args.object, spec_dir / "spec.json", spec_dir,
                   set(args.profile.split(',')) if args.profile else None, args.bands)
    report = make_sheet(args.object, obj_dir, spec_dir / "spec.json", args.size,
                        Path(args.program) if args.program else None,
                        obj_dir / "author_sheet.png")
    if report["per_view"]:
        print(f"\nmean IoU {np.mean(report['per_view']):.4f}  per view {report['per_view']}")
        print("per-link IoU (predicted link silhouette vs visible GT part):")
        for name, value in report["per_link"].items():
            print(f"   {value:.3f}  {name}")
    print(f"\nsheet: {obj_dir / 'author_sheet.png'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
