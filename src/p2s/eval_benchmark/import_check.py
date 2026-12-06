"""Verify ten reference imports against articulation.json (T3 step 5)."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from p2s.data.neoworld_import import import_asset, parse_urdf


def _close(a: float, b: float, tol: float = 1e-6) -> bool:
    return abs(float(a) - float(b)) <= tol


def _norm(vector) -> tuple[float, ...]:
    length = sum(float(v) ** 2 for v in vector) ** 0.5
    if length == 0:
        return tuple(float(v) for v in vector)
    return tuple(float(v) / length for v in vector)


def check_assets(asset_dirs: list[Path]) -> dict[str, Any]:
    rows = []
    with tempfile.TemporaryDirectory(prefix="p2s-import-check-") as tmp:
        for asset_dir in asset_dirs:
            print(f"[import-check] {asset_dir.name}", flush=True)
            run = Path(tmp) / asset_dir.name
            spec = import_asset(asset_dir, run)
            articulation = json.loads(
                (asset_dir / "articulation.json").read_text(encoding="utf-8"))
            urdf = parse_urdf(asset_dir / "object.urdf")
            art_joints = {j.get("name"): j for j in articulation.get("joints", [])}
            urdf_joint_names = {j["name"] for j in urdf["joints"]}
            mismatches = []
            unannotated = sorted(set(j.name for j in spec.joints) - set(art_joints))
            if len(spec.links) != len(urdf["links"]):
                mismatches.append(f"link count {len(spec.links)} != URDF "
                                  f"{len(urdf['links'])}")
            if len(spec.joints) != len(urdf["joints"]):
                mismatches.append(f"joint count {len(spec.joints)} != URDF "
                                  f"{len(urdf['joints'])}")
            missing_urdf = sorted(urdf_joint_names - {j.name for j in spec.joints})
            if missing_urdf:
                mismatches.append(f"URDF joints missing from spec: {missing_urdf}")
            for joint in spec.joints:
                art = art_joints.get(joint.name)
                if art is None:
                    # URDF-only kinematic helper links are not annotated; the
                    # URDF is the structural source of truth.
                    continue
                art_type = str(art.get("joint_type") or "")
                if art_type and art_type != joint.type:
                    mismatches.append(f"{joint.name}: type {joint.type} != {art_type}")
                if art.get("axis_xyz") is not None:
                    if _norm(art["axis_xyz"]) != _norm(joint.axis):
                        mismatches.append(f"{joint.name}: axis {joint.axis} != "
                                          f"{art['axis_xyz']}")
                if art.get("q0") is not None and not _close(joint.q0, art["q0"]):
                    mismatches.append(f"{joint.name}: q0 {joint.q0} != {art['q0']}")
                art_limits = art.get("limits")
                if art_limits is not None and joint.limits is not None:
                    if not (_close(joint.limits[0], art_limits[0])
                            and _close(joint.limits[1], art_limits[1])):
                        mismatches.append(f"{joint.name}: limits {joint.limits} != "
                                          f"{art_limits}")
            rows.append({"object_id": spec.asset_id, "links": len(spec.links),
                         "joints": len(spec.joints), "mismatches": mismatches,
                         "unannotated_joints": unannotated})
    return {"assets": len(rows), "rows": rows,
            "ok": all(not row["mismatches"] for row in rows)}


def write_markdown(path: str | Path, result: dict[str, Any]) -> Path:
    lines = ["# T3 导入器核对（参考资产）", "",
             f"核对 {result['assets']} 个资产的 Link 数、关节类型、轴、限位与 q0；"
             f"结论：**{'通过' if result['ok'] else '存在差异'}**。", "",
             "| 资产 | Link | 关节 | 差异 |", "| :--- | ---: | ---: | :--- |"]
    for row in result["rows"]:
        diffs = "; ".join(row["mismatches"]) if row["mismatches"] else "—"
        lines.append(f"| {row['object_id']} | {row['links']} | {row['joints']} | {diffs} |")
    unannotated = {row["object_id"]: row["unannotated_joints"] for row in result["rows"]
                   if row.get("unannotated_joints")}
    if unannotated:
        lines += ["", "URDF 中仅有、articulation.json 未标注的关节（URDF 为结构真值，不计为差异）：", ""]
        for oid, names in unannotated.items():
            lines.append(f"- {oid}: {', '.join(names)}")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
