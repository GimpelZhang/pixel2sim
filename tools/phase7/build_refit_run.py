#!/usr/bin/env python3
"""Phase 7 P1: third arm - old program structure refit on calibrated input.

Builds ``delivery_refit`` runs: old object program structures from
``runs_p3/p8_scenes_final`` (kept unchanged at the AST/topology level) are
deterministically refit (parameters + pose, zero Agent model calls) against
evidence generated on the chosen scene input (``scenes_p3`` for the calibration
variable-isolated arm; ``scenes_p3_broken_baseline`` for the old-calibration
arm).  Fitted parameter defaults are baked into the program before the final
Blender build so the delivered geometry reflects the refit dimensions.

Objects without an old program are filled with the measured-box primitive
(recorded per object as ``fallback_primitive``), so every scene keeps the full
10-entity plan set.

    tools/run.sh python tools/phase7/build_refit_run.py \
        --scenes-root /mnt/E/pixel2sim/scenes_p3 \
        --old-root /mnt/E/pixel2sim/runs_p3/p8_scenes_final \
        --run-root /mnt/E/pixel2sim/runs_p7/p1/delivery_refit \
        --out /mnt/E/pixel2sim/runs_p7/p1/delivery_refit_summary.json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Any

os.environ.setdefault("MUJOCO_GL", "egl")

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from p2s.io.legacy_guard import assert_writable, write_json  # noqa: E402

import build_delivery_run as bdr  # noqa: E402

DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))


def _bake_parameters(program_path: Path, parameters: dict[str, Any]) -> int:
    """Rewrite ``p.param("name", <default>, ...)`` defaults with fitted values."""
    if not parameters:
        return 0
    text = program_path.read_text(encoding="utf-8")
    replaced = 0
    for name, value in parameters.items():
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        pattern = re.compile(
            r"(\.param\(\s*[\"']" + re.escape(str(name))
            + r"[\"']\s*,\s*)([-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?)")

        def repl(match: re.Match[str]) -> str:
            nonlocal replaced
            replaced += 1
            return match.group(1) + f"{number:.9g}"

        text, count = pattern.subn(repl, text)
    program_path.write_text(text, encoding="utf-8")
    return replaced


def _local_bbox_center(program_path: Path, base_dir: Path
                       ) -> list[float]:
    from p2s.dsl.twin.scene import evaluate, run_program

    spec = run_program(program_path, None)
    scene = evaluate(spec, None, base_dir=base_dir)
    chunks = []
    for link in scene.links:
        verts = link.verts.detach().double().cpu().numpy()
        pose = link.pose
        try:
            pmat = pose.detach().double().cpu().numpy()
        except Exception:
            pmat = None
        if pmat is not None and pmat.shape == (4, 4):
            verts = verts @ pmat[:3, :3].T + pmat[:3, 3]
        chunks.append(verts)
    if not chunks:
        return [0.0, 0.0, 0.0]
    allv = np.concatenate(chunks, axis=0)
    lo, hi = allv.min(axis=0), allv.max(axis=0)
    return [float(v) for v in (lo + hi) / 2.0]


def build_scene(scene: str, scene_input: Path, old_root: Path,
                run_root: Path, *, fit_config: Path,
                masks_backend: str = "samhq",
                checkpoint: Path = bdr.SAMHQ_DEFAULT,
                alignment: bool = True, allow_legacy_write: bool = False,
                device: str = "cuda") -> dict[str, Any]:
    from p2s.measurement.scene_fixtures import measure_plan_fixtures
    from p2s.mcp_server.backend import RealBackend
    from p2s.optimizer.fit import fit_program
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
    old_scene_dir = old_root / scene
    for entry in plan.get("objects") or []:
        object_id = str(entry["object_id"])
        object_dir = run_dir / "objects" / object_id
        object_dir.mkdir(parents=True, exist_ok=True)
        is_free = bool(entry.get("free") or object_id.startswith("p3_free"))
        if is_free:
            item = free_by_name.get(object_id)
            if item is None:
                lo, hi = [0.0, 0.0, 0.0], [0.05, 0.05, 0.05]
                kind, source_method = "box", "free_placeholder"
            else:
                lo, hi = bdr._free_box(item)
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
        bdr._copy_scene_views(scene_input, object_dir)
        (object_dir / "cameras.json").write_text(
            json.dumps(cameras, indent=2) + "\n", encoding="utf-8")
        (object_dir / "object.json").write_text(json.dumps({
            "object_id": object_id,
            "category_name": entry.get("category"),
            "segmentation_prompt": entry.get("segmentation_prompt"),
            "region": entry.get("region"),
            "free": is_free,
        }, indent=2) + "\n", encoding="utf-8")
        bdr._write_depth_evidence(scene_input, object_dir, scales)
        old_program = old_scene_dir / "objects" / object_id / "program.py"
        structure_source = "fallback_primitive"
        old_lines = 0
        if old_program.exists():
            text = old_program.read_text(encoding="utf-8")
            (object_dir / "program.py").write_text(text, encoding="utf-8")
            structure_source = "old_program_structure"
            old_lines = len(text.splitlines())
            # facts for the measured box (audit sizes + initial pose reference)
            from p2s.measurement.facts import make_facts, write_facts
            lo = np.asarray(box["min"], dtype=float)
            hi = np.asarray(box["max"], dtype=float)
            size = np.maximum(hi - lo, 1e-3)
            centre = 0.5 * (lo + hi)
            facts = make_facts(
                object_id,
                bbox={"min": lo.tolist(), "max": hi.tolist(),
                      "size": size.tolist(), "center": centre.tolist()},
                source={"kind": "inferred", "method": "phase7_fixture_fixed_measurement"},
                notes=[f"category={entry.get('category')!r}",
                       "structure_source=old_program_structure"],
                confidence={"kind": "untrusted" if box.get("untrusted") else "high",
                            "untrusted": bool(box.get("untrusted")),
                            "method": "phase7_fixture_fixed_measurement"})
            write_facts(object_dir / "facts.json", facts)
        else:
            bdr._write_program(object_dir, object_id, box,
                               entry.get("category"), kind, source_method)
        if is_free and free_by_name.get(object_id) is not None:
            mask_views = bdr._write_free_masks(
                scene_input, object_dir, free_by_name[object_id], cameras, scales)
        else:
            mask_views = 0
        objects_meta.append({
            "object_id": object_id, "free": is_free,
            "structure_source": structure_source,
            "old_program_lines": old_lines,
            "box_source": box.get("source"),
            "untrusted": bool(box.get("untrusted")),
            "free_mask_views": mask_views,
        })
    fixture_mask_views: dict[str, int] = {oid: 0 for oid in fixture_ids}
    if masks_backend == "samhq" and fixture_ids:
        print(f"[refit] {scene}: SAM-HQ box masks for {len(fixture_ids)} fixtures",
              flush=True)
        views = bdr._fixture_box_prompts(scene_input, cameras, all_boxes,
                                         fixture_ids)
        worker_out = run_dir / "_samhq_masks"
        bdr._run_box_mask_worker(views, worker_out, checkpoint, device=device)
        fixture_mask_views = bdr._assign_fixture_masks(worker_out, run_dir,
                                                       fixture_ids)
        shutil.rmtree(worker_out, ignore_errors=True)
    for meta in objects_meta:
        if not meta["free"]:
            meta["sam_mask_views"] = int(fixture_mask_views.get(
                meta["object_id"], 0))
        write_json(run_dir / "objects" / meta["object_id"]
                   / "evidence" / "meta.json", meta)
    # fit_program requires a mask file for every camera view; write empty
    # masks for views where the object's box prompt was degenerate/invisible.
    resolution = cameras.get("resolution") or [512, 512]
    height, width = int(resolution[1]), int(resolution[0])
    for entry in plan.get("objects") or []:
        mask_dir = run_dir / "objects" / str(entry["object_id"]) / "evidence" / "mask"
        mask_dir.mkdir(parents=True, exist_ok=True)
        for view in cameras.get("views") or []:
            path = mask_dir / f"{str(view['name'])}.npy"
            if not path.exists():
                np.save(path, np.zeros((height, width), dtype=bool))
    # Deterministic parameter + pose refit for old-program objects.
    fit_results = []
    for meta in objects_meta:
        object_id = meta["object_id"]
        object_dir = run_dir / "objects" / object_id
        if meta["structure_source"] != "old_program_structure":
            continue
        program = object_dir / "program.py"
        box = all_boxes[object_id]
        lo = np.asarray(box["min"], dtype=float)
        hi = np.asarray(box["max"], dtype=float)
        target_centre = 0.5 * (lo + hi)
        try:
            local_centre = _local_bbox_center(program, object_dir)
        except Exception:
            local_centre = [0.0, 0.0, 0.0]
        initial_xyz = np.asarray(target_centre, dtype=float) - np.asarray(
            local_centre, dtype=float)
        initial_pose = {"xyz": [float(v) for v in initial_xyz],
                        "rpy": [0.0, 0.0, 0.0]}
        print(f"[refit] {scene}: fit {object_id} "
              f"({meta['old_program_lines']} lines)", flush=True)
        try:
            fit = fit_program(
                program, object_dir / "evidence", object_dir / "fit.json",
                max_seconds=30.0, seed=0, config_path=fit_config,
                cameras_path=object_dir / "cameras.json",
                initial_pose=initial_pose)
            baked = _bake_parameters(program, fit.get("parameters") or {})
            fit_results.append({
                "object_id": object_id,
                "framed_iou": fit.get("framed_iou"),
                "admitted": fit.get("admitted"),
                "kept_initial": fit.get("kept_initial"),
                "duration_s": fit.get("duration_s"),
                "parameters": fit.get("parameters"),
                "baked_params": baked,
                "error": None,
            })
            meta["fit"] = {key: fit_results[-1][key] for key in (
                "framed_iou", "admitted", "kept_initial", "duration_s",
                "baked_params")}
        except Exception as exc:
            # Keep the old program structure; fall back to the measured-box
            # initial pose so the structure is never replaced by a primitive.
            fit_results.append({"object_id": object_id,
                                "error": f"{type(exc).__name__}: {exc}"})
            fit_payload = {
                "pose": initial_pose,
                "source": "refit_failed_initial_pose",
                "error": f"{type(exc).__name__}: {exc}",
            }
            (object_dir / "fit.json").write_text(
                json.dumps(fit_payload, indent=2) + "\n", encoding="utf-8")
            meta["fit"] = {"error": fit_payload["error"]}
            print(f"[refit] {scene}: fit {object_id} failed: {exc}", flush=True)
        finally:
            # Release cached CUDA blocks between fits (long refit jobs OOM
            # otherwise after several complex programs in one process).
            import gc
            gc.collect()
            try:
                import torch

                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
                    torch.cuda.ipc_collect()
            except Exception:
                pass
    # Build / export / validate every object with the (baked) program.
    built = []
    for entry in plan.get("objects") or []:
        object_id = str(entry["object_id"])
        object_dir = run_dir / "objects" / object_id
        try:
            backend.build(object_dir)
            validation = backend.validate(object_dir)
            built.append({"object_id": object_id,
                          "validated": bool(validation.get("passed")),
                          "findings": len(validation.get("findings") or [])})
        except Exception as exc:
            built.append({"object_id": object_id, "validated": False,
                          "error": f"{type(exc).__name__}: {exc}"})
        print(f"[refit] {scene}: built {object_id} "
              f"validated={built[-1].get('validated')}", flush=True)
    (run_dir / "scene" / "plan.json").write_text(
        json.dumps(plan, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (run_dir / "scene" / "free_objects.json").write_text(
        json.dumps({"free_objects": free_ids}, indent=2) + "\n",
        encoding="utf-8")
    report = export_scene(run_dir, anchored=True)
    interaction = bdr._load_interaction_module().run(
        run_dir / "scene" / "scene.xml", free_objects=set(free_ids),
        anchored=False)
    write_json(run_dir / "scene" / "interaction_report.json", interaction)
    alignment_summary: dict[str, Any] = {}
    if alignment:
        try:
            alignment_summary = bdr._alignment_evidence(
                scene, scene_input, run_dir, cameras)
        except Exception as exc:
            alignment_summary = {"error": f"{type(exc).__name__}: {exc}"}
    scan = report.get("scan") or {}
    summary = {
        "schema_version": 1,
        "kind": "phase7_refit_old_program_run",
        "scene_id": scene,
        "scene_input": str(scene_input),
        "old_root": str(old_root),
        "run_dir": str(run_dir),
        "model_calls": 0,
        "fit_config": str(fit_config),
        "structure_summary": {
            "old_program": sum(1 for m in objects_meta
                               if m["structure_source"] == "old_program_structure"),
            "fallback_primitive": sum(
                1 for m in objects_meta
                if m["structure_source"] != "old_program_structure"),
        },
        "objects": objects_meta,
        "fits": fit_results,
        "built": built,
        "alignment": {key: alignment_summary.get(key) for key in (
            "geoms_with_samples", "aligned_pixels", "error")},
        "scene_passed": report.get("passed"),
        "n_objects": report.get("n_objects"),
        "scan": {key: scan.get(key) for key in (
            "total_pairs", "exempt_pairs", "checked_pairs",
            "penetrating_pairs", "ppen_percent", "ppen_percent_checked",
            "ppen_percent_no_exempt", "max_penetration_m",
            "max_penetration_all_m")},
        "interaction_ok": interaction.get("ok"),
        "interaction_failures": interaction.get("failures"),
    }
    write_json(run_dir / "delivery_summary.json", summary)
    print(f"[refit] {scene}: old_programs="
          f"{summary['structure_summary']['old_program']}/"
          f"{summary['structure_summary']['fallback_primitive']} fallback "
          f"passed={summary['scene_passed']} ppen={scan.get('ppen_percent')} "
          f"interaction={interaction.get('ok')}", flush=True)
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenes-root", default=str(DATA_ROOT / "scenes_p3"))
    parser.add_argument("--old-root",
                        default=str(DATA_ROOT / "runs_p3" / "p8_scenes_final"))
    parser.add_argument("--run-root",
                        default=str(DATA_ROOT / "runs_p7" / "p1"
                                    / "delivery_refit"))
    parser.add_argument("--scenes", default=",".join(bdr.DEFAULT_SCENES))
    parser.add_argument("--out", default=None)
    parser.add_argument("--fit-config",
                        default=str(ROOT / "configs" / "optimizer.det.yaml"))
    parser.add_argument("--masks-backend", choices=["samhq", "none"],
                        default="samhq")
    parser.add_argument("--samhq-checkpoint", default=str(bdr.SAMHQ_DEFAULT))
    parser.add_argument("--skip-alignment", action="store_true")
    parser.add_argument("--skip-calibration-check", action="store_true",
                        help="use for the old broken-calibration arm only")
    parser.add_argument("--allow-legacy-write", action="store_true")
    parser.add_argument("--device", default="cuda")
    args = parser.parse_args(argv)
    scenes_root = Path(args.scenes_root)
    run_root = assert_writable(Path(args.run_root),
                               allow_legacy=args.allow_legacy_write)
    run_root.mkdir(parents=True, exist_ok=True)
    calibration: dict[str, Any] = {"ok": True, "skipped": True, "out": None}
    if not args.skip_calibration_check:
        from tools.phase7.calibration_preflight import ensure_calibration

        calibration = ensure_calibration(
            Path(args.out).parent if args.out else run_root,
            scenes_root=scenes_root)
        if not calibration.get("ok"):
            print("[refit] calibration self-check failed; aborting", flush=True)
            return 1
    old_root = Path(args.old_root)
    summaries = []
    for scene in [s.strip() for s in args.scenes.split(",") if s.strip()]:
        scene_input = scenes_root / scene
        if not (scene_input / "plan.json").exists():
            print(f"[refit] skip {scene}: missing plan.json", flush=True)
            continue
        summaries.append(build_scene(
            scene, scene_input, old_root, run_root,
            fit_config=Path(args.fit_config),
            masks_backend=args.masks_backend,
            checkpoint=Path(args.samhq_checkpoint),
            alignment=not args.skip_alignment,
            allow_legacy_write=args.allow_legacy_write,
            device=args.device))
    manifest = {
        "schema_version": 1,
        "run_kind": "phase7_refit_old_program_run",
        "scenes_root": str(scenes_root),
        "old_root": str(old_root),
        "run_root": str(run_root),
        "fit_config": str(args.fit_config),
        "model_calls": 0,
        "calibration_check": calibration,
        "scenes": [item["scene_id"] for item in summaries],
    }
    write_json(run_root / "delivery_manifest.json", manifest)
    out = Path(args.out) if args.out else run_root / "delivery_summary.json"
    write_json(out, {"manifest": manifest, "scenes": summaries},
               allow_legacy=args.allow_legacy_write)
    print(json.dumps({"scenes": len(summaries), "out": str(out)},
                     ensure_ascii=False))
    return 0 if len(summaries) == len(set(
        s.strip() for s in args.scenes.split(",") if s.strip())) else 1


if __name__ == "__main__":
    sys.exit(main())
