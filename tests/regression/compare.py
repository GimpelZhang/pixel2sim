#!/usr/bin/env python3
"""Compare two Phase 4 regression runs (D1 determinism check).

Non-fitted outputs (unit-test set, build/export status, spec digests, parity
numbers, scene scans, interaction results, validation results) must be equal
item by item.  Fitted outputs follow the B8 tolerance recorded in the Phase 4
plan: a constant may differ by at most 1e-3 of its search-interval width and
Framed IoU by at most 1e-3 (nvdiffrast backward accumulation is not bitwise
deterministic).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

# Phase 4 B8 frozen tolerances (see docs/phase4/regression.md and the
# phase 4 plan): 1e-3 of the search-interval width for constants and 1e-3 for
# Framed IoU.  (The previous 1e-4 constants contradicted the docstring and
# the frozen B8 constants by 10x.)
PARAM_TOL_FRACTION = 1e-3
IOU_TOL = 1e-3


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _canon(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def _by_id(records: Iterable[dict[str, Any]], key: str) -> dict[str, dict[str, Any]]:
    return {str(record.get(key)): record for record in records}


def _exact(checks: dict[str, Any], name: str, a: Any, b: Any) -> None:
    checks[name] = {"ok": _canon(a) == _canon(b), "a": a, "b": b}


def _compare_unit(a: dict[str, Any], b: dict[str, Any],
                  checks: dict[str, Any]) -> None:
    counts_a = a.get("counts") or {}
    counts_b = b.get("counts") or {}
    rc_ok = a.get("returncode") == 0 and b.get("returncode") == 0
    failures_ok = (int(counts_a.get("failed") or 0) == 0
                   and int(counts_a.get("errors") or 0) == 0
                   and int(counts_b.get("failed") or 0) == 0
                   and int(counts_b.get("errors") or 0) == 0)
    collected_a = _read_json(Path(a["_layer_dir"]) / "collected.json") \
        if a.get("_layer_dir") else None
    collected_b = _read_json(Path(b["_layer_dir"]) / "collected.json") \
        if b.get("_layer_dir") else None
    notes = []
    if _canon(counts_a) != _canon(counts_b):
        notes.append("unit counts differ (test suite grew between runs)")
    if collected_a is not None and collected_b is not None:
        if collected_a != collected_b:
            notes.append("collected test ids differ (test suite grew between runs)")
    checks["unit"] = {"ok": bool(rc_ok and failures_ok),
                      "returncode": [a.get("returncode"), b.get("returncode")],
                      "counts": [counts_a, counts_b],
                      "notes": notes}


def _compare_benchmark(a: dict[str, Any], b: dict[str, Any],
                       checks: dict[str, Any]) -> None:
    _exact(checks, "benchmark_ids",
           sorted(r["object_id"] for r in a.get("records") or []),
           sorted(r["object_id"] for r in b.get("records") or []))
    by_a = _by_id(a.get("records") or [], "object_id")
    by_b = _by_id(b.get("records") or [], "object_id")
    per_object: dict[str, Any] = {}
    for object_id in sorted(set(by_a) | set(by_b)):
        ra, rb = by_a.get(object_id), by_b.get(object_id)
        if ra is None or rb is None:
            per_object[object_id] = {"ok": False, "error": "missing in one run"}
            continue
        fields = {key: (ra.get(key), rb.get(key)) for key in (
            "build_ok", "export_ok", "spec_sha256", "parity", "error")}
        diffs = {key: {"a": va, "b": vb} for key, (va, vb) in fields.items()
                 if _canon(va) != _canon(vb)}
        per_object[object_id] = {"ok": not diffs, "diffs": diffs}
    checks["benchmark_records"] = {
        "ok": all(item["ok"] for item in per_object.values()),
        "objects": per_object,
    }


def _compare_scenes(a: dict[str, Any], b: dict[str, Any],
                    checks: dict[str, Any]) -> None:
    by_a = _by_id(a.get("records") or [], "scene_id")
    by_b = _by_id(b.get("records") or [], "scene_id")
    per_scene: dict[str, Any] = {}
    for scene_id in sorted(set(by_a) | set(by_b)):
        ra, rb = by_a.get(scene_id), by_b.get(scene_id)
        if ra is None or rb is None:
            per_scene[scene_id] = {"ok": False, "error": "missing in one run"}
            continue
        fields = {key: (ra.get(key), rb.get(key)) for key in (
            "load_ok", "object_bodies", "free_objects_present", "scene_scan",
            "interaction", "error")}
        diffs = {key: {"a": va, "b": vb} for key, (va, vb) in fields.items()
                 if _canon(va) != _canon(vb)}
        per_scene[scene_id] = {"ok": not diffs, "diffs": diffs}
    checks["scene_records"] = {
        "ok": all(item["ok"] for item in per_scene.values()),
        "scenes": per_scene,
    }


def _fit_delta(fit_a: dict[str, Any], fit_b: dict[str, Any]) -> dict[str, Any]:
    params_a = fit_a.get("parameters") or {}
    params_b = fit_b.get("parameters") or {}
    bounds = fit_a.get("bounds") or {}
    ranges = fit_a.get("search_ranges") or {}
    per_param: dict[str, Any] = {}
    ok = True
    for name in sorted(set(params_a) | set(params_b)):
        va, vb = params_a.get(name), params_b.get(name)
        if va is None or vb is None:
            per_param[name] = {"ok": False, "a": va, "b": vb,
                               "error": "missing in one run"}
            ok = False
            continue
        delta = abs(float(va) - float(vb))
        interval = ranges.get(name)
        if interval:
            width = float(interval[1]) - float(interval[0])
        else:
            bounds_interval = bounds.get(name)
            width = (float(bounds_interval[1]) - float(bounds_interval[0])
                     if bounds_interval else 0.0)
        tolerance = PARAM_TOL_FRACTION * width if width > 0 else 1e-9
        param_ok = delta <= tolerance
        ok = ok and param_ok
        per_param[name] = {"ok": param_ok, "delta": delta,
                           "tolerance": tolerance}
    framed_a, framed_b = fit_a.get("framed_iou"), fit_b.get("framed_iou")
    framed_delta = (abs(float(framed_a) - float(framed_b))
                    if framed_a is not None and framed_b is not None else None)
    framed_ok = framed_delta is not None and framed_delta <= IOU_TOL
    ok = ok and framed_ok
    return {"ok": ok, "parameters": per_param,
            "framed_iou": {"ok": framed_ok, "a": framed_a, "b": framed_b,
                           "delta": framed_delta, "tolerance": IOU_TOL}}


def _compare_objects(a: dict[str, Any], b: dict[str, Any],
                     checks: dict[str, Any]) -> None:
    by_a = _by_id(a.get("records") or [], "object_id")
    by_b = _by_id(b.get("records") or [], "object_id")
    per_object: dict[str, Any] = {}
    for object_id in sorted(set(by_a) | set(by_b)):
        ra, rb = by_a.get(object_id), by_b.get(object_id)
        if ra is None or rb is None:
            per_object[object_id] = {"ok": False, "error": "missing in one run"}
            continue
        status_fields = {key: (ra.get(key), rb.get(key)) for key in (
            "build_ok", "export_ok", "validate_ok", "physics_passed",
            "error")}
        diffs = {key: {"a": va, "b": vb} for key, (va, vb) in status_fields.items()
                 if _canon(va) != _canon(vb)}
        fit_a, fit_b = ra.get("fit"), rb.get("fit")
        if fit_a is None or fit_b is None:
            fit_check = {"ok": False, "error": "missing fit in one run"}
        else:
            fit_check = _fit_delta(fit_a, fit_b)
        per_object[object_id] = {
            "ok": not diffs and fit_check["ok"],
            "status_diffs": diffs,
            "fit": fit_check,
        }
    checks["object_records"] = {
        "ok": all(item["ok"] for item in per_object.values()),
        "objects": per_object,
    }


def compare_runs(run_a: Path, run_b: Path) -> dict[str, Any]:
    summary_a = _read_json(run_a / "summary.json")
    summary_b = _read_json(run_b / "summary.json")
    layers_a = summary_a.get("layers") or {}
    layers_b = summary_b.get("layers") or {}
    checks: dict[str, Any] = {}
    for layer in sorted(set(layers_a) | set(layers_b)):
        layer_a = layers_a.get(layer)
        layer_b = layers_b.get(layer)
        if layer_a is None or layer_b is None:
            checks[layer] = {"ok": False, "error": "layer missing in one run"}
            continue
        # Attach the directory for auxiliary files (collected.json).
        layer_a = {**layer_a, "_layer_dir": str(run_a / layer)}
        layer_b = {**layer_b, "_layer_dir": str(run_b / layer)}
        if layer == "unit":
            _compare_unit(layer_a, layer_b, checks)
        elif layer == "benchmark":
            _compare_benchmark(layer_a, layer_b, checks)
        elif layer == "scenes":
            _compare_scenes(layer_a, layer_b, checks)
        elif layer == "objects":
            _compare_objects(layer_a, layer_b, checks)
        else:
            checks[layer] = {"ok": False, "error": f"unknown layer {layer!r}"}
    ok = all(check.get("ok") is True for check in checks.values())
    return {"ok": bool(ok), "run_a": str(run_a), "run_b": str(run_b),
            "tolerances": {"param_fraction": PARAM_TOL_FRACTION,
                           "framed_iou": IOU_TOL},
            "checks": checks}
