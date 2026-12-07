"""`p2s export` orchestration: repair -> colliders -> MJCF/URDF -> checks (T5-T7)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import trimesh

from p2s.dsl.spec import AssetSpec
from p2s.physics_export import colliders as col
from p2s.physics_export import massprops as mp
from p2s.physics_export import mesh_integrity as mi
from p2s.physics_export import gates as gates_mod
from p2s.physics_export import mjcf_export, priors as priors_mod, urdf_export


class ExportError(RuntimeError):
    pass


@dataclass
class ExportResult:
    asset_id: str
    findings: list[dict[str, Any]] = field(default_factory=list)
    checks: dict[str, Any] = field(default_factory=dict)
    files: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"asset_id": self.asset_id, "findings": self.findings,
                "checks": self.checks, "files": self.files}


# --------------------------------------------------------------------------
# visual mesh assembly
# --------------------------------------------------------------------------

def _link_mesh(spec: AssetSpec, link_name: str, run_dir: Path) -> tuple[trimesh.Trimesh, Path]:
    link = spec.link_by_name(link_name)
    combined = run_dir / "meshes" / "visual" / f"{link.name}.obj"
    # Blender (DSL) and the importer both write <link>.obj; prefer it.  Only
    # multi-visual imports lack it and need their individual files combined.
    if combined.exists():
        return mi.load_mesh(combined), combined
    mesh_paths = []
    for solid in link.solids:
        if solid.primitive == "mesh_file":
            path = Path(solid.params["path"])
            mesh_paths.append(path if path.is_absolute() else run_dir / path)
    if not mesh_paths:
        raise ExportError(f"link {link_name!r}: no mesh and {combined} missing")

    existing = [p for p in mesh_paths if p.exists()]
    if not existing:
        raise ExportError(f"link {link_name!r}: visual meshes missing: {mesh_paths}")
    if len(existing) == 1 and existing[0].resolve() == combined.resolve():
        return mi.load_mesh(existing[0]), combined
    parts = [mi.load_mesh(p) for p in existing]
    mesh = trimesh.util.concatenate(parts) if len(parts) > 1 else parts[0]
    combined.parent.mkdir(parents=True, exist_ok=True)
    mesh.export(combined)
    return mesh, combined


def _check_imported_colliders(spec: AssetSpec, run_dir: Path) -> None:
    for link in spec.links:
        for solid in link.collision_override or []:
            if solid.primitive != "mesh_file":
                continue
            path = Path(solid.params["path"])
            if not path.is_absolute():
                path = run_dir / path
            if not path.exists():
                raise ExportError(f"imported collision mesh missing: {path}")


# --------------------------------------------------------------------------
# inertia sanitising (keeps the model loadable while reporting the finding)
# --------------------------------------------------------------------------

def _sanitize_inertia(props: mp.MassProps,
                      aabb: tuple[np.ndarray, np.ndarray] | None,
                      link_name: str) -> tuple[mp.MassProps, list[dict[str, Any]]]:
    findings: list[dict[str, Any]] = []
    check = mp.check_inertia(props, aabb)
    if props.mass <= 0:
        findings.append({"category": "inertia_consistency_failed", "link": link_name,
                         "issues": ["mass_not_positive"], "mass": props.mass})
        props = mp.MassProps(1e-3, props.com, np.eye(3) * 1e-9,
                             props.source + "_sanitized", props.collider_aabb)
        return props, findings
    if not check["ok"]:
        findings.append({"category": "inertia_consistency_failed", "link": link_name,
                         "issues": check["issues"],
                         "principal_moments": check["principal_moments"],
                         "source": props.source})
        magnitude = max(1e-9, 0.01 * props.mass)
        props = mp.MassProps(props.mass, props.com,
                             np.eye(3) * magnitude, props.source + "_sanitized",
                             props.collider_aabb)
    return props, findings


# --------------------------------------------------------------------------
# export
# --------------------------------------------------------------------------

def export_asset(run_dir: str | Path, anchored: bool = False, repair: bool = True,
                 priors_path: str | Path | None = None,
                 workers: int | None = None,
                 regenerate_colliders: bool = False) -> ExportResult:
    run_dir = Path(run_dir)
    spec_path = run_dir / "spec.json"
    if not spec_path.exists():
        raise ExportError(f"{spec_path} missing; run build/import-neoworld first")
    spec = AssetSpec.from_json(spec_path)
    priors = priors_mod.load_priors(priors_path)
    gates = gates_mod.load_gates()
    result = ExportResult(spec.asset_id)

    # 1. visual meshes: repair per link (never across links)
    meshes: dict[str, trimesh.Trimesh] = {}
    for link in spec.links:
        mesh, path = _link_mesh(spec, link.name, run_dir)
        if path.stat().st_size > 20_000_000:
            # Multi-million-triangle dataset scans: welding/repair would take
            # minutes per link.  Keep the original visual mesh (it is not used
            # for contacts) and mark the skipped repair for the report.
            result.findings.append({"category": "geometry_changed", "link": link.name,
                                    "notes": ["repair skipped: visual mesh > 20 MB"]})
            result.checks.setdefault("closure", {})[link.name] = {
                "skipped": "mesh > 20 MB", "geometry_changed": False}
            meshes[link.name] = mesh
            continue
        report_before = mi.inspect(mesh)
        if repair:
            mesh, log = mi.repair(mesh)
            repaired_report = mi.inspect(mesh)
            mesh.export(path)
            if not log.closed or not repaired_report.closed:
                result.findings.append({"category": "closure_check_failed",
                                        "link": link.name,
                                        "report": repaired_report.to_dict()})
            if log.geometry_changed:
                result.findings.append({"category": "geometry_changed",
                                        "link": link.name,
                                        "notes": log.notes,
                                        "steps": log.steps})
            result.checks.setdefault("closure", {})[link.name] = {
                "before": report_before.to_dict(),
                "after": repaired_report.to_dict(),
                "geometry_changed": log.geometry_changed,
            }
        else:
            if not report_before.closed:
                result.findings.append({"category": "closure_check_failed",
                                        "link": link.name,
                                        "report": report_before.to_dict(),
                                        "repair": "disabled"})
            result.checks.setdefault("closure", {})[link.name] = {
                "before": report_before.to_dict(), "after": None,
                "geometry_changed": False,
            }
        meshes[link.name] = mesh

    # 2. colliders
    if not regenerate_colliders:
        _check_imported_colliders(spec, run_dir)
    decomposition = priors.get("decomposition", {})
    params = {"threshold": decomposition.get("threshold", 0.03),
              "max_convex_hull": int(decomposition.get("max_convex_hull", 20)),
              "max_ch_vertex": int(decomposition.get("max_ch_vertex", 64))}
    colliders, findings = col.build_colliders(
        spec, meshes, params=params, workers=workers,
        regenerate_imported=regenerate_colliders)
    result.findings.extend(findings)
    col.write_colliders(colliders, run_dir)

    # 3. mass properties + inertia findings
    massprops: dict[str, mp.MassProps] = {}
    for link in spec.links:
        override = (spec.physics_override or {}).get("links", {}).get(link.name)
        props = mp.props_from_override(override)
        aabb = mp.collider_aabb(colliders.get(link.name, []), run_dir)
        if props is None:
            density, _source = priors_mod.density_for(priors, link.material)
            props = mp.compute_mass_props(colliders.get(link.name, []), density, run_dir)
        props.collider_aabb = aabb
        props, inertia_findings = _sanitize_inertia(props, aabb, link.name)
        result.findings.extend(inertia_findings)
        if props.mass <= 0:
            raise ExportError(f"link {link.name!r}: no usable mass (no colliders?)")
        massprops[link.name] = props

    # 4. write MJCF / URDF / physics.json
    excludes = mjcf_export.collect_excludes(spec)
    object_xml = mjcf_export.write_mjcf(
        spec, run_dir, colliders, massprops, priors, anchored=anchored,
        floor_friction=float(gates.get("floor_friction", 0.6)))
    scene_xml = run_dir / "scene.xml"
    urdf = urdf_export.write_urdf(spec, run_dir, colliders, massprops)
    physics_json = mjcf_export.write_physics_json(spec, run_dir, colliders, massprops,
                                                  priors, excludes)
    result.files = [object_xml.name, scene_xml.name, urdf.name, physics_json.name]

    # 5. load checks (completion criterion)
    import mujoco
    try:
        mujoco.MjModel.from_xml_path(str(scene_xml))
    except Exception as exc:
        raise ExportError(f"scene.xml does not load in MuJoCo: {exc}") from exc
    try:
        mujoco.MjModel.from_xml_path(str(urdf))
    except Exception as exc:
        raise ExportError(f"object.urdf does not load in MuJoCo: {exc}") from exc
    result.checks["loads_in_mujoco"] = True

    # 6. FK consistency between the written MJCF and URDF
    fk = urdf_export.compare_fk(object_xml, urdf, spec)
    result.checks["fk"] = fk
    if not fk["ok"]:
        result.findings.append({"category": "fk_mismatch",
                                **{k: v for k, v in fk.items() if k != "failures"},
                                "failures": fk["failures"]})

    findings_path = run_dir / "export_findings.json"
    payload = result.to_dict()
    payload["anchored"] = anchored
    payload["repair"] = repair
    findings_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                             encoding="utf-8")
    result.files.append(findings_path.name)
    return result
