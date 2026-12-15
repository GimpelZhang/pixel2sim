"""Phase 4 metrics: Closed% from exported link meshes (P5, reuses Phase 1)."""

from __future__ import annotations

from pathlib import Path
from typing import Any


def mesh_closure(object_dir: str | Path) -> dict[str, Any]:
    """Closed fraction over the visual link meshes of an exported object."""
    from p2s.physics_export.mesh_integrity import inspect_file

    object_dir = Path(object_dir)
    mesh_dir = object_dir / "meshes" / "visual"
    meshes = sorted(mesh_dir.glob("*.obj")) if mesh_dir.is_dir() else []
    closed = 0
    skipped = 0
    links = {}
    for path in meshes:
        if path.stat().st_size > 20_000_000:
            skipped += 1
            links[path.stem] = {"closed": None, "skipped": "mesh > 20 MB"}
            continue
        report = inspect_file(path)
        links[path.stem] = {"closed": bool(report.closed),
                            "boundary_edges": report.boundary_edges}
        if report.closed:
            closed += 1
    total = len(meshes) - skipped
    return {"closed": closed, "total": total, "links": links,
            "closed_percent": (100.0 * closed / total) if total else None,
            "skipped": skipped}
