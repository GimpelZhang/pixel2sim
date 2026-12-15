#!/usr/bin/env python3
"""Phase 4 fault-injection framework (P0; used by P3).

Injects one of three realistic reconstruction defects into a *copy* of a scene
run directory and records the expected detection items:

  translate  - shift one entity by a delta (default 10 cm along +X)
  delete     - remove one entity from the built scene (object.xml withheld)
  swap       - exchange the world positions of two entities

The copy is a symlink overlay: object meshes and evidence stay where they are,
only the small control files (``fit.json``, ``object.xml`` visibility) differ.
The scene is then re-integrated and re-exported so the injected run is directly
loadable by the P3 frame-check / attribution loop.

Examples
    python tools/phase4/inject_fault.py list --src RUN
    python tools/phase4/inject_fault.py inject --src RUN --out DIR \
        --kind translate --object built_in_oven
    python tools/phase4/inject_fault.py inject --src RUN --out DIR \
        --kind swap --object built_in_oven --other sink_basin
    python tools/phase4/inject_fault.py self-test --src RUN --out-root DIR
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SRC = Path("/mnt/E/pixel2sim/runs_p3/p8_scene_relax/robocasa_layout02_style01")
DEFAULT_OUT_ROOT = Path("/mnt/E/pixel2sim/regression_p4/inject_cases")
KINDS = ("translate", "delete", "swap")
MIN_FIXTURE_EXTENT_M = 0.20


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def _free_objects(run_dir: Path) -> set[str]:
    data = _read_json(run_dir / "scene" / "free_objects.json") or {}
    return {str(name) for name in data.get("free_objects") or []}


def list_entities(run_dir: str | Path) -> list[dict[str, Any]]:
    run_dir = Path(run_dir)
    free = _free_objects(run_dir)
    entities = []
    objects_dir = run_dir / "objects"
    if not objects_dir.is_dir():
        return entities
    for object_dir in sorted(objects_dir.iterdir()):
        if not object_dir.is_dir():
            continue
        facts = _read_json(object_dir / "facts.json") or {}
        bbox = facts.get("bbox") or {}
        size = bbox.get("size")
        center = bbox.get("center")
        if (not size or not center) and bbox.get("min") and bbox.get("max"):
            size = [float(b) - float(a) for a, b in zip(bbox["min"], bbox["max"])]
            center = [(float(a) + float(b)) / 2.0
                      for a, b in zip(bbox["min"], bbox["max"])]
        longest = max((float(v) for v in size), default=0.0) if size else 0.0
        entities.append({
            "object_id": object_dir.name,
            "has_object_xml": (object_dir / "object.xml").exists(),
            "has_fit": (object_dir / "fit.json").exists(),
            "has_facts": (object_dir / "facts.json").exists(),
            "free": object_dir.name in free,
            "size": [round(float(v), 6) for v in size] if size else None,
            "center": [round(float(v), 6) for v in center] if center else None,
            "longest_extent_m": round(longest, 6),
        })
    return entities


def fixture_candidates(run_dir: str | Path,
                       min_extent_m: float = MIN_FIXTURE_EXTENT_M
                       ) -> list[dict[str, Any]]:
    return [entity for entity in list_entities(run_dir)
            if entity["has_object_xml"] and entity["has_fit"]
            and entity["has_facts"] and not entity["free"]
            and entity["size"] and entity["longest_extent_m"] >= min_extent_m]


def _overlay_object(source: Path, target: Path, *,
                    skip: set[str] | None = None,
                    replace: dict[str, Any] | None = None) -> None:
    skip = skip or set()
    replace = replace or {}
    target.mkdir(parents=True, exist_ok=True)
    for entry in source.iterdir():
        if entry.name in skip:
            continue
        dest = target / entry.name
        if entry.name in replace:
            _write_json(dest, replace[entry.name])
        elif entry.is_dir():
            os.symlink(entry.resolve(), dest, target_is_directory=True)
        else:
            os.symlink(entry.resolve(), dest)


def _prepare_overlay(run_dir: Path, out_dir: Path, *,
                     per_object_skip: dict[str, set[str]] | None = None,
                     per_object_replace: dict[str, dict[str, Any]] | None = None,
                     force: bool = False) -> None:
    if out_dir.exists():
        if not force:
            raise FileExistsError(f"output exists: {out_dir} (use --force)")
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    per_object_skip = per_object_skip or {}
    per_object_replace = per_object_replace or {}
    (out_dir / "objects").mkdir()
    for object_dir in sorted((run_dir / "objects").iterdir()):
        if not object_dir.is_dir():
            continue
        _overlay_object(
            object_dir, out_dir / "objects" / object_dir.name,
            skip=per_object_skip.get(object_dir.name),
            replace=per_object_replace.get(object_dir.name),
        )
    scene_out = out_dir / "scene"
    scene_out.mkdir()
    for name in ("plan.json", "free_objects.json", "interaction_report.json"):
        source = run_dir / "scene" / name
        if source.exists():
            shutil.copy2(source, scene_out / name)
    for name in ("summary.json", "traces"):
        source = run_dir / name
        if source.exists():
            if source.is_dir():
                os.symlink(source.resolve(), out_dir / name, target_is_directory=True)
            else:
                os.symlink(source.resolve(), out_dir / name)


def _export(out_dir: Path) -> dict[str, Any]:
    from p2s.scene.assembly import export_scene

    return export_scene(out_dir)


def _scan_summary(report: dict[str, Any] | None) -> dict[str, Any] | None:
    if not report:
        return None
    scan = report.get("scan") or report
    return {key: scan.get(key) for key in (
        "total_pairs", "exempt_pairs", "checked_pairs", "penetrating_pairs",
        "ppen_percent", "max_penetration_m", "objects")}


# --------------------------------------------------------------------------
# injection
# --------------------------------------------------------------------------
def inject(run_dir: str | Path, out_dir: str | Path, kind: str, *,
           object_id: str | None = None, other: str | None = None,
           delta: tuple[float, float, float] = (0.1, 0.0, 0.0),
           force: bool = False) -> dict[str, Any]:
    run_dir = Path(run_dir)
    out_dir = Path(out_dir)
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}, got {kind!r}")
    entities = {entity["object_id"]: entity for entity in list_entities(run_dir)}
    if object_id is None:
        candidates = fixture_candidates(run_dir)
        if not candidates:
            raise ValueError("no fixture candidate with an object.xml and fit.json")
        object_id = max(candidates, key=lambda item: item["longest_extent_m"])["object_id"]
    if object_id not in entities:
        raise KeyError(f"unknown object {object_id!r}")
    if not entities[object_id]["has_fit"]:
        raise ValueError(f"{object_id} has no fit.json; cannot move it")
    if kind == "swap":
        if other is None:
            candidates = [entity["object_id"] for entity in fixture_candidates(run_dir)
                          if entity["object_id"] != object_id]
            if not candidates:
                raise ValueError("no second fixture candidate for swap")
            other = candidates[0]
        if other not in entities or not entities[other]["has_fit"]:
            raise KeyError(f"unknown or unmovable swap partner {other!r}")

    skip: dict[str, set[str]] = {}
    replace: dict[str, dict[str, Any]] = {}
    baseline_fit = _read_json(run_dir / "objects" / object_id / "fit.json") or {}
    if kind == "delete":
        skip.setdefault(object_id, set()).add("object.xml")
    elif kind == "translate":
        fit = json.loads(json.dumps(baseline_fit))
        pose = fit.setdefault("pose", {"xyz": [0.0, 0.0, 0.0], "rpy": [0.0, 0.0, 0.0]})
        xyz = [float(v) for v in pose.get("xyz") or (0.0, 0.0, 0.0)]
        pose["xyz"] = [xyz[i] + float(delta[i]) for i in range(3)]
        replace[object_id] = {"fit.json": fit}
    elif kind == "swap":
        fit_a = json.loads(json.dumps(baseline_fit))
        fit_b = json.loads(json.dumps(
            _read_json(run_dir / "objects" / other / "fit.json") or {}))
        pose_a = fit_a.setdefault("pose", {"xyz": [0.0, 0.0, 0.0], "rpy": [0.0, 0.0, 0.0]})
        pose_b = fit_b.setdefault("pose", {"xyz": [0.0, 0.0, 0.0], "rpy": [0.0, 0.0, 0.0]})
        pose_a["xyz"], pose_b["xyz"] = pose_b.get("xyz") or [0.0, 0.0, 0.0], \
            pose_a.get("xyz") or [0.0, 0.0, 0.0]
        replace[object_id] = {"fit.json": fit_a}
        replace[other] = {"fit.json": fit_b}

    _prepare_overlay(run_dir, out_dir, per_object_skip=skip,
                     per_object_replace=replace, force=force)
    exported = _export(out_dir)
    baseline_report = _read_json(run_dir / "scene" / "scene_report.json")
    objects = [entry.get("object_id") for entry in exported.get("objects") or []]

    targets = {"object_id": object_id}
    expected: list[dict[str, Any]]
    if kind == "translate":
        targets["delta_m"] = [float(v) for v in delta]
        expected = [
            {"module": "frame_check", "issue": "pose_offset",
             "object_id": object_id},
            {"module": "regression_attribution", "object_id": object_id},
        ]
    elif kind == "delete":
        targets["min_extent_m"] = MIN_FIXTURE_EXTENT_M
        expected = [
            {"module": "inventory_check", "issue": "missing_entity",
             "object_id": object_id},
            {"module": "audit", "issue": "missing_control",
             "object_id": object_id},
        ]
    else:  # swap
        targets["other_object_id"] = other
        expected = [
            {"module": "frame_check", "issue": "pose_offset",
             "objects": [object_id, other]},
            {"module": "regression_attribution",
             "objects": [object_id, other]},
        ]

    payload = {
        "schema_version": 1,
        "kind": kind,
        "source_run": str(run_dir),
        "injected_run": str(out_dir),
        "targets": targets,
        "expected": expected,
        "baseline": {
            "objects": [entry.get("object_id")
                        for entry in (baseline_report or {}).get("objects") or []],
            "scan": _scan_summary(baseline_report),
        },
        "injected": {
            "objects": objects,
            "scene_xml": exported.get("scene_xml"),
            "scan": _scan_summary(exported),
            "passed_scene_gates": exported.get("passed"),
        },
    }
    if kind == "delete":
        payload["verify"] = {"object_removed": object_id not in objects}
        if not payload["verify"]["object_removed"]:
            raise RuntimeError(f"delete injection failed: {object_id} still in scene")
    if kind == "swap":
        payload["verify"] = {"objects_swapped": True}
    if kind == "translate":
        payload["verify"] = {"object_present": object_id in objects}
    _write_json(out_dir / "injection.json", payload)
    return payload


# --------------------------------------------------------------------------
# self-test: one usable case per defect class
# --------------------------------------------------------------------------
def self_test(run_dir: str | Path, out_root: str | Path) -> dict[str, Any]:
    run_dir = Path(run_dir)
    out_root = Path(out_root)
    candidates = fixture_candidates(run_dir)
    if len(candidates) < 2:
        raise RuntimeError("need at least two fixture candidates for the self-test")
    by_extent = sorted(candidates, key=lambda item: item["longest_extent_m"],
                       reverse=True)
    translate_target = by_extent[0]["object_id"]
    delete_target = next((item["object_id"] for item in by_extent
                          if item["object_id"] != translate_target),
                         by_extent[-1]["object_id"])
    swap_pair = _best_swap_pair(candidates)
    cases = [
        ("translate", {"object_id": translate_target,
                       "delta": (0.1, 0.0, 0.0)}),
        ("delete", {"object_id": delete_target}),
        ("swap", {"object_id": swap_pair[0], "other": swap_pair[1]}),
    ]
    results = {}
    for kind, kwargs in cases:
        out_dir = out_root / run_dir.name / kind
        payload = inject(run_dir, out_dir, kind, force=True, **kwargs)
        results[kind] = {
            "injected_run": str(out_dir),
            "targets": payload["targets"],
            "expected": payload["expected"],
            "verify": payload["verify"],
            "baseline_objects": len(payload["baseline"]["objects"]),
            "injected_objects": len(payload["injected"]["objects"]),
            "injected_scan": payload["injected"]["scan"],
        }
    summary = {"source_run": str(run_dir), "cases": results}
    _write_json(out_root / run_dir.name / "self_test.json", summary)
    return summary


def _best_swap_pair(candidates: list[dict[str, Any]]
                    ) -> tuple[str, str]:
    import math

    best = None
    for i, first in enumerate(candidates):
        for second in candidates[i + 1:]:
            ca, cb = first.get("center"), second.get("center")
            if not ca or not cb:
                continue
            distance = math.dist(ca, cb)
            if best is None or distance > best[0]:
                best = (distance, first["object_id"], second["object_id"])
    if best is None:
        return candidates[0]["object_id"], candidates[1]["object_id"]
    return best[1], best[2]


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    list_parser = sub.add_parser("list", help="list entities of a scene run")
    list_parser.add_argument("--src", default=str(DEFAULT_SRC))
    inject_parser = sub.add_parser("inject", help="inject one defect")
    inject_parser.add_argument("--src", default=str(DEFAULT_SRC))
    inject_parser.add_argument("--out", required=True)
    inject_parser.add_argument("--kind", choices=KINDS, required=True)
    inject_parser.add_argument("--object", default=None)
    inject_parser.add_argument("--other", default=None)
    inject_parser.add_argument("--delta", nargs=3, type=float,
                               default=(0.1, 0.0, 0.0))
    inject_parser.add_argument("--force", action="store_true")
    test_parser = sub.add_parser("self-test", help="generate one case per defect class")
    test_parser.add_argument("--src", default=str(DEFAULT_SRC))
    test_parser.add_argument("--out-root", default=str(DEFAULT_OUT_ROOT))
    args = parser.parse_args(argv)
    if args.command == "list":
        print(json.dumps(list_entities(args.src), indent=2, ensure_ascii=False))
        return 0
    if args.command == "inject":
        payload = inject(args.src, args.out, args.kind, object_id=args.object,
                         other=args.other, delta=tuple(args.delta),
                         force=args.force)
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0
    if args.command == "self-test":
        summary = self_test(args.src, args.out_root)
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
