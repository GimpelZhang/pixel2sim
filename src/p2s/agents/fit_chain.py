"""Phase 16 P2: harness-side fit chain (repair-round refit + fitted facts).

Paper A.2.3: "Before a repair round's sub-agents start, the harness ... fits
each object's measured facts on the program twin (below)"; A.2.1: fitted facts
go to a harness-only file that overrides the facts in the next build.

This module is the harness entry point used by ``SceneCoordinator`` (repair
round path only, ``P2S_REPAIR_ROUND_REFIT=1``) and by the Phase 16 arm builder
(deterministic, zero model calls).  The first-build path is unchanged.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

from p2s.scene.fitted_facts import (
    apply_build_with_overrides,
    fitted_facts_override_enabled,
    program_sha256,
    write_fitted_facts,
)

LEDGER_NAME = "repair_round_refit_ledger.json"


def repair_round_refit_enabled() -> bool:
    return str(os.environ.get("P2S_REPAIR_ROUND_REFIT") or "").strip().lower() \
        in ("1", "true", "yes", "on")


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                              default=float) + "\n", encoding="utf-8")
    tmp.replace(path)


def _default_values(object_dir: Path) -> dict[str, float]:
    try:
        from p2s.dsl.twin.scene import run_program
        spec = run_program(object_dir / "program.py", None)
        return {str(name): float(meta["value"])
                for name, meta in (spec.params or {}).items()}
    except Exception:
        return {}


def refit_measured_facts(object_dir: str | Path, *, round_index: int = 0,
                         backend: Any = None, max_seconds: float = 30.0,
                         enable_fitted_facts: bool | None = None,
                         enable_widening: bool | None = None,
                         enable_hinge: bool | None = None,
                         enable_camera: bool | None = None,
                         apply_fitted_facts: bool = True
                         ) -> dict[str, Any]:
    """Harness refit of one object's measured facts on the program twin."""
    from p2s.optimizer.fit import fit_program

    object_dir = Path(object_dir)
    program = object_dir / "program.py"
    evidence = object_dir / "evidence"
    ledger: dict[str, Any] = {
        "object_id": object_dir.name,
        "round": int(round_index),
        "started_at": _dt.datetime.now().astimezone().isoformat(
            timespec="seconds"),
    }
    if not program.exists() or not evidence.is_dir():
        ledger.update({"skipped": True,
                       "reason": ("no_program" if not program.exists()
                                  else "no_evidence")})
        return ledger
    sha_before = program_sha256(object_dir)
    fit_path = object_dir / "fit.json"
    pre_copy = object_dir / "fit_pre_p16.json"
    if fit_path.exists() and not pre_copy.exists():
        pre_copy.write_bytes(fit_path.read_bytes())
    previous_fit = _read(fit_path)
    params_before = dict(previous_fit.get("parameters") or
                         _default_values(object_dir))
    if backend is None:
        try:
            from p2s.mcp_server.backend import RealBackend
            backend = RealBackend()
        except Exception:
            backend = None
    config_path = getattr(backend, "fit_config", "configs/optimizer.yaml")
    device = getattr(backend, "device", "cuda")
    # Start from the object's current fitted pose (base arm state); fall back
    # to the measured bbox placement when no pose exists yet.
    initial_pose = previous_fit.get("pose")
    if initial_pose is None:
        try:
            from p2s.mcp_server.backend import RealBackend
            initial_pose = RealBackend._initial_pose(object_dir)
        except Exception:
            initial_pose = None
    started = time.monotonic()
    try:
        fit_result = fit_program(
            program, evidence, object_dir / "fit.json",
            max_seconds=max_seconds, seed=0, config_path=config_path,
            device=device, initial_pose=initial_pose,
            pose_base_xy=(tuple(initial_pose["xyz"][:2])
                          if initial_pose else None),
            camera_correction=enable_camera,
            search_widening=enable_widening,
            hinge_admission=enable_hinge)
    except Exception as exc:
        ledger.update({
            "failed": True, "error": f"{type(exc).__name__}: {exc}",
            "duration_s": round(time.monotonic() - started, 3),
        })
        return ledger
    params_after = dict(fit_result.get("parameters") or {})
    ledger.update({
        "params_before": params_before,
        "params_after": params_after,
        "admitted": bool(fit_result.get("admitted")),
        "rejection_reasons": list(fit_result.get("rejection_reasons") or []),
        "duration_s": round(time.monotonic() - started, 3),
        "program_sha256_before": sha_before,
    })
    use_fitted = (fitted_facts_override_enabled()
                  if enable_fitted_facts is None else bool(enable_fitted_facts))
    if use_fitted:
        record = write_fitted_facts(
            object_dir, fit_result, round_index=round_index,
            previous_values=params_before)
        ledger["fitted_facts_written"] = True
        ledger["fitted_facts_entries"] = len(record.get("entries") or {})
        if apply_fitted_facts:
            build_ledger = apply_build_with_overrides(object_dir, enable=True)
            ledger["build"] = build_ledger
    else:
        ledger["fitted_facts_written"] = False
    sha_after = program_sha256(object_dir)
    ledger["program_sha256_unchanged"] = bool(sha_before == sha_after)
    if sha_before != sha_after:
        raise RuntimeError(
            f"program.py sha256 changed during harness refit of {object_dir}")
    return ledger


def harness_repair_round_refit(run_dir: str | Path,
                               plan: Mapping[str, Any],
                               round_index: int, *,
                               backend: Any = None,
                               max_seconds: float = 30.0,
                               objects: Sequence[str] | None = None,
                               enable_fitted_facts: bool | None = None,
                               enable_widening: bool | None = None,
                               enable_hinge: bool | None = None,
                               enable_camera: bool | None = None,
                               apply: bool = True) -> dict[str, Any]:
    """Harness refit before a repair round's sub-agents start (A.2.3)."""
    run_dir = Path(run_dir)
    wanted = set(str(oid) for oid in (objects or []))
    ledger: dict[str, Any] = {
        "stage": "phase16_p2_repair_round_harness_refit",
        "run_dir": str(run_dir),
        "round": int(round_index),
        "generated_at": _dt.datetime.now().astimezone().isoformat(
            timespec="seconds"),
        "objects": {},
        "model_calls": 0,
    }
    for entry in plan.get("objects") or []:
        oid = str(entry.get("object_id"))
        if wanted and oid not in wanted:
            continue
        object_dir = run_dir / "objects" / oid
        if not object_dir.is_dir():
            continue
        result = refit_measured_facts(
            object_dir, round_index=round_index, backend=backend,
            max_seconds=max_seconds,
            enable_fitted_facts=enable_fitted_facts,
            enable_widening=enable_widening,
            enable_hinge=enable_hinge,
            enable_camera=enable_camera,
            apply_fitted_facts=apply)
        if result.get("skipped"):
            continue
        print(f"[harness-refit] {run_dir.name}/{oid}: admitted="
              f"{result.get('admitted')} failed={result.get('failed')} "
              f"build={(result.get('build') or {}).get('reason')} "
              f"dur={result.get('duration_s')}", flush=True)
        ledger["objects"][oid] = result
    if apply:
        path = run_dir / "scene" / LEDGER_NAME
        existing = _read(path)
        rounds = dict(existing.get("rounds") or {})
        rounds[str(int(round_index))] = ledger
        _write(path, {
            "stage": "phase16_p2_repair_round_refit_ledger",
            "run_dir": str(run_dir),
            "rounds": rounds,
        })
    ledger["n_objects"] = len(ledger["objects"])
    return ledger
