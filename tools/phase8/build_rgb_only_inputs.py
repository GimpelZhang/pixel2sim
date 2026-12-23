#!/usr/bin/env python3
"""Phase 8 P2: build RGB-only scene input packages (F3①).

Converts ``scenes_p3/<scene>`` (old protocol: RGB + known cameras + preset
plan + MoGe depth) into the CP0④ RGB-only runtime package under
``scenes_p8/<scene>``:

    scenes_p8/<scene>/rgb/<view>.png      16 fixed views
    scenes_p8/<scene>/scene_meta.json     input_mode=rgb_only, no GT fields

Everything else (rendered cameras, old plan, free-object GT, old predicted
depth, truth XML/boxes) is moved to ``scenes_p8/_gt/<scene>/`` for evaluation
consumption only.  The tool also asserts the resulting runtime package passes
``p2s.scene.rgb_only.inspect_rgb_only``.

    python3 tools/phase8/build_rgb_only_inputs.py \
        --source /mnt/E/pixel2sim/scenes_p3 --out /mnt/E/pixel2sim/scenes_p8 \
        --scenes robocasa_layout02_style01,...
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

DEFAULT_SOURCE = Path("/mnt/E/pixel2sim/scenes_p3")
DEFAULT_OUT = Path("/mnt/E/pixel2sim/scenes_p8")
FORBIDDEN_TOP = ("cameras.json", "plan.json", "free_objects.json", "depth",
                 "valid", "depth_meta.json", "_depth_worker")
EXPECTED_VIEWS = tuple(
    [f"orbit{i:02d}" for i in range(12)] + [f"top{i:02d}" for i in range(4)])


def _copy_tree(src: Path, dst: Path) -> None:
    if src.is_dir():
        shutil.copytree(src, dst, dirs_exist_ok=True)
    elif src.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_scene(source_scene: Path, out_root: Path, *,
                source_gt_root: Path | None = None) -> dict[str, Any]:
    scene_id = source_scene.name
    out_scene = out_root / scene_id
    gt_dir = out_root / "_gt" / scene_id
    legacy_dir = gt_dir / "legacy_old_protocol"
    if out_scene.exists():
        shutil.rmtree(out_scene)
    out_scene.mkdir(parents=True, exist_ok=True)
    gt_dir.mkdir(parents=True, exist_ok=True)
    legacy_dir.mkdir(parents=True, exist_ok=True)

    rgb_src = source_scene / "rgb"
    rgb_dst = out_scene / "rgb"
    rgb_dst.mkdir(parents=True, exist_ok=True)
    views = []
    for image in sorted(rgb_src.glob("*.png")):
        shutil.copy2(image, rgb_dst / image.name)
        views.append(image.stem)
    missing = [view for view in EXPECTED_VIEWS if view not in views]
    if missing:
        raise SystemExit(f"{scene_id}: missing RGB views: {missing}")

    source_meta_path = source_scene / "scene_meta.json"
    source_meta = (json.loads(source_meta_path.read_text(encoding="utf-8"))
                   if source_meta_path.exists() else {})
    if source_meta_path.exists():
        shutil.copy2(source_meta_path, legacy_dir / "source_scene_meta.json")
    # Runtime scene_meta: RGB-only, no layout/style/seed/camera/depth fields.
    runtime_meta = {
        "scene_id": scene_id,
        "source": "RoboCasa365",
        "input_mode": "rgb_only",
        "views": len(views),
        "view_ids": views,
        "resolution": ([int(source_meta["resolution"])] * 2
                       if isinstance(source_meta.get("resolution"), (int, float))
                       else list(source_meta.get("resolution") or [512, 512])),
        "renderer": source_meta.get("renderer", "mujoco.Renderer"),
    }
    (out_scene / "scene_meta.json").write_text(
        json.dumps(runtime_meta, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8")

    # Move every non-RGB input into the evaluation-only legacy area.
    for name in FORBIDDEN_TOP:
        src = source_scene / name
        if src.exists():
            _copy_tree(src, legacy_dir / name)
    # Canonical old evidence locations used by evaluation tools.
    cameras_src = source_scene / "cameras.json"
    if cameras_src.exists():
        shutil.copy2(cameras_src, gt_dir / "cameras.json")
    free_src = source_scene / "free_objects.json"
    if free_src.exists():
        shutil.copy2(free_src, gt_dir / "free_objects.json")
    # Scene truth (bodies/joints, fixture boxes, exact XML) from source _gt.
    source_gt = (source_gt_root / scene_id
                 if source_gt_root is not None else source_scene.parent / "_gt" / scene_id)
    for name in ("scene_truth.json", "fixture_boxes.json", "scene.xml"):
        if (source_gt / name).exists():
            shutil.copy2(source_gt / name, gt_dir / name)

    from p2s.scene.rgb_only import inspect_rgb_only

    report = inspect_rgb_only(out_scene)
    if not report["ok"]:
        raise SystemExit(f"{scene_id}: RGB-only contract failed: {report['violations']}")
    return {
        "scene_id": scene_id,
        "package_dir": str(out_scene),
        "gt_dir": str(gt_dir),
        "views": len(views),
        "rgb_sha256": {view: _sha256(rgb_dst / f"{view}.png") for view in views},
        "rgb_only_check": report["ok"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=str(DEFAULT_SOURCE))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--scenes", default=None,
                        help="comma-separated scene ids (default: all)")
    args = parser.parse_args(argv)
    source_root = Path(args.source)
    out_root = Path(args.out)
    wanted = set(args.scenes.split(",")) if args.scenes else None
    scenes = sorted(p for p in source_root.iterdir()
                    if p.is_dir() and not p.name.startswith("_")
                    and (wanted is None or p.name in wanted))
    manifest = {"source": str(source_root), "out": str(out_root),
                "scenes": []}
    for scene_dir in scenes:
        item = build_scene(scene_dir, out_root)
        manifest["scenes"].append(item)
        print(f"[rgb_only] {item['scene_id']}: {item['views']} views -> "
              f"{item['package_dir']} (GT -> {item['gt_dir']})", flush=True)
    manifest_path = out_root / "manifest.json"
    existing = {"scenes": []}
    if manifest_path.exists():
        try:
            existing = json.loads(manifest_path.read_text(encoding="utf-8")) or {}
        except ValueError:
            existing = {"scenes": []}
    by_id = {item["scene_id"]: item for item in existing.get("scenes") or []}
    for item in manifest["scenes"]:
        by_id[item["scene_id"]] = item
    manifest = {
        "sources": sorted(set(
            ([existing.get("source")] if existing.get("source") else [])
            + [str(source_root)])),
        "out": str(out_root),
        "scenes": [by_id[key] for key in sorted(by_id)],
    }
    out_root.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8")
    print(f"[rgb_only] wrote {manifest_path} ({len(manifest['scenes'])} scenes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
