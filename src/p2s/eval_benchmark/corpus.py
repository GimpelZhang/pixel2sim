"""Corpus analysis of the 80 NeoWorld-10K samples (T2 steps 1-3).

Produces:
  * corpus_stats.json  - every number used in the analysis document;
  * neoworld10k_analysis.md - tables + DSL recommendations;
  * physics_priors.yaml - per-material density, joint damping/friction,
    behavior.mode -> MJCF mapping, convex-decomposition budget.

Only ``static.py`` is read with :mod:`ast` (never executed).  Mesh statistics
load ``parts/*.glb`` and the dataset collision OBJs with trimesh.
"""

from __future__ import annotations

import ast
import json
import statistics
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable

import trimesh

# Conservative fallbacks used only when the dataset has no usable statistic.
FALLBACK_DENSITY = 500.0          # kg/m^3, generic furniture-grade material
FALLBACK_JOINT_DAMPING = 0.05     # per joint type, SI
FALLBACK_JOINT_FRICTIONLOSS = 0.01
FALLBACK_SLIDING_FRICTION = 0.5

BEHAVIOR_MODES = ("friction_hold", "hold", "glide", "return", "center_return")
DEFAULT_BEHAVIOR_MAP = {
    "friction_hold": {"damping_scale": 0.1, "frictionloss_scale": 10.0,
                      "stiffness": 0.0, "springref": "none"},
    "hold": {"damping_scale": 0.1, "frictionloss_scale": 10.0,
             "stiffness": 0.0, "springref": "none"},
    "glide": {"damping_scale": 0.02, "frictionloss_scale": 0.1,
              "stiffness": 0.0, "springref": "none"},
    "return": {"damping_scale": 1.0, "frictionloss_scale": 1.0,
               "stiffness": 0.5, "springref": "q0"},
    "center_return": {"damping_scale": 1.0, "frictionloss_scale": 1.0,
                      "stiffness": 0.5, "springref": "midpoint"},
}


# --------------------------------------------------------------------------
# small statistics helpers
# --------------------------------------------------------------------------

def _percentiles(values: Iterable[float], points=(5, 25, 50, 75, 95)) -> dict[str, float]:
    vals = sorted(float(v) for v in values if v is not None)
    if not vals:
        return {}
    out = {}
    for p in points:
        if len(vals) == 1:
            out[f"p{p}"] = vals[0]
            continue
        k = (len(vals) - 1) * p / 100.0
        lo, hi = int(k), min(int(k) + 1, len(vals) - 1)
        out[f"p{p}"] = round(vals[lo] + (vals[hi] - vals[lo]) * (k - lo), 6)
    return out


def _median(values: Iterable[float]) -> float | None:
    vals = [float(v) for v in values if v is not None]
    return round(statistics.median(vals), 8) if vals else None


def _urdf_joints(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    root = ET.fromstring(path.read_text(encoding="utf-8"))
    joints = root.findall("joint")
    links = root.findall("link")
    return {
        "joint_types": dict(Counter(j.get("type") for j in joints)),
        "link_count": len(links),
        "mimic_count": sum(1 for j in joints if j.find("mimic") is not None),
        "joint_names": [j.get("name") for j in joints],
        "link_names": [l.get("name") for l in links],
        "masses": {
            l.get("name"): float(l.find("inertial/mass").get("value", 0))
            for l in links if l.find("inertial/mass") is not None
        },
    }


def _mesh_triangles(path: Path) -> int | None:
    try:
        mesh = trimesh.load(path, force="mesh")
        return int(len(mesh.faces)) if isinstance(mesh, trimesh.Trimesh) else None
    except Exception:
        return None


def _mesh_volume(path: Path) -> float | None:
    try:
        mesh = trimesh.load(path, force="mesh")
        if not isinstance(mesh, trimesh.Trimesh):
            return None
        if mesh.is_watertight:
            volume = abs(float(mesh.volume))
        else:
            from p2s.physics_export.mesh_integrity import safe_convex_hull
            volume = abs(float(safe_convex_hull(mesh).volume))
        return volume if volume > 0 else None
    except Exception:
        return None


# --------------------------------------------------------------------------
# per-sample analysis
# --------------------------------------------------------------------------

def analyze_static_py(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"present": False}
    try:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    except SyntaxError as exc:
        return {"present": True, "parse_error": str(exc)}

    imports: Counter[str] = Counter()
    calls: Counter[str] = Counter()
    constants: list[str] = []
    provenance: Any = None
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports[alias.name] += 1
        elif isinstance(node, ast.ImportFrom):
            imports[node.module or ""] += 1
        elif isinstance(node, ast.Call):
            func = node.func
            name = (func.id if isinstance(func, ast.Name)
                    else func.attr if isinstance(func, ast.Attribute) else None)
            if name:
                calls[name] += 1
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    constants.append(target.id)
                    if target.id == "PROVENANCE_TIERS":
                        try:
                            provenance = ast.literal_eval(node.value)
                        except ValueError:
                            provenance = "<non-literal>"
    return {
        "present": True,
        "imports": dict(sorted(imports.items())),
        "call_counts": dict(sorted(calls.items(), key=lambda kv: (-kv[1], kv[0]))),
        "top_level_constants": len(constants),
        "constant_names_sample": sorted(constants)[:40],
        "provenance_tiers": provenance,
    }


def analyze_sample(entry: dict[str, Any], dataset: Path) -> dict[str, Any]:
    oid = entry["object_id"]
    adir = dataset / "objects" / oid
    art_path = adir / "articulation.json"
    phys_path = adir / "physics.json"
    urdf_path = adir / "object.urdf"
    art = json.loads(art_path.read_text(encoding="utf-8")) if art_path.exists() else {}
    phys = json.loads(phys_path.read_text(encoding="utf-8")) if phys_path.exists() else {}
    urdf = _urdf_joints(urdf_path)

    joints = art.get("joints") or []
    joint_types = Counter(str(j.get("joint_type") or "unknown") for j in joints)
    q0_nonzero = sum(1 for j in joints if abs(float(j.get("q0") or 0.0)) > 1e-9)
    mimic_count = sum(1 for j in joints if j.get("mimic")) + urdf.get("mimic_count", 0)

    # Mesh statistics for every link part referenced by articulation.json.
    part_tris: list[int] = []
    part_missing = 0
    for link in art.get("links") or []:
        mesh_rel = link.get("mesh")
        if not mesh_rel:
            continue
        tris = _mesh_triangles(adir / mesh_rel)
        if tris is None:
            part_missing += 1
        else:
            part_tris.append(tris)

    # Density: URDF link mass / sum of that link's collision volumes.
    collisions = (phys.get("links") or {})
    link_densities: list[dict[str, Any]] = []
    for link_name, mass in (urdf.get("masses") or {}).items():
        colliders = ((collisions.get(link_name) or {}).get("colliders") or [])
        volume = 0.0
        for collider in colliders:
            v = _mesh_volume(adir / collider.get("path", ""))
            if v:
                volume += v
        if volume > 0 and mass and mass > 0:
            link_densities.append({"link": link_name, "mass": mass,
                                   "collision_volume": round(volume, 8),
                                   "density": round(mass / volume, 3)})

    # Joint dynamics and behaviour modes.
    joint_meta = phys.get("joints") or {}
    damping_by_type: dict[str, list[float]] = defaultdict(list)
    friction_by_type: dict[str, list[float]] = defaultdict(list)
    behavior_modes: Counter[str] = Counter()
    for name, meta in joint_meta.items():
        jtype = str(meta.get("type") or "unknown")
        if meta.get("damping") is not None:
            damping_by_type[jtype].append(float(meta["damping"]))
        if meta.get("friction") is not None:
            friction_by_type[jtype].append(float(meta["friction"]))
        mode = (meta.get("behavior") or {}).get("mode")
        if mode:
            behavior_modes[str(mode)] += 1
    for decision in (phys.get("joint_profile_inference") or {}).get("decisions", {}).values():
        if isinstance(decision, dict) and decision.get("behavior"):
            behavior_modes[str(decision["behavior"])] += 1

    decomposition = (phys.get("assumptions") or {}).get("decomposition") or {}

    return {
        "object_id": oid,
        "domain": entry.get("domain"),
        "category_name": entry.get("category_name"),
        "material_categories": entry.get("material_categories") or [],
        "joint_count": entry.get("joint_count"),
        "joint_types": dict(sorted(joint_types.items())),
        "link_count_articulation": len(art.get("links") or []),
        "link_count_urdf": urdf.get("link_count"),
        "q0_nonzero_joints": q0_nonzero,
        "mimic_joints": mimic_count,
        "coordinates": {k: (art.get("coordinates") or {}).get(k) for k in
                        ("up_axis", "front_axis", "handedness", "units")},
        "part_triangle_counts": part_tris,
        "missing_part_meshes": part_missing,
        "link_densities": link_densities,
        "damping_by_type": {k: v for k, v in damping_by_type.items()},
        "friction_by_type": {k: v for k, v in friction_by_type.items()},
        "behavior_modes": dict(behavior_modes),
        "decomposition": decomposition,
        "static_py": analyze_static_py(adir / "static.py"),
        "has_mjc_mimic_solver": "mjc_mimic_solver" in json.dumps(phys).lower(),
    }


# --------------------------------------------------------------------------
# corpus aggregation
# --------------------------------------------------------------------------

def analyze_corpus(samples: list[dict[str, Any]], dataset: Path) -> dict[str, Any]:
    per_sample = []
    for index, entry in enumerate(samples, 1):
        per_sample.append(analyze_sample(entry, dataset))
        print(f"[analyze corpus] {index}/{len(samples)} {entry.get('object_id')}",
              flush=True)

    type_counts: Counter[str] = Counter()
    joint_count_hist: Counter[int] = Counter()
    domain_counts: Counter[str] = Counter()
    q0_nonzero_assets = 0
    mimic_assets = 0
    coords: Counter[str] = Counter()
    triangles: list[int] = []
    densities_by_material: dict[str, list[float]] = defaultdict(list)
    damping_by_type: dict[str, list[float]] = defaultdict(list)
    friction_by_type: dict[str, list[float]] = defaultdict(list)
    behavior_modes: Counter[str] = Counter()
    decomposition_values: dict[str, list[float]] = defaultdict(list)
    import_counts: Counter[str] = Counter()
    call_counts: Counter[str] = Counter()
    constants: list[int] = []
    provenance_tiers: Counter[str] = Counter()
    missing_meshes = 0

    for sample, entry in zip(per_sample, samples):
        for jtype, count in sample["joint_types"].items():
            type_counts[jtype] += count
        joint_count_hist[int(sample["joint_count"] or 0)] += 1
        domain_counts[str(sample["domain"])] += 1
        q0_nonzero_assets += 1 if sample["q0_nonzero_joints"] else 0
        mimic_assets += 1 if sample["mimic_joints"] else 0
        for key, value in sample["coordinates"].items():
            coords[f"{key}={value}"] += 1
        triangles.extend(sample["part_triangle_counts"])
        missing_meshes += sample["missing_part_meshes"]
        asset_density = [d["density"] for d in sample["link_densities"]]
        for category in sample["material_categories"] or ["unspecified"]:
            densities_by_material[str(category)].extend(asset_density)
        for jtype, vals in sample["damping_by_type"].items():
            damping_by_type[jtype].extend(vals)
        for jtype, vals in sample["friction_by_type"].items():
            friction_by_type[jtype].extend(vals)
        for mode, count in sample["behavior_modes"].items():
            behavior_modes[mode] += count
        for key, value in (sample["decomposition"] or {}).items():
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                decomposition_values[key].append(float(value))
        static = sample["static_py"]
        if static.get("present") and "imports" in static:
            import_counts.update(static["imports"])
            call_counts.update(static["call_counts"])
            constants.append(int(static["top_level_constants"]))
            tiers = static.get("provenance_tiers")
            if isinstance(tiers, dict):
                provenance_tiers.update(str(k) for k in tiers)
            elif isinstance(tiers, list):
                provenance_tiers.update(str(k) for k in tiers)

    stats = {
        "samples": len(samples),
        "datasets_root": str(dataset),
        "joint_type_counts": dict(sorted(type_counts.items())),
        "joint_count_histogram": {str(k): v for k, v in sorted(joint_count_hist.items())},
        "domain_counts": dict(sorted(domain_counts.items())),
        "assets_with_nonzero_q0": q0_nonzero_assets,
        "assets_with_mimic": mimic_assets,
        "coordinate_conventions": dict(sorted(coords.items())),
        "triangle_counts": {
            "parts_measured": len(triangles),
            "missing_part_meshes": missing_meshes,
            "percentiles": _percentiles(triangles),
            "max": max(triangles) if triangles else None,
            "total": sum(triangles),
        },
        "density_by_material_category": {
            cat: {"n_links": len(vals), "median_kg_m3": _median(vals),
                  "percentiles": _percentiles(vals)}
            for cat, vals in sorted(densities_by_material.items())
        },
        "joint_damping_by_type": {
            jtype: {"n": len(vals), "median": _median(vals), "percentiles": _percentiles(vals)}
            for jtype, vals in sorted(damping_by_type.items())
        },
        "joint_frictionloss_by_type": {
            jtype: {"n": len(vals), "median": _median(vals), "percentiles": _percentiles(vals)}
            for jtype, vals in sorted(friction_by_type.items())
        },
        "behavior_mode_counts": dict(sorted(behavior_modes.items())),
        "decomposition_budget": {
            key: {"n": len(vals), "median": _median(vals), "max": max(vals)}
            for key, vals in sorted(decomposition_values.items())
        },
        "static_py_analysis": {
            "imports": dict(sorted(import_counts.items(), key=lambda kv: (-kv[1], kv[0]))),
            "top_constructor_calls": dict(sorted(call_counts.items(),
                                                 key=lambda kv: (-kv[1], kv[0]))[:40]),
            "top_level_constants_per_file_percentiles": _percentiles(constants),
            "provenance_tier_keys": dict(sorted(provenance_tiers.items())),
        },
        "per_sample": per_sample,
    }
    return stats


# --------------------------------------------------------------------------
# physics priors + markdown
# --------------------------------------------------------------------------

def build_priors(stats: dict[str, Any]) -> dict[str, Any]:
    density = {}
    for category, data in stats["density_by_material_category"].items():
        if data["median_kg_m3"] is not None and data["n_links"] >= 3:
            density[category] = {"value": data["median_kg_m3"],
                                 "source": "measured_from_dataset",
                                 "stat": "median", "n": data["n_links"]}
        else:
            density[category] = {"value": FALLBACK_DENSITY, "source": "assumed",
                                 "stat": "fallback", "n": data["n_links"],
                                 "note": "dataset has too few mass/volume links"}
    friction = {}
    for category in stats["density_by_material_category"]:
        friction[category] = {"value": FALLBACK_SLIDING_FRICTION, "source": "assumed",
                              "stat": "fallback", "n": 0,
                              "note": "dataset provides joint friction, not material sliding friction"}
    damping, frictionloss = {}, {}
    for jtype, data in stats["joint_damping_by_type"].items():
        damping[jtype] = ({"value": data["median"], "source": "measured_from_dataset",
                           "stat": "median", "n": data["n"]}
                          if data["median"] is not None else
                          {"value": FALLBACK_JOINT_DAMPING, "source": "assumed", "n": 0})
    for jtype, data in stats["joint_frictionloss_by_type"].items():
        frictionloss[jtype] = ({"value": data["median"], "source": "measured_from_dataset",
                                "stat": "median", "n": data["n"]}
                               if data["median"] is not None else
                               {"value": FALLBACK_JOINT_FRICTIONLOSS, "source": "assumed", "n": 0})
    decomposition = stats["decomposition_budget"]
    budget = {
        "threshold": 0.03,
        "max_convex_hull": int(decomposition.get("maxConvexHulls", {}).get("median") or 20),
        "max_ch_vertex": int(decomposition.get("maxNumVerticesPerCH", {}).get("median") or 64),
        "threshold_fallback": 0.01,
        "volume_ratio_min": 0.85,
        "volume_ratio_max": 1.10,
    }
    behavior_map = {
        mode: {**values, "source": "assumed"}
        for mode, values in DEFAULT_BEHAVIOR_MAP.items()
    }
    return {
        "schema_version": 1,
        "source": "generated by `p2s analyze corpus` from NeoWorld-10K Phase 1 samples",
        "samples": stats["samples"],
        "material_density_kg_m3": density,
        "material_sliding_friction": friction,
        "joint_damping": damping,
        "joint_frictionloss": frictionloss,
        "behavior_mode_to_mjcf": behavior_map,
        "decomposition": budget,
    }


def _fmt(value: Any) -> str:
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


def build_markdown(stats: dict[str, Any], priors: dict[str, Any]) -> str:
    lines = ["# NeoWorld-10K Phase 1 语料分析", "",
             f"样本数：{stats['samples']}。所有数字均由 `p2s analyze corpus` 生成，"
             "可在 `docs/phase1/corpus_stats.json` 中按同名键找到。", ""]

    lines += ["## 1. 关节与结构", "",
              "| 指标 | 值 |", "| :--- | :--- |",
              f"| 关节类型计数 | `{json.dumps(stats['joint_type_counts'], ensure_ascii=False)}` |",
              f"| 关节数量直方图 | `{json.dumps(stats['joint_count_histogram'])}` |",
              f"| q0 非零的资产 | {stats['assets_with_nonzero_q0']} |",
              f"| 含 mimic 的资产 | {stats['assets_with_mimic']} |",
              f"| 坐标约定 | `{json.dumps(stats['coordinate_conventions'], ensure_ascii=False)}` |",
              ""]

    lines += ["## 2. 网格", "",
              "| 分位 | 三角面数/Link |", "| :--- | ---: |"]
    for key, value in stats["triangle_counts"]["percentiles"].items():
        lines.append(f"| {key} | {value:,.0f} |")
    lines += [f"| max | {stats['triangle_counts']['max']:,} |",
              f"| 缺失 part 网格 | {stats['triangle_counts']['missing_part_meshes']} |", ""]

    lines += ["## 3. 物理先验", "",
              "| 材质 | 密度 kg/m³（中位数） | n |", "| :--- | ---: | ---: |"]
    for cat, data in priors["material_density_kg_m3"].items():
        lines.append(f"| {cat} | {_fmt(data['value'])} | {data['n']} |")
    lines += ["", "| 关节类型 | damping 中位数 | frictionloss 中位数 |",
              "| :--- | ---: | ---: |"]
    for jtype in sorted(set(priors["joint_damping"]) | set(priors["joint_frictionloss"])):
        d = priors["joint_damping"].get(jtype, {})
        f = priors["joint_frictionloss"].get(jtype, {})
        lines.append(f"| {jtype} | {_fmt(d.get('value'))} | {_fmt(f.get('value'))} |")
    lines += ["", f"behavior.mode 分布：`{json.dumps(stats['behavior_mode_counts'])}`", "",
              f"凸分解预算：`{json.dumps(priors['decomposition'])}`", ""]

    lines += ["## 4. static.py 静态分析（未执行）", "",
              f"顶层常量数量分位：`{json.dumps(stats['static_py_analysis']['top_level_constants_per_file_percentiles'])}`",
              "",
              "最常见的构造调用：", "",
              "| 调用 | 次数 |", "| :--- | ---: |"]
    for name, count in list(stats["static_py_analysis"]["top_constructor_calls"].items())[:25]:
        lines.append(f"| `{name}` | {count} |")
    lines += ["", "## 5. 对 DSL v0 的建议", "",
              "1. 原语以 `box`、`cylinder`、`sphere`、`rounded_box` 为主，`extrude` / `revolve` "
              "覆盖弧形与回转体；`loft` / `tube` 作为选做。",
              "2. 每个 Link 的实体允许重叠，不布尔合并（与数据集一致）。",
              "3. mimic 在数据集中真实存在（见上表），T7 必须实现，T8 扫描时要同步驱动从动关节。",
              "4. 密度只能由 URDF 质量 / 碰撞体体积估计，权威级别为 estimated；"
              "关节摩擦用 physics.json 的 damping/friction 中位数。",
              "5. q0 非零的资产占相当比例，T7 的 `ref`/q−q0 约定必须严格执行。", ""]
    return "\n".join(lines)


def write_outputs(stats: dict[str, Any], out_json: Path, md_path: Path | None = None,
                  priors_path: Path | None = None) -> dict[str, Any]:
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(stats, indent=2, ensure_ascii=False) + "\n",
                        encoding="utf-8")
    priors = build_priors(stats)
    if md_path:
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(build_markdown(stats, priors), encoding="utf-8")
    if priors_path:
        priors_path.parent.mkdir(parents=True, exist_ok=True)
        import yaml
        priors_path.write_text(yaml.safe_dump(priors, sort_keys=True,
                                              allow_unicode=True), encoding="utf-8")
    return priors
