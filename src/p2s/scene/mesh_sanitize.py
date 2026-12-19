"""Phase 7 P5 fix: deterministic sanitisation of degenerate delivered meshes.

A real-photo object author may export a visual mesh with negligible surface
area (e.g. a capped tube collapsing to zero-area triangles).  MuJoCo refuses
to compile the scene ("mesh surface area is too small: ...") so no scan or
interaction test can run.  Removing the offending mesh asset and the visual
geoms that reference it leaves the collision geometry/body intact, letting
the scene compile and score deterministically (no model calls, no geometry
invention).  The removed entries are returned and recorded in the repair
ledger / scene report.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

_ERROR_RE = re.compile(r"mesh surface area is too small:\s*([^\s]+)")
_DEGENERATE_RE = re.compile(
    r"(mesh surface area is too small|degenerate mesh|mesh is degenerate)",
    re.IGNORECASE)


def is_mesh_surface_error(exc: BaseException) -> bool:
    return bool(_DEGENERATE_RE.search(str(exc)))


def sanitize_invalid_meshes(xml_path: str | Path, *,
                            max_rounds: int = 32) -> list[dict[str, Any]]:
    """Remove meshes/geoms MuJoCo rejects for degenerate surface area."""
    import mujoco

    xml_path = Path(xml_path)
    removed: list[dict[str, Any]] = []
    for _ in range(max_rounds):
        try:
            mujoco.MjModel.from_xml_path(str(xml_path))
            return removed
        except ValueError as exc:
            if not is_mesh_surface_error(exc):
                raise
            match = _ERROR_RE.search(str(exc))
            if match is None:
                # Symmetric fallback: find a mesh asset name mentioned.
                text = str(exc)
                match = re.search(r"([A-Za-z0-9_.\-]+\.obj|[A-Za-z0-9_\-]+",
                                  text.split(":")[-1])
            if match is None:
                raise
            name = match.group(1)
            tree = ET.parse(str(xml_path))
            root = tree.getroot()
            asset = root.find("asset")
            geoms_removed = []
            if asset is not None:
                for node in list(asset):
                    if node.tag == "mesh" and node.get("name") == name:
                        asset.remove(node)
            worldbody = root.find("worldbody")
            if worldbody is not None:
                for body in worldbody.iter("body"):
                    for geom in list(body):
                        if geom.tag == "geom" and geom.get("mesh") == name:
                            body.remove(geom)
                            geoms_removed.append({
                                "body": body.get("name"),
                                "geom": geom.get("name")})
            if not geoms_removed and asset is not None:
                # Nothing referenced it; still rewrite without the mesh asset.
                pass
            ET.indent(root, space="  ")
            tree.write(str(xml_path), encoding="utf-8", xml_declaration=False)
            removed.append({"mesh": name, "geoms_removed": geoms_removed,
                            "error": str(exc).splitlines()[0][:200]})
    raise ValueError(f"could not sanitize invalid meshes in {xml_path}: "
                     f"{removed}")
