"""Phase 6 P2: crash-safe real-photo scene scoring and recovery.

A real-photo scene worker can crash inside native code (libc++abi / EGL /
torch teardown) *after* it has integrated ``scene/scene.xml``.  The parent
runner therefore never scores only inside the child: if the child returns a
non-zero code or a signal, it recovers from the completed scene artifacts:

* counts exported objects / plan size from the run directory;
* loads or recomputes the scene scan from ``scene/scene.xml``;
* runs the interaction test on the completed XML;
* counts receipts from ``traces/tool_receipts.jsonl``;
* writes ``real_summary.json`` with ``recovered_from_scene_xml=true``.

No partial data is discarded; the crash reason (signal/exit code) is recorded.
"""

from __future__ import annotations

import importlib.util
import json
import signal
from pathlib import Path
from typing import Any, Callable, Mapping

ROOT = Path(__file__).resolve().parents[3]


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _interaction_module():
    path = ROOT / "tools" / "phase3_interaction_test.py"
    spec = importlib.util.spec_from_file_location("interaction", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def receipt_counts(run_dir: Path) -> dict[str, Any]:
    path = run_dir / "traces" / "tool_receipts.jsonl"
    counts: dict[str, int] = {}
    total = 0
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except ValueError:
                continue
            total += 1
            role = str(record.get("role"))
            counts[role] = counts.get(role, 0) + 1
    return {"total": total, "by_role": counts,
            "path": str(path) if path.exists() else None}


def _scene_scan_from_xml(xml: Path, plan: Mapping[str, Any]) -> dict[str, Any] | None:
    try:
        from p2s.scene.assembly import (_fixture_exemptions,
                                        _load_contact_declarations)
        from p2s.scene.scan import scene_scan

        free = {str(entry["object_id"]) for entry in plan.get("objects") or []
                if entry.get("free")}
        included = []
        objects_dir = xml.parent.parent / "objects"
        if objects_dir.is_dir():
            included = sorted(
                p.name for p in objects_dir.iterdir()
                if (p / "object.xml").exists())
        exempt = _fixture_exemptions(included, free)
        declared = _fixture_exemptions(
            included, free,
            declared=_load_contact_declarations(xml.parent.parent))
        return scene_scan(str(xml), gates=None, exempt_objects=exempt,
                          free_objects=free,
                          declared_exempt_objects=declared)
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}


def score_scene_artifacts(scene: str, run_dir: str | Path,
                          scene_input_dir: str | Path,
                          truth_path: str | Path | None = None, *,
                          child_returncode: int | None = None,
                          child_note: str | None = None,
                          recovery_reason: str | None = None
                          ) -> dict[str, Any]:
    """Score a scene from its completed ``scene.xml`` / run artifacts."""
    run_dir = Path(run_dir)
    scene_input_dir = Path(scene_input_dir)
    plan = _read_json(run_dir / "scene" / "plan.json") or {}
    planned = [str(entry["object_id"]) for entry in plan.get("objects") or []]
    free_names = [str(entry["object_id"]) for entry in plan.get("objects") or []
                  if entry.get("free")]
    xml = run_dir / "scene" / "scene.xml"
    sanitized_meshes: list[dict[str, Any]] = []
    if xml.exists():
        try:
            from p2s.scene.mesh_sanitize import sanitize_invalid_meshes

            sanitized_meshes = sanitize_invalid_meshes(xml)
        except Exception:
            sanitized_meshes = []
    repair_ledger: dict[str, Any] | None = _read_json(
        run_dir / "repair_ledger.json")
    if xml.exists() and repair_ledger is None:
        # Phase 7 P3: the worker may crash natively before running the scene
        # governance; apply the deterministic repair on the recovered XML so
        # every scored scene goes through the same dedupe / penetration stage.
        try:
            from p2s.scene.penetration_repair import (load_config as _repair_cfg,
                                                      repair_scene as _repair)

            _repair(run_dir, _repair_cfg(), apply=True,
                    free_objects=set(free_names))
        except Exception as exc:
            repair_ledger = {"error": f"{type(exc).__name__}: {exc}"}
        else:
            repair_ledger = _read_json(run_dir / "repair_ledger.json")
    if repair_ledger is None:
        repair_ledger = {}
    exported = []
    for object_id in planned:
        object_dir = run_dir / "objects" / object_id
        if (object_dir / "object.xml").exists() or (
                object_dir / "score_build" / "object.xml").exists():
            exported.append(object_id)
    existing_report = _read_json(run_dir / "scene" / "scene_report.json") or {}
    scan = (existing_report.get("scan") if existing_report else None)
    recovered = False
    if xml.exists() and not scan:
        scan = _scene_scan_from_xml(xml, plan)
        recovered = True
    elif xml.exists() and recovery_reason:
        recovered = True
    scan = scan or {}
    interaction: dict[str, Any]
    if xml.exists():
        try:
            interaction = _interaction_module().run(
                str(xml), free_objects=set(free_names), anchored=False)
        except Exception as exc:
            interaction = {"ok": False,
                           "failures": [{"error": f"{type(exc).__name__}: {exc}"}]}
    else:
        interaction = {"ok": False, "failures": [{"error": "no scene.xml"}]}
    interaction_path = run_dir / "scene" / "interaction_report.json"
    if xml.exists():
        _write_json(interaction_path, interaction)
    if xml.exists() and not existing_report:
        _write_json(run_dir / "scene" / "scene_report.json", {
            "recovered": True, "scan": scan,
            "passed": bool(scan.get("passed", False)),
            "n_objects": len(exported),
        })
    truth = _read_json(Path(truth_path)) if truth_path else None
    truth = truth or _read_json(scene_input_dir.parent / f"{scene}_gt" / "truth.json") or {}
    planned_count = len(planned)
    executable_rate = (len(exported) / planned_count) if planned_count else 0.0
    ppen = scan.get("ppen_percent")
    max_pen = scan.get("max_penetration_m")
    checked = scan.get("checked_pairs")
    from p2s.metrics.c5 import c5_from_scan

    c5_ok = c5_from_scan(scan, interaction)
    receipts = receipt_counts(run_dir)
    result = {
        "scene_id": scene,
        "run_dir": str(run_dir),
        "gt_objects": len(truth.get("objects") or []),
        "gt_object_names": [item.get("name") for item in truth.get("objects") or []],
        "planned_objects": planned,
        "planned_count": planned_count,
        "exported_objects": exported,
        "executable_rate": executable_rate,
        "total_calls": receipts["total"] if receipts["total"] else None,
        "coordinator_calls": receipts["by_role"].get("coordinator"),
        "author_calls": [
            receipts["by_role"].get("object_author")] if receipts["by_role"].get(
                "object_author") is not None else [],
        "rounds": None,
        "scene_passed": bool(scan.get("passed", False)),
        "ppen_percent": ppen,
        "max_penetration_m": max_pen,
        "checked_pairs": checked,
        "exempt_pairs": scan.get("exempt_pairs"),
        "n_scene_objects": len(exported),
        "interaction_ok": interaction.get("ok"),
        "interaction": {
            "joints_checked": interaction.get("joints_checked"),
            "free_bodies_pushed": interaction.get("free_bodies_pushed"),
            "failures": interaction.get("failures"),
        },
        "c5_ok": c5_ok,
        "time": None,
        "receipt_count": receipts["total"],
        "recovered_from_scene_xml": bool(recovered),
        "child_returncode": child_returncode,
        "recovery_reason": recovery_reason or child_note,
        "repair": {
            "error": repair_ledger.get("error"),
            "duplicate_actions": len((repair_ledger.get("duplicates") or {}).get("actions") or []),
            "penetration_adjustments": len((repair_ledger.get("repair") or {}).get(
                "adjustments") or []) if isinstance(repair_ledger.get("repair"), dict) else 0,
            "untrusted_objects": ((repair_ledger.get("repair") or {}).get(
                "untrusted_objects") or []) if isinstance(repair_ledger.get("repair"), dict) else [],
            "issues": (((repair_ledger.get("duplicates") or {}).get("issues") or [])
                       if isinstance(repair_ledger.get("duplicates"), dict) else [])
                      + (((repair_ledger.get("repair") or {}).get("issues") or [])
                         if isinstance(repair_ledger.get("repair"), dict) else []),
            "applied_on_recovery": bool(xml.exists() and repair_ledger),
        },
        "sanitized_meshes": sanitized_meshes,
    }
    if not xml.exists():
        result["error"] = "no scene.xml"
    _write_json(run_dir / "real_summary.json", result)
    return result


def describe_returncode(returncode: int | None) -> str:
    if returncode is None:
        return "unknown"
    if returncode < 0:
        sig = -returncode
        try:
            name = signal.Signals(sig).name
        except ValueError:
            name = f"signal {sig}"
        return f"killed by {name} ({sig})"
    return f"exit {returncode}"


def scene_depth_entry(scene_input: str | Path, cameras=None, depths=None
                      ) -> dict[str, Any]:
    """Phase 7 P2: real-domain depth entry with the absolute scale anchor.

    Sensor-depth alignment is preferred (robust median ratio to the metric
    BOP sensor depth); without sensor depth the table-plane + fixture-prior
    fallback is applied.  Returns ``{"depths": ..., "method": ..., ...}``.
    """
    from p2s.perception.scale_anchor import anchored_depth_maps

    return anchored_depth_maps(scene_input, cameras=cameras, depths=depths)


def run_scene_with_recovery(scene: str, run_dir: str | Path,
                            scene_input_dir: str | Path,
                            truth_path: str | Path | None,
                            worker: Callable[[], int | None], *,
                            child_note: str | None = None) -> dict[str, Any]:
    """Run a scene worker; recover scoring from scene.xml on crash.

    ``worker`` returns the child return code (or raises).  A normal result
    requires the worker to have written ``real_summary.json``; any non-zero
    code / exception falls back to ``score_scene_artifacts`` when scene.xml
    exists.
    """
    run_dir = Path(run_dir)
    returncode: int | None = None
    reason = child_note
    error: str | None = None
    try:
        returncode = worker()
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
        returncode = None
    summary_path = run_dir / "real_summary.json"
    if (returncode in (0, None) and error is None
            and summary_path.exists() and (run_dir / "scene" / "scene.xml").exists()):
        summary = _read_json(summary_path)
        if summary is not None:
            return summary
    if (run_dir / "scene" / "scene.xml").exists():
        reason = reason or (
            f"worker {describe_returncode(returncode)}"
            + (f": {error}" if error else "")
            + "; scoring recovered from completed scene.xml")
        return score_scene_artifacts(
            scene, run_dir, scene_input_dir, truth_path,
            child_returncode=returncode, child_note=child_note,
            recovery_reason=reason)
    result = {
        "scene_id": scene, "run_dir": str(run_dir),
        "error": error or f"worker {describe_returncode(returncode)}; no scene.xml",
        "child_returncode": returncode, "receipt_count": receipt_counts(run_dir)["total"],
        "c5_ok": False, "executable_rate": 0.0}
    _write_json(summary_path, result)
    return result
