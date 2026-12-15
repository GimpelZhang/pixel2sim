#!/usr/bin/env python3
"""Re-place hybrid dataset entities with capped measured boxes and re-export.

Depth-region fallback boxes for background entities can span a wall/counter and
swallow free objects.  This deterministic pass rebuilds every dataset entity in
an existing hybrid run with ``cap_measured_box`` applied to its stored measured
box, re-exports each scene, re-runs the interaction test and refreshes
``hybrid_summary.json``.  No Agent model calls are made.

    tools/run.sh python tools/phase4/repair_hybrid_placements.py \
        --run-dir /mnt/E/pixel2sim/runs_p4/hybrid/hybrid_20261215_1050
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _interaction_module():
    path = ROOT / "tools" / "phase3_interaction_test.py"
    spec = importlib.util.spec_from_file_location("interaction", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _repair_free_object(object_dir: Path, category: str | None
                        ) -> dict | None:
    """Re-measure an implausibly large free object with the colour seed."""
    from p2s.measurement.color_seed import free_object_color
    from p2s.mcp_server.backend import RealBackend

    facts_path = object_dir / "facts.json"
    if not facts_path.exists():
        return None
    facts = json.loads(facts_path.read_text(encoding="utf-8"))
    bbox = facts.get("bbox") or {}
    size = bbox.get("size")
    if not size:
        return None
    if max(float(v) for v in size) <= 0.35:
        return None
    color = free_object_color(category, object_dir.name)
    if color is None:
        return {"object_id": object_dir.name, "skipped": "no colour prior"}
    backend = RealBackend()
    measured = backend.measure_free_object(
        object_dir, object_dir / "evidence", color=color,
        source_kind="inferred")
    bbox = (measured or {}).get("bbox") or {}
    size = bbox.get("size")
    center = bbox.get("center")
    if not size or not center:
        return {"object_id": object_dir.name, "error": "no bbox"}
    sx, sy, sz = (max(0.005, float(v)) for v in size)
    cx, cy, cz = (float(v) for v in center)
    text = f"{category or ''} {object_dir.name}".lower()
    if any(word in text for word in ("cylinder", "pot", "cup", "can")):
        radius = max(sx, sy) / 2.0
        source = (
            'from p2s.dsl import Program\n'
            'from p2s.dsl.helpers import standing_cylinder\n\n'
            f'p = Program("{object_dir.name}")\n'
            f'p.link("body").cylinder(**standing_cylinder('
            f'radius={radius:.6g}, height={sz:.6g}))\n'
            'p.build()\n')
    else:
        source = (
            'from p2s.dsl import Program\n'
            'from p2s.dsl.helpers import center_z\n\n'
            f'p = Program("{object_dir.name}")\n'
            f'p.link("body").box(size=({sx:.6g}, {sy:.6g}, {sz:.6g}), '
            f'center=(0, 0, center_z({sz:.6g})))\n'
            'p.build()\n')
    (object_dir / "program.py").write_text(source, encoding="utf-8")
    pose = {"xyz": [cx, cy, cz - sz / 2.0], "rpy": [0.0, 0.0, 0.0]}
    (object_dir / "fit.json").write_text(
        json.dumps({"pose": pose, "source": "colour_seed_bbox_centre"},
                   indent=2) + "\n", encoding="utf-8")
    for stale in ("object.xml", "spec.json", "report.json"):
        path = object_dir / stale
        if path.exists():
            path.unlink()
    backend.build(object_dir)
    backend.validate(object_dir)
    return {"object_id": object_dir.name, "new_size": size,
            "new_center": center}


def _write_free_program_and_export(object_dir: Path, facts: dict,
                                   category: str | None) -> None:
    from p2s.mcp_server.backend import RealBackend

    bbox = facts.get("bbox") or {}
    size = bbox.get("size")
    center = bbox.get("center")
    if not size or not center:
        raise ValueError("facts have no bbox")
    sx, sy, sz = (max(0.005, float(v)) for v in size)
    cx, cy, cz = (float(v) for v in center)
    text = f"{category or ''} {object_dir.name}".lower()
    if any(word in text for word in ("cylinder", "pot", "cup", "can")):
        radius = max(sx, sy) / 2.0
        source = (
            'from p2s.dsl import Program\n'
            'from p2s.dsl.helpers import standing_cylinder\n\n'
            f'p = Program("{object_dir.name}")\n'
            f'p.link("body").cylinder(**standing_cylinder('
            f'radius={radius:.6g}, height={sz:.6g}))\n'
            'p.build()\n')
    else:
        source = (
            'from p2s.dsl import Program\n'
            'from p2s.dsl.helpers import center_z\n\n'
            f'p = Program("{object_dir.name}")\n'
            f'p.link("body").box(size=({sx:.6g}, {sy:.6g}, {sz:.6g}), '
            f'center=(0, 0, center_z({sz:.6g})))\n'
            'p.build()\n')
    (object_dir / "program.py").write_text(source, encoding="utf-8")
    pose = {"xyz": [cx, cy, cz - sz / 2.0], "rpy": [0.0, 0.0, 0.0]}
    (object_dir / "fit.json").write_text(
        json.dumps({"pose": pose, "source": "colour_seed_bbox_centre"},
                   indent=2) + "\n", encoding="utf-8")
    for stale in ("object.xml", "object.xml.unresolved", "spec.json", "report.json"):
        path = object_dir / stale
        if path.exists():
            path.unlink()
    backend = RealBackend()
    backend.build(object_dir)
    backend.validate(object_dir)


def _repair_missing_free_objects(scene_dir: Path) -> list[dict]:
    """Re-measure free objects from full-resolution scene inputs when the
    region-cropped run failed to measure or include them."""
    import os
    from p2s.measurement.color_seed import free_object_color
    from p2s.mcp_server.backend import RealBackend

    data_root = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
    scene_input = data_root / "scenes_p3" / scene_dir.name
    plan_path = scene_dir / "scene" / "plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8")) if plan_path.exists() else {}
    ids = []
    categories = {}
    for entry in plan.get("objects") or []:
        oid = str(entry.get("object_id"))
        if entry.get("free") or oid.startswith("p3_free") or oid in (
                "counter_box", "counter_cylinder"):
            ids.append(oid)
            categories[oid] = entry.get("category")
    repaired = []
    for oid in ids:
        object_dir = scene_dir / "objects" / oid
        facts_path = object_dir / "facts.json"
        needs = not (object_dir / "object.xml").exists()
        if facts_path.exists():
            facts = json.loads(facts_path.read_text(encoding="utf-8"))
            size = (facts.get("bbox") or {}).get("size")
            if size and max(float(v) for v in size) > 0.35:
                needs = True
        else:
            needs = True
        if not needs:
            continue
        color = free_object_color(categories.get(oid), oid)
        if color is None or not (scene_input / "cameras.json").exists():
            continue
        temp = scene_dir.parent / "_free_repair" / scene_dir.name / oid
        if temp.exists():
            import shutil

            shutil.rmtree(temp)
        (temp / "evidence" / "depth").mkdir(parents=True)
        import shutil

        shutil.copy2(scene_input / "cameras.json", temp / "cameras.json")
        for source_dir, target_dir in (
                (scene_input / "rgb", temp / "observations"),
                (scene_input / "depth", temp / "evidence" / "depth")):
            if not source_dir.is_dir():
                continue
            target_dir.mkdir(parents=True, exist_ok=True)
            for path in sorted(source_dir.glob("*.png")) + sorted(source_dir.glob("*.npy")):
                shutil.copy2(path, target_dir / path.name)
        backend = RealBackend()
        try:
            facts = backend.measure_free_object(
                temp, temp / "evidence", color=color, source_kind="inferred")
        except Exception as exc:
            repaired.append({"object_id": oid, "error":
                             f"{type(exc).__name__}: {exc}"})
            continue
        object_dir.mkdir(parents=True, exist_ok=True)
        facts_path.write_text(json.dumps(facts, indent=2) + "\n", encoding="utf-8")
        _write_free_program_and_export(object_dir, facts, categories.get(oid))
        size = (facts.get("bbox") or {}).get("size")
        repaired.append({"object_id": oid, "new_size": size,
                         "new_center": (facts.get("bbox") or {}).get("center")})
    return repaired


def repair_scene(scene_dir: Path) -> dict:
    from p2s.scene.assembly import export_scene
    from p2s.scene.hybrid import build_dataset_object, cap_measured_box

    plan_path = scene_dir / "scene" / "plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8")) if plan_path.exists() else {}
    category_by_id = {str(entry.get("object_id")): entry.get("category")
                      for entry in plan.get("objects") or []}
    free_ids = {str(entry.get("object_id")) for entry in plan.get("objects") or []
                if entry.get("free") or str(entry.get("object_id")).startswith(
                    "p3_free") or str(entry.get("object_id")) in (
                        "counter_box", "counter_cylinder")}
    repaired_free = _repair_missing_free_objects(scene_dir)
    for object_dir in sorted((scene_dir / "objects").iterdir()):
        if not object_dir.is_dir() or object_dir.name not in free_ids:
            continue
        result = _repair_free_object(object_dir,
                                     category_by_id.get(object_dir.name))
        if result:
            repaired_free.append(result)
    repaired = []
    for object_dir in sorted((scene_dir / "objects").iterdir()):
        if not object_dir.is_dir():
            continue
        source_info = object_dir / "asset_source.json"
        if not source_info.exists():
            continue
        info = json.loads(source_info.read_text(encoding="utf-8"))
        facts_path = object_dir / "facts.json"
        if not facts_path.exists():
            continue
        facts = json.loads(facts_path.read_text(encoding="utf-8"))
        bbox = facts.get("bbox") or {}
        size = bbox.get("size")
        center = bbox.get("center")
        if (not size or not center) and bbox.get("min") and bbox.get("max"):
            size = [float(b) - float(a) for a, b in zip(bbox["min"], bbox["max"])]
            center = [(float(a) + float(b)) / 2.0
                      for a, b in zip(bbox["min"], bbox["max"])]
        category = category_by_id.get(object_dir.name)
        if category is None:
            meta_path = object_dir / "object.json"
            if meta_path.exists():
                category = json.loads(meta_path.read_text(encoding="utf-8")).get(
                    "category_name")
        capped_size, capped_center = cap_measured_box(category, size, center)
        build_dataset_object(
            object_dir, info["dataset_object_id"],
            measured_size=capped_size, measured_center=capped_center)
        repaired.append({"object_id": object_dir.name,
                         "dataset_object_id": info["dataset_object_id"],
                         "old_size": size, "new_size": capped_size,
                         "new_center": capped_center})
    report = export_scene(scene_dir)
    interaction = _interaction_module().run(scene_dir / "scene" / "scene.xml")
    (scene_dir / "scene" / "interaction_report.json").write_text(
        json.dumps(interaction, indent=2) + "\n", encoding="utf-8")
    scan = report.get("scan") or {}
    checked = int(scan.get("checked_pairs") or 0)
    max_pen = float(scan.get("max_penetration_m") or 0.0)
    ppen = float(scan.get("ppen_percent") or 0.0)
    c5_ok = bool(ppen < 3.0 and checked > 0 and max_pen >= -0.05
                 and interaction.get("ok"))
    # Keep the coordinator summary consistent with the repaired scene so a
    # reader never sees the pre-repair scan numbers.
    coord_path = scene_dir / "summary.json"
    if coord_path.exists():
        try:
            coord = json.loads(coord_path.read_text(encoding="utf-8"))
            coord["scene_report_before_repair"] = coord.get("scene_report")
            coord["scene_report"] = report
            coord["c5_gate"] = {"ok": c5_ok, "checked_pairs": checked,
                                "max_penetration_m": max_pen,
                                "ppen_percent": ppen,
                                "interaction_ok": interaction.get("ok"),
                                "placement_repair": True}
            coord_path.write_text(
                json.dumps(coord, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8")
        except (OSError, ValueError):
            pass
    summary_path = scene_dir / "hybrid_summary.json"
    if not summary_path.exists() and not (scene_dir / "summary.json").exists():
        # Worker was interrupted before writing the coordinator summary: rebuild
        # the accounting from the plan and the shared receipt trace.
        receipts_path = scene_dir / "traces" / "tool_receipts.jsonl"
        coordinator_calls = 0
        author_calls: list[int] = []
        current = 0
        if receipts_path.exists():
            for line in receipts_path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                receipt = json.loads(line)
                if receipt.get("role") == "coordinator":
                    coordinator_calls += 1
                elif receipt.get("role") == "object_author":
                    ordinal = int(receipt.get("ordinal") or 0)
                    if ordinal == 0 and current:
                        author_calls.append(current)
                        current = 0
                    current += 1
        if current:
            author_calls.append(current)
        plan = json.loads(plan_path.read_text(encoding="utf-8")) if plan_path.exists() else {}
        entries = plan.get("objects") or []
        try:
            start = (scene_dir / "scene" / "plan.json").stat().st_mtime
            end = receipts_path.stat().st_mtime if receipts_path.exists() else start
            elapsed = max(0.0, end - start)
        except OSError:
            elapsed = None
        summary_payload = {
            "scene_id": scene_dir.name,
            "run_dir": str(scene_dir),
            "total_calls": coordinator_calls + sum(author_calls),
            "coordinator_calls": coordinator_calls,
            "author_calls": author_calls,
            "rounds": None,
            "plan_asset_summary": plan.get("asset_source_summary") or {
                "total": len(entries),
                "dataset": sum(1 for entry in entries
                               if entry.get("asset_source") == "dataset"),
                "rebuild": sum(1 for entry in entries
                               if entry.get("asset_source") != "dataset"),
            },
            "entries": [{key: entry.get(key) for key in (
                "object_id", "category", "asset_source", "asset_source_reason",
                "dataset_object_id")} for entry in entries],
            "scene_passed": report.get("passed"),
            "ppen_percent": (report.get("scan") or {}).get("ppen_percent"),
            "max_penetration_m": (report.get("scan") or {}).get("max_penetration_m"),
            "n_objects": report.get("n_objects"),
            "interaction_ok": interaction.get("ok"),
            "interaction_failures": interaction.get("failures"),
            "time": {"elapsed_s": round(elapsed, 1) if elapsed is not None else None,
                     "source": "receipt_file_span"},
            "scene_loop": None,
            "scene_report_path": str(scene_dir / "scene" / "scene_report.json"),
            "recovered_from_traces": True,
        }
        summary_path.write_text(
            json.dumps(summary_payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8")
    if not summary_path.exists():
        coordinator_path = scene_dir / "summary.json"
        if coordinator_path.exists():
            summary = json.loads(coordinator_path.read_text(encoding="utf-8"))
            report = {**report}
            summary_payload = {
                "scene_id": scene_dir.name,
                "run_dir": str(scene_dir),
                "total_calls": summary.get("total_calls"),
                "coordinator_calls": (summary.get("budget") or {}).get("calls_used"),
                "author_calls": [entry.get("budget", {}).get("calls_used")
                                 for entry in summary.get("authors") or []],
                "rounds": summary.get("rounds"),
                "plan_asset_summary": (summary.get("plan") or {}).get(
                    "asset_source_summary"),
                "entries": [{key: entry.get(key) for key in (
                    "object_id", "category", "asset_source",
                    "asset_source_reason", "dataset_object_id")}
                    for entry in (summary.get("plan") or {}).get("objects") or []],
                "scene_passed": report.get("passed"),
                "ppen_percent": (report.get("scan") or {}).get("ppen_percent"),
                "max_penetration_m": (report.get("scan") or {}).get("max_penetration_m"),
                "n_objects": report.get("n_objects"),
                "interaction_ok": interaction.get("ok"),
                "interaction_failures": interaction.get("failures"),
                "time": summary.get("time"),
                "scene_loop": summary.get("scene_loop"),
                "scene_report_path": str(scene_dir / "scene" / "scene_report.json"),
                "recovered_from_coordinator_summary": True,
            }
            summary_path.write_text(
                json.dumps(summary_payload, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8")
    if summary_path.exists():
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        summary["scene_passed"] = report.get("passed")
        summary["ppen_percent"] = scan.get("ppen_percent")
        summary["max_penetration_m"] = scan.get("max_penetration_m")
        summary["checked_pairs"] = checked
        summary["total_pairs"] = int(scan.get("total_pairs") or 0)
        summary["exempt_pairs"] = int(scan.get("exempt_pairs") or 0)
        summary["c5_gate"] = {"ok": c5_ok, "checked_pairs": checked,
                              "max_penetration_m": max_pen,
                              "ppen_percent": ppen,
                              "interaction_ok": interaction.get("ok")}
        summary["n_objects"] = report.get("n_objects")
        summary["interaction_ok"] = interaction.get("ok")
        summary["interaction_failures"] = interaction.get("failures")
        summary["placement_repair"] = {
            "repaired_objects": len(repaired),
            "repaired_free_objects": repaired_free,
            "rule": "cap_measured_box (category extents); free objects >0.35m remeasured",
        }
        summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
                                encoding="utf-8")
    return {"scene": scene_dir.name, "repaired": len(repaired),
            "repaired_free": repaired_free,
            "passed": report.get("passed"),
            "c5_gate_ok": c5_ok,
            "checked_pairs": checked,
            "max_penetration_m": scan.get("max_penetration_m"),
            "ppen_percent": scan.get("ppen_percent"),
            "interaction_ok": interaction.get("ok")}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--only", default=None)
    args = parser.parse_args(argv)
    root = Path(args.run_dir)
    for scene_dir in sorted(path for path in root.iterdir() if path.is_dir()):
        if args.only and args.only not in scene_dir.name:
            continue
        if not (scene_dir / "scene" / "scene.xml").exists():
            print(f"[repair] skip {scene_dir.name}: no scene.xml")
            continue
        result = repair_scene(scene_dir)
        print(json.dumps(result, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
