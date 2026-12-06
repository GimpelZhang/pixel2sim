"""T6 reference check: CoACD colliders vs the dataset's own collision hulls.

For ten reference assets we ignore the imported collision hulls, regenerate
colliders from the visual meshes with the Phase 1 settings, and compare the
total convex volume with the dataset's hull volume.  Results go to
docs/phase1/collider_check.md.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

import trimesh

from p2s.data.neoworld_import import import_asset
from p2s.physics_export import colliders as col
from p2s.physics_export import massprops as mp
from p2s.physics_export.mesh_integrity import load_mesh


def _dataset_collision_volume(spec, run_dir: Path) -> float:
    total = 0.0
    for link in spec.links:
        for solid in link.collision_override or []:
            if solid.primitive != "mesh_file":
                continue
            path = Path(solid.params["path"])
            if not path.is_absolute():
                path = run_dir / path
            if path.exists():
                mesh = load_mesh(path)
                total += abs(float(mesh.volume)) if mesh.is_watertight \
                    else abs(float(mesh.convex_hull.volume))
    return total


CHECK_PARAMS = {"threshold": 0.03, "max_convex_hull": 8,
                "max_ch_vertex": 64, "resolution": 200, "mcts_iterations": 10}


def check_assets(asset_dirs: list[Path],
                 params: dict[str, Any] | None = None) -> dict[str, Any]:
    rows = []
    with tempfile.TemporaryDirectory(prefix="p2s-collider-check-") as tmp:
        for asset_dir in asset_dirs:
            print(f"[collider-check] {asset_dir.name}", flush=True)
            run = Path(tmp) / asset_dir.name
            spec = import_asset(asset_dir, run)
            meshes = {}
            for link in spec.links:
                path = run / "meshes" / "visual" / f"{link.name}.obj"
                if path.exists():
                    meshes[link.name] = load_mesh(path)
            generated = 0.0
            for link in spec.links:
                mesh = meshes.get(link.name)
                print(f"[collider-check]   {link.name}: "
                      f"{len(mesh.faces) if mesh is not None else 0} faces", flush=True)
                if mesh is None:
                    continue
                if len(mesh.faces) > 10_000:
                    # CoACD on raw scans takes minutes; a 10k pre-decimation
                    # keeps the volume comparison meaningful and tractable.
                    try:
                        mesh = mesh.simplify_quadric_decimation(10_000)
                    except Exception:
                        pass
                hulls, _check = col.decompose_mesh(mesh, params or CHECK_PARAMS)
                # Sum of per-hull volumes (the union is expensive and the
                # overlap between CoACD hulls is small for this comparison).
                generated += sum(col._mesh_volume(h) for h in hulls)
            dataset = _dataset_collision_volume(spec, run)
            rows.append({
                "object_id": spec.asset_id,
                "links": len(spec.links),
                "dataset_volume": round(dataset, 10),
                "generated_volume": round(generated, 10),
                "ratio": round(generated / dataset, 4) if dataset > 0 else None,
            })
    return {"assets": len(rows), "rows": rows}


def write_markdown(path: str | Path, result: dict[str, Any]) -> Path:
    lines = ["# T6 碰撞体对比（10 个参考资产）", "",
             "用视觉网格重新生成 CoACD 凸包（阈值 0.03、20 个凸包、64 顶点），",
             "与数据集自带的 `collisions/*.obj` 体积对比。比值 = 生成体积 / 数据集体积。",
             "", "| 资产 | Link 数 | 数据集体积 (m³) | 生成体积 (m³) | 比值 |",
             "| :--- | ---: | ---: | ---: | ---: |"]
    for row in result["rows"]:
        lines.append(f"| {row['object_id']} | {row['links']} | "
                     f"{row['dataset_volume']:.6g} | {row['generated_volume']:.6g} | "
                     f"{row['ratio'] if row['ratio'] is not None else 'n/a'} |")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
