"""Phase 7 P7: det finite-difference double-basin guard (diagnostic only).

The guard never changes the D1 comparison ``ok`` definition, the 1e-4
tolerance or the compared object set.  It:

* probes sensitive objects with repeated det fits (same seed) and multiple
  FD step sizes (plus the ``fd_adaptive`` experimental control), writing each
  run and the parameter/Framed differences to disk;
* classifies a double basin when repeated runs or eps changes move Framed /
  parameters beyond the diagnostic tolerance or flip admission;
* records a diagnostic entry for a paired regression run without skipping or
  exempting any object.
"""

from __future__ import annotations

import copy
import json
import tempfile
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG = ROOT / "configs" / "det_guard.yaml"
DET_CONFIG = ROOT / "configs" / "optimizer.det.yaml"


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    import yaml

    target = Path(path) if path else DEFAULT_CONFIG
    if not target.exists():
        return {"sensitive_objects": [], "probe": {
            "repeats": 4, "fd_eps_values": [1e-3, 2e-3, 5e-3],
            "adaptive_control": True, "seed": 0, "max_seconds": 30.0,
            "config": str(DET_CONFIG)},
            "diagnostics": {"output_root": "/mnt/E/pixel2sim/runs_p7/p7/det_guard",
                            "save_per_run": True},
            "rules": {"framed_delta_tolerance": 1e-4,
                      "param_fraction_tolerance": 1e-4,
                      "admission_flip_detected": True}}
    return yaml.safe_load(target.read_text(encoding="utf-8")) or {}


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def _compact(result: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "parameters": result.get("parameters") or {},
        "bounds": result.get("bounds") or {},
        "pose": result.get("pose") or {},
        "framed_iou": result.get("framed_iou"),
        "mean_iou": result.get("mean_iou"),
        "admitted": result.get("admitted"),
        "kept_initial": result.get("kept_initial"),
        "duration_s": result.get("duration_s"),
        "determinism": result.get("determinism") or {},
        "rejection_reasons": result.get("rejection_reasons") or [],
    }


def compare_runs(a: Mapping[str, Any], b: Mapping[str, Any],
                 bounds_a: Mapping[str, Any] | None = None
                 ) -> dict[str, Any]:
    """Parameter fraction delta + Framed delta + admission flip between fits."""
    params_a = a.get("parameters") or {}
    params_b = b.get("parameters") or {}
    bounds = bounds_a or a.get("bounds") or {}
    per_param = {}
    max_fraction = 0.0
    for name in sorted(set(params_a) | set(params_b)):
        va, vb = params_a.get(name), params_b.get(name)
        interval = bounds.get(name)
        width = (float(interval[1]) - float(interval[0])
                 if interval and len(interval) == 2 else 1.0)
        if va is None or vb is None:
            per_param[name] = {"a": va, "b": vb, "fraction": None}
            continue
        fraction = abs(float(va) - float(vb)) / max(width, 1e-12)
        per_param[name] = {"a": float(va), "b": float(vb),
                           "fraction": fraction}
        max_fraction = max(max_fraction, fraction)
    framed_a = a.get("framed_iou")
    framed_b = b.get("framed_iou")
    framed_delta = (abs(float(framed_a) - float(framed_b))
                    if framed_a is not None and framed_b is not None else None)
    return {
        "parameters": per_param,
        "max_param_fraction": max_fraction,
        "framed_delta": framed_delta,
        "admission_flip": bool(a.get("admitted") != b.get("admitted")),
        "admitted": [a.get("admitted"), b.get("admitted")],
    }


def _config_with_override(base_config: Path, out_path: Path,
                          *, fd_eps: float | None = None,
                          fd_adaptive: bool | None = None,
                          fd_flat_threshold: float | None = None,
                          fd_max_eps: float | None = None) -> Path:
    import yaml

    data = yaml.safe_load(base_config.read_text(encoding="utf-8")) or {}
    det = dict(data.get("determinism") or {})
    det.setdefault("mode", "finite_difference")
    if fd_eps is not None:
        det["fd_eps"] = float(fd_eps)
    if fd_adaptive is not None:
        det["fd_adaptive"] = bool(fd_adaptive)
    if fd_flat_threshold is not None:
        det["fd_flat_threshold"] = float(fd_flat_threshold)
    if fd_max_eps is not None:
        det["fd_max_eps"] = float(fd_max_eps)
    data["determinism"] = det
    out_path.write_text(yaml.safe_dump(data, sort_keys=False),
                        encoding="utf-8")
    return out_path


def probe_object(object_id: str, program_path: str | Path,
                 evidence_dir: str | Path, cameras_path: str | Path | None,
                 out_dir: Path, *, config_path: str | Path = DET_CONFIG,
                 repeats: int = 4, eps_values: Sequence[float] = (1e-3, 2e-3, 5e-3),
                 adaptive_control: bool = True, seed: int = 0,
                 max_seconds: float = 30.0, rules: Mapping[str, Any] | None = None
                 ) -> dict[str, Any]:
    from p2s.optimizer.fit import fit_program

    rules = rules or load_config().get("rules") or {}
    framed_tol = float(rules.get("framed_delta_tolerance", 1e-4))
    param_tol = float(rules.get("param_fraction_tolerance", 1e-4))
    obj_dir = Path(out_dir) / "objects" / object_id
    obj_dir.mkdir(parents=True, exist_ok=True)
    base_config = Path(config_path)
    runs: list[dict[str, Any]] = []
    for index in range(max(1, int(repeats))):
        result = fit_program(
            program_path, evidence_dir, obj_dir / f"repeat_{index}.json",
            max_seconds=max_seconds, seed=seed, config_path=base_config,
            cameras_path=(str(cameras_path) if cameras_path else None))
        runs.append(_compact(result))
        print(f"[det_probe] {object_id.split('--')[0]}: repeat {index} "
              f"framed={runs[-1]['framed_iou']} admitted={runs[-1]['admitted']} "
              f"({runs[-1]['duration_s']}s)", flush=True)
    repeat_diffs = [compare_runs(runs[0], run) for run in runs[1:]]
    eps_table = []
    baseline_full = {
        "parameters": runs[0]["parameters"],
        "bounds": (runs[0].get("bounds")
                   or json.loads((obj_dir / "repeat_0.json").read_text(
                       encoding="utf-8")).get("bounds") or {}),
        "framed_iou": runs[0]["framed_iou"],
        "admitted": runs[0]["admitted"],
    }
    import yaml

    base_det = (yaml.safe_load(base_config.read_text(encoding="utf-8"))
                or {}).get("determinism") or {}
    base_eps = float(base_det.get("fd_eps", 1e-3))
    with tempfile.TemporaryDirectory(prefix="p7_eps_") as tmp:
        for eps in eps_values:
            if abs(float(eps) - base_eps) < 1e-12:
                entry = {"fd_eps": float(eps), "same_as_baseline": True,
                         "framed_iou": runs[0]["framed_iou"],
                         "admitted": runs[0]["admitted"],
                         "parameters": runs[0]["parameters"]}
                eps_table.append(entry)
                continue
            config = _config_with_override(
                base_config, Path(tmp) / f"eps_{eps:g}.yaml", fd_eps=float(eps))
            result = fit_program(
                program_path, evidence_dir, obj_dir / f"eps_{eps:g}.json",
                max_seconds=max_seconds, seed=seed, config_path=config,
                cameras_path=(str(cameras_path) if cameras_path else None))
            compact = _compact(result)
            eps_table.append({
                "fd_eps": float(eps),
                "framed_iou": compact["framed_iou"],
                "admitted": compact["admitted"],
                "parameters": compact["parameters"],
                "diff_vs_baseline": compare_runs(baseline_full, compact),
            })
    adaptive_table = []
    if adaptive_control:
        with tempfile.TemporaryDirectory(prefix="p7_adaptive_") as tmp:
            for adaptive in (True,):
                config = _config_with_override(
                    base_config, Path(tmp) / "adaptive.yaml",
                    fd_adaptive=adaptive, fd_flat_threshold=1e-4,
                    fd_max_eps=4.0e-2)
                result = fit_program(
                    program_path, evidence_dir, obj_dir / "adaptive.json",
                    max_seconds=max_seconds, seed=seed, config_path=config,
                    cameras_path=(str(cameras_path) if cameras_path else None))
                compact = _compact(result)
                adaptive_table.append({
                    "fd_adaptive": adaptive,
                    "framed_iou": compact["framed_iou"],
                    "admitted": compact["admitted"],
                    "parameters": compact["parameters"],
                    "diff_vs_baseline": compare_runs(baseline_full, compact),
                    "note": "experiment only; default config keeps fd_adaptive off",
                })
    basin = False
    for diff in repeat_diffs:
        if ((diff["framed_delta"] or 0.0) > framed_tol
                or diff["max_param_fraction"] > param_tol
                or (diff["admission_flip"]
                    and rules.get("admission_flip_detected", True))):
            basin = True
    for entry in eps_table:
        diff = entry.get("diff_vs_baseline")
        if diff and ((diff["framed_delta"] or 0.0) > framed_tol
                     or diff["max_param_fraction"] > param_tol
                     or (diff["admission_flip"]
                         and rules.get("admission_flip_detected", True))):
            basin = True
    summary = {
        "object_id": object_id,
        "program": str(program_path),
        "evidence": str(evidence_dir),
        "repeats": repeats,
        "runs": runs,
        "repeat_diffs": repeat_diffs,
        "eps_table": eps_table,
        "adaptive_table": adaptive_table,
        "basin_detected": bool(basin),
        "comparison_untouched": True,
        "diagnostics_path": str(obj_dir / "probe.json"),
        "probe_rules": dict(rules),
    }
    _write_json(obj_dir / "probe.json", summary)
    _write_json(obj_dir / "differences.json", {
        "object_id": object_id,
        "repeat_diffs": repeat_diffs,
        "eps_diffs": [entry.get("diff_vs_baseline") for entry in eps_table],
        "adaptive_diffs": [entry.get("diff_vs_baseline")
                           for entry in adaptive_table],
    })
    return summary


def guard_check_regression(run_a: str | Path, run_b: str | Path,
                           out_dir: str | Path | None = None,
                           config: Mapping[str, Any] | None = None
                           ) -> dict[str, Any]:
    """Record diagnostic differences for sensitive objects across two runs.

    Does not alter or re-judge the comparison; both run records are read
    read-only and the diagnostic record is written to ``out_dir``.
    """
    config = config if config is not None else load_config()
    out_root = Path(out_dir) if out_dir else Path(
        (config.get("diagnostics") or {}).get(
            "output_root", "/mnt/E/pixel2sim/runs_p7/p7/det_guard"))
    out_root.mkdir(parents=True, exist_ok=True)
    path_a = Path(run_a) / "objects20" / "records.json"
    path_b = Path(run_b) / "objects20" / "records.json"
    records_a = {r["object_id"]: r for r in
                 json.loads(path_a.read_text(encoding="utf-8"))}
    records_b = {r["object_id"]: r for r in
                 json.loads(path_b.read_text(encoding="utf-8"))}
    sensitive = list(config.get("sensitive_objects") or [])
    entries = []
    for object_id in sensitive:
        ra = records_a.get(object_id) or {}
        rb = records_b.get(object_id) or {}
        fit_a = ra.get("fit") or {}
        fit_b = rb.get("fit") or {}
        diff = compare_runs(fit_a, fit_b)
        entry = {
            "object_id": object_id,
            "run_a": str(run_a),
            "run_b": str(run_b),
            "diff": diff,
            "recorded": True,
            "comparison_untouched": True,
            "diagnostic_only": True,
        }
        entries.append(entry)
    record = {
        "schema_version": 1,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "sensitive_objects": sensitive,
        "entries": entries,
        "note": ("diagnostic record only; D1 comparison ok definition, 1e-4 "
                 "tolerance and compared object set unchanged; no object "
                 "skipped"),
    }
    _write_json(out_root / "regression_guard_record.json", record)
    return record
