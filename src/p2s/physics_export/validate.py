"""`p2s validate`: run every gate and write report.json / report.md (T9)."""

from __future__ import annotations

import datetime as _dt
import json
import time
from pathlib import Path
from typing import Any

import numpy as np
import trimesh

from p2s.dsl.spec import AssetSpec, Pose
from p2s.physics_export import colliders as col
from p2s.physics_export import gates as gates_mod
from p2s.physics_export import joint_sweep, massprops as mp, mesh_integrity as mi
from p2s.physics_export import steady_state, urdf_export

FAIL_CATEGORIES = {
    "rest_overlap", "collision", "combined_collision", "closure_gap",
    "travel_leaves_parent", "closure_check_failed", "inertia_consistency_failed",
    "fk_mismatch", "steady_state_failed",
}
REPORT_ONLY = {"decomposition_poor", "geometry_changed",
               "closure_check_skipped", "steady_state_motion",
               "collider_fallback"}


class ValidationError(RuntimeError):
    pass


def _colliders_from_physics(physics: dict[str, Any], run_dir: Path):
    out = {}
    for link_name, data in (physics.get("links") or {}).items():
        items = []
        for entry in data.get("colliders") or []:
            pose_data = entry.get("pose") or {}
            pose = Pose(tuple(pose_data.get("xyz", (0, 0, 0))),
                        tuple(pose_data.get("rpy", (0, 0, 0))))
            ctype = entry.get("type")
            if ctype == "mesh":
                path = entry.get("path") or ""
                mesh = None
                candidate = Path(path)
                if not candidate.is_absolute():
                    candidate = run_dir / candidate
                if candidate.exists():
                    mesh = mi.load_mesh(candidate)
                items.append(col.Collider("mesh", {}, pose, path=path, mesh=mesh))
            else:
                items.append(col.Collider(ctype, dict(entry.get("params") or {}), pose))
        out[link_name] = items
    return out


def _inertia_checks(physics: dict[str, Any], run_dir: Path) -> dict[str, Any]:
    colliders = _colliders_from_physics(physics, run_dir)
    out = {}
    for link_name, data in (physics.get("links") or {}).items():
        inertia = data.get("inertia") or {}
        tensor = np.array([
            [inertia.get("ixx", 0.0), inertia.get("ixy", 0.0), inertia.get("ixz", 0.0)],
            [inertia.get("ixy", 0.0), inertia.get("iyy", 0.0), inertia.get("iyz", 0.0)],
            [inertia.get("ixz", 0.0), inertia.get("iyz", 0.0), inertia.get("izz", 0.0)],
        ], dtype=float)
        props = mp.MassProps(float(data.get("mass", 0.0)),
                             np.asarray(data.get("center_of_mass", (0, 0, 0)), dtype=float),
                             tensor, "physics_json")
        aabb = mp.collider_aabb(colliders.get(link_name, []), run_dir)
        out[link_name] = mp.check_inertia(props, aabb)
    return out


def _export_findings(run_dir: Path) -> list[dict[str, Any]]:
    path = run_dir / "export_findings.json"
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return []
    keep = {"decomposition_poor", "geometry_changed", "inertia_consistency_failed",
            "collider_fallback"}
    return [f for f in payload.get("findings", []) if f.get("category") in keep]


def _write_markdown(path: Path, report: dict[str, Any]) -> None:
    lines = [f"# Validation report: {report['asset_id']}", "",
             f"- passed: **{report['passed']}**",
             f"- findings: {len(report['findings'])}",
             f"- duration: {report['duration_s']} s", "",
             "## Findings", "",
             "| category | detail |", "| :--- | :--- |"]
    for finding in report["findings"]:
        detail = {k: v for k, v in finding.items() if k != "category"}
        lines.append(f"| {finding['category']} | `{json.dumps(detail, ensure_ascii=False)[:300]}` |")
    lines += ["", "## Thresholds", "",
              "| gate | value |", "| :--- | ---: |"]
    for key, value in sorted(report["thresholds"].items()):
        lines.append(f"| {key} | {value} |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def validate_asset(run_dir: str | Path, gates_path: str | Path | None = None,
                   expect_path: str | Path | None = None,
                   report_path: str | Path | None = None,
                   markdown_path: str | Path | None = None) -> dict[str, Any]:
    run_dir = Path(run_dir)
    started = time.monotonic()
    spec_path = run_dir / "spec.json"
    if not spec_path.exists():
        raise ValidationError(f"{spec_path} missing")
    spec = AssetSpec.from_json(spec_path)
    gates = gates_mod.load_gates(gates_path)
    findings: list[dict[str, Any]] = []

    # 1. closure of every exported link mesh
    closure_checks: dict[str, Any] = {}
    for link in spec.links:
        mesh_path = run_dir / "meshes" / "visual" / f"{link.name}.obj"
        if not mesh_path.exists():
            findings.append({"category": "closure_check_failed", "link": link.name,
                             "reason": "mesh file missing"})
            closure_checks[link.name] = {"closed": False, "reason": "missing"}
            continue
        if mesh_path.stat().st_size > 20_000_000:
            findings.append({"category": "closure_check_skipped", "link": link.name,
                             "reason": "visual mesh > 20 MB (repair skipped at export)"})
            closure_checks[link.name] = {"skipped": "mesh > 20 MB"}
            continue
        report = mi.inspect_file(mesh_path)
        closure_checks[link.name] = report.to_dict()
        if not report.closed:
            findings.append({"category": "closure_check_failed", "link": link.name,
                             "report": report.to_dict()})

    findings.extend(_export_findings(run_dir))

    # 2. inertia consistency from physics.json
    physics = json.loads((run_dir / "physics.json").read_text(encoding="utf-8"))
    inertia = _inertia_checks(physics, run_dir)
    for link_name, check in inertia.items():
        if not check["ok"]:
            findings.append({"category": "inertia_consistency_failed",
                             "link": link_name, **check})

    # 3. FK consistency between the written MJCF and URDF
    object_xml = run_dir / "object.xml"
    urdf_path = run_dir / "object.urdf"
    scene_xml = run_dir / "scene.xml"
    for required in (object_xml, urdf_path, scene_xml):
        if not required.exists():
            raise ValidationError(f"{required} missing; run `p2s export` first")
    fk = urdf_export.compare_fk(object_xml, urdf_path, spec)
    if not fk["ok"]:
        findings.append({"category": "fk_mismatch", **fk})

    # 4. joint full-travel sweep
    sweep_findings, sweep_stats = joint_sweep.sweep(object_xml, spec, gates=gates)
    findings.extend(sweep_findings)

    # 5. steady state in the scene
    import mujoco
    model = mujoco.MjModel.from_xml_path(str(object_xml))
    anchored = not any(int(model.jnt_type[j]) == int(mujoco.mjtJoint.mjJNT_FREE)
                       for j in range(model.njnt))
    reference = spec.source.get("kind") == "neoworld"
    anchored_hint = bool(spec.source.get("anchored_hint")) if reference else False
    steady = steady_state.check_steady(scene_xml, gates=gates,
                                       anchored=anchored or anchored_hint)
    if not steady["ok"]:
        kinds = {str(f.get("check")) for f in steady["failures"]}
        internal = kinds & {"joint_drift", "warning", "nan"}
        if reference and not internal and kinds <= {"drift", "speed"}:
            # Whole-object rolling/tipping on a free base: report only, per
            # the CP2 decision.  Internal joint instability still fails.
            findings.append({"category": "steady_state_motion",
                             "failures": steady["failures"],
                             "checks": steady["checks"],
                             "note": "free-body motion on a reference asset"})
        else:
            findings.append({"category": "steady_state_failed",
                             "failures": steady["failures"],
                             "checks": steady["checks"]})

    findings.sort(key=lambda f: json.dumps(f, sort_keys=True, ensure_ascii=False))
    passed = not any(f.get("category") in FAIL_CATEGORIES for f in findings)
    report: dict[str, Any] = {
        "asset_id": spec.asset_id,
        "timestamp": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "duration_s": round(time.monotonic() - started, 3),
        "findings": findings,
        "checks": {
            "closure": closure_checks,
            "inertia": inertia,
            "fk": fk,
            "sweep": sweep_stats,
            "steady": steady["checks"],
            "anchored": anchored or anchored_hint,
            "anchored_hint": anchored_hint,
        },
        "thresholds": {k: gates[k] for k in sorted(gates)},
        "passed": passed,
    }
    if expect_path:
        import yaml
        expect = yaml.safe_load(Path(expect_path).read_text(encoding="utf-8")) or {}
        expected = list(expect.get("expect_fail") or [])
        present = {f.get("category") for f in findings}
        report["expect"] = {"expect_fail": expected,
                            "missing": [c for c in expected if c not in present],
                            "met": all(c in present for c in expected)}
    out_path = Path(report_path) if report_path is not None else run_dir / "report.json"
    md_path = Path(markdown_path) if markdown_path is not None else out_path.with_suffix(".md")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8")
    _write_markdown(md_path, report)
    return report
