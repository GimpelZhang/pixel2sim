#!/usr/bin/env python3
"""Phase 7 P1: rebuild the five RoboCasa scene delivery runs on calibrated input.

The Phase 6 P1 ``--replay fixed`` flow only wrote box-proxy XML objects (no
program geometry, no observed masks).  This builder produces a *genuine*
delivery run from ``scenes_p3`` as the sole input, with **zero Agent model
calls**:

1. fixture measurement: ``p2s.measurement.scene_fixtures.measure_plan_fixtures``
   (the Phase 6 P1 fixed flow);
2. free objects: the two colour anchors declared in ``free_objects.json``
   (full extents = 2x MuJoCo half-extents), measured/validated by colour-seed
   masks on the calibrated depth;
3. object geometry: each plan entry gets a real DSL ``program.py`` derived from
   its measured box, built with the Blender worker and validated/exported by
   the ``RealBackend`` (authored pipeline, no model);
4. observation evidence per object: colour-seed masks for free objects,
   box-prompted SAM-HQ masks for fixtures (projected measured box prompt, one
   image encoding per view), calibrated MoGe depth, and aligned observed
   pixel samples against the assembled scene geometry;
5. assembly: ``p2s.scene.assembly.export_scene`` (integrate + scene_scan),
   interaction test and ``scene_report.json``.

Outputs are written under ``runs_p7/...``; the legacy guard refuses sealed
Phase 3-6 roots.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

os.environ.setdefault("MUJOCO_GL", "egl")

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from p2s.io.legacy_guard import assert_writable, write_json  # noqa: E402

DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
DEFAULT_SCENES = [
    "robocasa_layout02_style01",
    "robocasa_layout04_style03",
    "robocasa_layout05_style05",
    "robocasa_layout07_style07",
    "robocasa_layout09_style09",
]
ALIGN_VIEWS = [f"orbit{i:02d}" for i in range(12)] + [f"top{i:02d}" for i in range(4)]
SAMHQ_DEFAULT = DATA_ROOT / "models" / "sam-hq" / "sam_hq_vit_tiny.pth"


def _load_interaction_module():
    import importlib.util

    path = ROOT / "tools" / "phase3_interaction_test.py"
    spec = importlib.util.spec_from_file_location("p3_interaction", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _free_box(item: dict[str, Any]) -> tuple[list[float], list[float]]:
    pos = [float(v) for v in item["pos"]]
    spec = [float(v) for v in item.get("size") or [0.02, 0.02, 0.02]]
    if item.get("type") == "cylinder":
        half = [spec[0], spec[0], spec[1] if len(spec) > 1 else spec[0]]
    else:
        half = spec[:3]
    lo = [pos[i] - half[i] for i in range(3)]
    hi = [pos[i] + half[i] for i in range(3)]
    return lo, hi


def _write_program(object_dir: Path, object_id: str, box: dict[str, Any],
                   category: str | None, kind: str,
                   source_method: str) -> None:
    from p2s.measurement.facts import make_facts, write_facts

    lo = np.asarray(box["min"], dtype=float)
    hi = np.asarray(box["max"], dtype=float)
    size = np.maximum(hi - lo, 1e-3)
    centre = 0.5 * (lo + hi)
    text = f"{category or ''} {object_id}".lower()
    if kind == "cylinder" or any(word in text for word in
                                 ("cylinder", "pot", "cup", "can")):
        radius = float(max(size[0], size[1]) / 2.0)
        height = float(size[2])
        source = (
            'from p2s.dsl import Program\n'
            'from p2s.dsl.helpers import standing_cylinder\n\n'
            f'p = Program("{object_id}")\n'
            f'p.link("body").cylinder(**standing_cylinder('
            f'radius={radius:.6g}, height={height:.6g}))\n'
            'p.build()\n')
    else:
        source = (
            'from p2s.dsl import Program\n'
            'from p2s.dsl.helpers import center_z\n\n'
            f'p = Program("{object_id}")\n'
            f'p.link("body").box(size=({size[0]:.6g}, {size[1]:.6g}, '
            f'{size[2]:.6g}), center=(0, 0, center_z({size[2]:.6g})))\n'
            'p.build()\n')
    (object_dir / "program.py").write_text(source, encoding="utf-8")
    pose = {"xyz": [float(centre[0]), float(centre[1]), float(lo[2])],
            "rpy": [0.0, 0.0, 0.0]}
    (object_dir / "fit.json").write_text(
        json.dumps({"pose": pose, "source": source_method},
                   indent=2) + "\n", encoding="utf-8")
    facts = make_facts(
        object_id,
        bbox={"min": lo.tolist(), "max": hi.tolist(), "size": size.tolist(),
              "center": centre.tolist()},
        source={"kind": "inferred", "method": source_method},
        notes=[f"category={category!r}; kind={kind}",
               f"box_source={box.get('source')}",
               f"untrusted={bool(box.get('untrusted'))}"],
        confidence={"kind": "untrusted" if box.get("untrusted") else "high",
                    "untrusted": bool(box.get("untrusted")),
                    "method": source_method})
    write_facts(object_dir / "facts.json", facts)


def _copy_scene_views(scene_input: Path, object_dir: Path) -> None:
    obs_dir = object_dir / "observations"
    obs_dir.mkdir(parents=True, exist_ok=True)
    for path in sorted((scene_input / "rgb").glob("*.png")):
        shutil.copy2(path, obs_dir / path.name)


def _write_depth_evidence(scene_input: Path, object_dir: Path,
                          scales: dict[str, float]) -> dict[str, str]:
    depth_out = object_dir / "evidence" / "depth"
    depth_out.mkdir(parents=True, exist_ok=True)
    views = {}
    for path in sorted((scene_input / "depth").glob("*.npy")):
        scale = float(scales.get(path.stem, 1.0))
        depth = np.load(path).astype(np.float32) * scale
        np.save(depth_out / path.name, depth.astype(np.float32))
        views[path.stem] = path.name
    return views


def _write_free_masks(scene_input: Path, object_dir: Path, item: dict[str, Any],
                      cameras: dict[str, Any], scales: dict[str, float]) -> int:
    from PIL import Image

    from p2s.measurement.color_seed import color_seed_masks, free_object_color
    from p2s.measurement.carving import _view_lookup

    color = free_object_color(item.get("type") or item.get("name"),
                              str(item.get("name")))
    if color is None:
        return 0
    images = {}
    depths = {}
    for view in cameras.get("views") or []:
        name = str(view["name"])
        image_path = scene_input / "rgb" / f"{name}.png"
        depth_path = scene_input / "depth" / f"{name}.npy"
        if not image_path.exists() or not depth_path.exists():
            continue
        images[name] = np.asarray(Image.open(image_path).convert("RGB"))
        depths[name] = (np.load(depth_path).astype(np.float32)
                        * float(scales.get(name, 1.0)))
    lookup = _view_lookup(cameras)
    masks = color_seed_masks(images, depths, lookup, color)
    mask_dir = object_dir / "evidence" / "mask"
    mask_dir.mkdir(parents=True, exist_ok=True)
    count = 0
    for name, mask in masks.items():
        np.save(mask_dir / f"{name}.npy", np.asarray(mask, dtype=bool))
        count += 1
    return count


def _fixture_box_prompts(scene_input: Path, cameras: dict[str, Any],
                         boxes: dict[str, dict[str, Any]],
                         object_ids: list[str]) -> dict[str, Any]:
    from p2s.perception.pipeline import _box_prompt

    width, height = (int(v) for v in cameras.get("resolution") or [512, 512])
    views = []
    for view in cameras.get("views") or []:
        name = str(view["name"])
        image = scene_input / "rgb" / f"{name}.png"
        if not image.exists():
            continue
        prompts = {}
        for object_id in object_ids:
            box = boxes.get(object_id)
            if box is None:
                continue
            prompt = _box_prompt(box, view, width, height, margin=1.0)
            if prompt is not None:
                prompts[object_id] = prompt
        if prompts:
            views.append({"name": name, "image": str(image.resolve()),
                          "boxes": prompts})
    return views


def _run_box_mask_worker(views: list[dict[str, Any]], out_dir: Path,
                         checkpoint: Path, device: str = "cuda"
                         ) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    request_path = out_dir / "request.json"
    request_path.write_text(json.dumps({
        "checkpoint": str(checkpoint), "device": device,
        "out": str(out_dir), "views": views,
    }, indent=2) + "\n", encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "phase7" / "box_mask_worker.py"),
         "--request", str(request_path)],
        capture_output=True, text=True, timeout=7200)
    if proc.returncode != 0:
        raise RuntimeError(
            f"box_mask_worker failed rc={proc.returncode}: "
            f"{(proc.stdout + proc.stderr)[-2000:]}")
    result_path = out_dir / "result.json"
    return json.loads(result_path.read_text(encoding="utf-8")) \
        if result_path.exists() else {"ok": True}


def _assign_fixture_masks(worker_out: Path, run_dir: Path,
                          object_ids: list[str]) -> dict[str, int]:
    counts = {object_id: 0 for object_id in object_ids}
    for view_dir in sorted(p for p in worker_out.iterdir() if p.is_dir()):
        view = view_dir.name
        for object_id in object_ids:
            source = view_dir / f"{object_id}.npy"
            if not source.exists():
                continue
            mask = np.load(source).astype(bool)
            if int(mask.sum()) == 0:
                continue
            target = run_dir / "objects" / object_id / "evidence" / "mask" / f"{view}.npy"
            target.parent.mkdir(parents=True, exist_ok=True)
            np.save(target, mask)
            counts[object_id] += 1
    return counts


def _alignment_evidence(scene: str, scene_input: Path, run_dir: Path,
                        cameras: dict[str, Any]) -> dict[str, Any]:
    """Render assembled geometry and store observed-pixel alignment samples."""
    os.environ.setdefault("MUJOCO_GL", "egl")
    import mujoco
    from PIL import Image

    from p2s.appearance.pixel_alignment import align_observed_pixels_to_geoms
    from p2s.scene_loop.render import render_scene

    observed = {}
    for view in cameras.get("views") or []:
        name = str(view["name"])
        path = scene_input / "rgb" / f"{name}.png"
        if path.exists():
            observed[name] = np.asarray(Image.open(path).convert("RGB"))
    rendered = render_scene(run_dir, scene_input / "cameras.json",
                            views=ALIGN_VIEWS,
                            modes=("depth", "segmentation"))
    model = mujoco.MjModel.from_xml_path(str(run_dir / "scene" / "scene.xml"))
    import mujoco as _mj

    geom_ids = []
    geom_object = {}
    for geom_id in range(model.ngeom):
        body_id = int(model.geom_bodyid[geom_id])
        body_name = _mj.mj_id2name(model, _mj.mjtObj.mjOBJ_BODY, body_id) or ""
        if "__" in body_name:
            geom_ids.append(geom_id)
            geom_object[geom_id] = body_name.split("__", 1)[0]
    alignment = align_observed_pixels_to_geoms(
        observed, scene_input, cameras, rendered,
        geom_ids_allowed=geom_ids, stride=4, depth_tolerance_m=0.25)
    observed_pixels = alignment["observed_pixels"]
    samples = {}
    per_object: dict[str, dict[str, Any]] = {}
    total_pixels = 0
    for geom_key, per_view in observed_pixels.items():
        geom_id = int(geom_key)
        object_id = geom_object.get(geom_id)
        for view, pixels in per_view.items():
            if len(pixels) == 0:
                continue
            key = f"g{geom_id}__{view}"
            samples[key] = np.asarray(pixels, dtype=np.float32)
            total_pixels += int(len(pixels))
            if object_id is not None:
                entry = per_object.setdefault(object_id, {"geoms": {}, "pixels": 0})
                geom_entry = entry["geoms"].setdefault(str(geom_id), {})
                geom_entry[view] = int(len(pixels))
                entry["pixels"] += int(len(pixels))
    if samples:
        np.savez_compressed(run_dir / "scene" / "alignment_samples.npz", **samples)
    summary = {
        "scene_id": scene,
        "views": ALIGN_VIEWS,
        "depth_tolerance_m": 0.25,
        "stride": 4,
        "geoms_with_samples": len(observed_pixels),
        "aligned_pixels": total_pixels,
        "per_object": per_object,
        "diagnostics": alignment["diagnostics"],
    }
    write_json(run_dir / "scene" / "alignment_evidence.json", summary)
    for object_id, entry in per_object.items():
        object_dir = run_dir / "objects" / object_id
        if object_dir.is_dir():
            write_json(object_dir / "evidence" / "alignment.json", entry)
    return summary


def build_scene(scene: str, scene_input: Path, run_root: Path, *,
                masks_backend: str = "samhq",
                checkpoint: Path = SAMHQ_DEFAULT,
                alignment: bool = True,
                allow_legacy_write: bool = False,
                device: str = "cuda") -> dict[str, Any]:
    from p2s.measurement.scene_fixtures import measure_plan_fixtures
    from p2s.mcp_server.backend import RealBackend
    from p2s.scene.assembly import export_scene

    run_dir = assert_writable(run_root / scene, allow_legacy=allow_legacy_write)
    if run_dir.exists():
        raise SystemExit(f"run directory exists: {run_dir}")
    plan = json.loads((scene_input / "plan.json").read_text(encoding="utf-8"))
    cameras = json.loads((scene_input / "cameras.json").read_text(encoding="utf-8"))
    free_payload = json.loads(
        (scene_input / "free_objects.json").read_text(encoding="utf-8"))
    free_by_name = {str(item.get("name")): item
                    for item in free_payload.get("free_objects") or []}
    measurement = measure_plan_fixtures(scene_input, plan)
    fixture_boxes = measurement.get("boxes") or {}
    calibration = measurement.get("calibration") or {}
    scales = calibration.get("scales") or {}
    (run_dir / "scene").mkdir(parents=True, exist_ok=True)
    backend = RealBackend()
    objects_meta: list[dict[str, Any]] = []
    fixture_ids: list[str] = []
    free_ids: list[str] = []
    all_boxes: dict[str, dict[str, Any]] = {}
    for entry in plan.get("objects") or []:
        object_id = str(entry["object_id"])
        object_dir = run_dir / "objects" / object_id
        object_dir.mkdir(parents=True, exist_ok=True)
        is_free = bool(entry.get("free") or object_id.startswith("p3_free"))
        if is_free:
            item = free_by_name.get(object_id)
            if item is None:
                lo = [0.0, 0.0, 0.0]
                hi = [0.05, 0.05, 0.05]
                kind = "box"
                source_method = "free_placeholder"
            else:
                lo, hi = _free_box(item)
                kind = "cylinder" if item.get("type") == "cylinder" else "box"
                source_method = "phase7_free_colour_anchor"
            box = {"min": lo, "max": hi, "source": source_method,
                   "untrusted": item is None}
            free_ids.append(object_id)
        else:
            box = fixture_boxes.get(object_id)
            if box is None:
                box = {"min": [0.0, 0.0, 0.0], "max": [0.5, 0.5, 0.5],
                       "source": "prior_fallback", "untrusted": True}
            kind = "box"
            source_method = "phase7_fixture_fixed_measurement"
            fixture_ids.append(object_id)
        all_boxes[object_id] = box
        _copy_scene_views(scene_input, object_dir)
        (object_dir / "cameras.json").write_text(
            json.dumps(cameras, indent=2) + "\n", encoding="utf-8")
        (object_dir / "object.json").write_text(json.dumps({
            "object_id": object_id,
            "category_name": entry.get("category"),
            "segmentation_prompt": entry.get("segmentation_prompt"),
            "region": entry.get("region"),
            "free": is_free,
        }, indent=2) + "\n", encoding="utf-8")
        _write_depth_evidence(scene_input, object_dir, scales)
        _write_program(object_dir, object_id, box, entry.get("category"),
                       kind, source_method)
        if is_free and free_by_name.get(object_id) is not None:
            mask_views = _write_free_masks(
                scene_input, object_dir, free_by_name[object_id], cameras, scales)
        else:
            mask_views = 0
        objects_meta.append({
            "object_id": object_id, "free": is_free,
            "source_method": source_method,
            "box_source": box.get("source"),
            "untrusted": bool(box.get("untrusted")),
            "free_mask_views": mask_views,
        })
    # Observational masks for fixtures (box-prompted SAM-HQ).
    fixture_mask_views: dict[str, int] = {oid: 0 for oid in fixture_ids}
    if masks_backend == "samhq" and fixture_ids:
        print(f"[delivery] {scene}: SAM-HQ box masks for "
              f"{len(fixture_ids)} fixtures", flush=True)
        views = _fixture_box_prompts(scene_input, cameras, all_boxes, fixture_ids)
        worker_out = run_dir / "_samhq_masks"
        _run_box_mask_worker(views, worker_out, checkpoint, device=device)
        fixture_mask_views = _assign_fixture_masks(worker_out, run_dir,
                                                   fixture_ids)
        shutil.rmtree(worker_out, ignore_errors=True)
    for meta in objects_meta:
        if not meta["free"]:
            meta["sam_mask_views"] = int(fixture_mask_views.get(
                meta["object_id"], 0))
        meta["evidence"] = {
            "depth": "calibrated MoGe depth (per-view free-anchor scale)",
            "mask": ("colour seed" if meta["free"] else
                     f"box-prompted SAM-HQ ({masks_backend})"),
        }
        write_json(run_dir / "objects" / meta["object_id"]
                   / "evidence" / "meta.json", meta)
    # Build and validate every object through the authored pipeline.
    built = []
    for entry in plan.get("objects") or []:
        object_id = str(entry["object_id"])
        object_dir = run_dir / "objects" / object_id
        backend.build(object_dir)
        validation = backend.validate(object_dir)
        print(f"[delivery] {scene}: built {object_id} "
              f"validated={validation.get('passed')}", flush=True)
        built.append({"object_id": object_id,
                      "validated": bool(validation.get("passed")),
                      "findings": len(validation.get("findings") or [])})
    (run_dir / "scene" / "plan.json").write_text(
        json.dumps(plan, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (run_dir / "scene" / "free_objects.json").write_text(
        json.dumps({"free_objects": free_ids}, indent=2) + "\n",
        encoding="utf-8")
    report = export_scene(run_dir, anchored=True)
    interaction = _load_interaction_module().run(
        run_dir / "scene" / "scene.xml", free_objects=set(free_ids),
        anchored=False)
    write_json(run_dir / "scene" / "interaction_report.json", interaction)
    alignment_summary: dict[str, Any] = {}
    if alignment:
        print(f"[delivery] {scene}: alignment evidence render", flush=True)
        try:
            alignment_summary = _alignment_evidence(
                scene, scene_input, run_dir, cameras)
        except Exception as exc:
            alignment_summary = {"error": f"{type(exc).__name__}: {exc}"}
    scan = report.get("scan") or {}
    summary = {
        "schema_version": 1,
        "kind": "phase7_genuine_delivery_run",
        "scene_id": scene,
        "scene_input": str(scene_input),
        "run_dir": str(run_dir),
        "model_calls": 0,
        "fixed_measurement": {
            "tile_count": measurement.get("tile_count"),
            "run_count": measurement.get("run_count"),
            "split_run_count": measurement.get("split_run_count"),
            "calibrated_views": len((calibration.get("details") or {})),
            "bounds": measurement.get("bounds"),
        },
        "objects": objects_meta,
        "built": built,
        "alignment": {key: alignment_summary.get(key) for key in (
            "geoms_with_samples", "aligned_pixels", "error")},
        "scene_passed": report.get("passed"),
        "n_objects": report.get("n_objects"),
        "scan": {key: scan.get(key) for key in (
            "total_pairs", "exempt_pairs", "checked_pairs",
            "penetrating_pairs", "ppen_percent", "ppen_percent_checked",
            "max_penetration_m", "max_penetration_all_m")},
        "interaction_ok": interaction.get("ok"),
        "interaction_failures": interaction.get("failures"),
    }
    write_json(run_dir / "delivery_summary.json", summary)
    print(f"[delivery] {scene}: objects={len(objects_meta)} "
          f"passed={summary['scene_passed']} ppen={scan.get('ppen_percent')} "
          f"checked={scan.get('checked_pairs')} interaction={interaction.get('ok')} "
          f"aligned={alignment_summary.get('aligned_pixels')}", flush=True)
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenes-root", default=str(DATA_ROOT / "scenes_p3"))
    parser.add_argument("--run-root",
                        default=str(DATA_ROOT / "runs_p7" / "p1" / "delivery"))
    parser.add_argument("--scenes", default=",".join(DEFAULT_SCENES))
    parser.add_argument("--out", default=None,
                        help="summary JSON (default <run-root>/delivery_summary.json)")
    parser.add_argument("--masks-backend", choices=["samhq", "none"],
                        default="samhq")
    parser.add_argument("--samhq-checkpoint", default=str(SAMHQ_DEFAULT))
    parser.add_argument("--skip-alignment", action="store_true")
    parser.add_argument("--allow-legacy-write", action="store_true")
    parser.add_argument("--device", default="cuda")
    args = parser.parse_args(argv)
    scenes_root = Path(args.scenes_root)
    run_root = assert_writable(Path(args.run_root),
                               allow_legacy=args.allow_legacy_write)
    run_root.mkdir(parents=True, exist_ok=True)
    # Mandatory calibration self-check before consuming scenes_p3.
    from tools.phase7.calibration_preflight import ensure_calibration

    calibration = ensure_calibration(
        Path(args.out).parent if args.out else run_root)
    if not calibration.get("ok"):
        print("[delivery] calibration self-check failed; aborting", flush=True)
        return 1
    scenes = [s.strip() for s in args.scenes.split(",") if s.strip()]
    summaries = []
    for scene in scenes:
        scene_input = scenes_root / scene
        if not (scene_input / "plan.json").exists():
            print(f"[delivery] skip {scene}: missing plan.json", flush=True)
            continue
        summaries.append(build_scene(
            scene, scene_input, run_root,
            masks_backend=args.masks_backend,
            checkpoint=Path(args.samhq_checkpoint),
            alignment=not args.skip_alignment,
            allow_legacy_write=args.allow_legacy_write,
            device=args.device))
    manifest = {
        "schema_version": 1,
        "run_kind": "phase7_genuine_delivery_run",
        "created_at": _dt.datetime.now().astimezone().isoformat(
            timespec="seconds"),
        "scenes_root": str(scenes_root),
        "run_root": str(run_root),
        "calibration_check": {
            "ok": calibration.get("ok"),
            "out": calibration.get("out"),
        },
        "model_calls": 0,
        "scenes": [item["scene_id"] for item in summaries],
    }
    write_json(run_root / "delivery_manifest.json", manifest)
    out = Path(args.out) if args.out else run_root / "delivery_summary.json"
    write_json(out, {"manifest": manifest, "scenes": summaries},
               allow_legacy=args.allow_legacy_write)
    print(json.dumps({"scenes": len(summaries), "out": str(out)},
                     ensure_ascii=False))
    return 0 if len(summaries) == len(scenes) else 1


if __name__ == "__main__":
    sys.exit(main())
