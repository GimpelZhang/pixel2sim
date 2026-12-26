#!/usr/bin/env python3
"""Phase 16: attribute the combined-base-arm DINOv3 deviation vs the F2 source.

Design ruling A point 2 requires the deviation from the F2 source value
(0.6587149024144138) to be disclosed and attributed, separately for the
fingerprint instance and the structure injection.  This script measures two
ablations of the materialised combined base arm:

  * ``no_fingerprint_instance``: layout04 without the P15 P1 fingerprint
    instance ``oven_microwave_stack_inst1`` (other scenes unchanged);
  * ``no_structure``: all scenes without the injected F2 room structure;
  * ``no_fingerprint_no_structure``: both removed.

Every number is a fresh Scene DINOv3 measurement on the ablation arm itself
(candidate-arm measurement rule; zero model calls).
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Any, Iterable, Sequence

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.phase16.mechanism_eval import (RUNS_P16, SCENES, _now, _read,
                                          _write)
from tools.phase16.materialize_base_arm import OUT_ROOT as BASE_ARM_OUT
from tools.phase16.materialize_base_arm import F2_SOURCE_DINOV3, DINO_FLOOR

GLOBAL_SCENE = "robocasa_layout04_style03"
FP_PREFIXES = ("oven_microwave_stack_inst1__",)
STRUCTURE_PREFIXES = ("room__",)


def _remove_from_xml(xml_path: Path, geom_prefixes: Sequence[str],
                     body_prefixes: Sequence[str]) -> dict[str, int]:
    import xml.etree.ElementTree as ET

    tree = ET.parse(xml_path)
    root = tree.getroot()
    removed = {"bodies": 0, "meshes": 0, "materials": 0, "textures": 0}
    worldbody = root.find("worldbody")
    if worldbody is not None:
        for body in list(worldbody.findall("body")):
            name = str(body.get("name") or "")
            if any(name.startswith(p) for p in body_prefixes):
                worldbody.remove(body)
                removed["bodies"] += 1
    for section in ("equality", "contact"):
        sec = root.find(section)
        if sec is None:
            continue
        for child in list(sec):
            refs = [str(v) for k, v in child.attrib.items()
                    if k.startswith(("body", "geom"))]
            if any(ref.startswith(p) for ref in refs for p in body_prefixes):
                sec.remove(child)
                removed.setdefault("constraints", 0)
                removed["constraints"] += 1
    asset = root.find("asset")
    if asset is not None:
        for tag, key in (("mesh", "meshes"), ("material", "materials"),
                         ("texture", "textures")):
            for el in list(asset.findall(tag)):
                name = str(el.get("name") or "")
                if any(name.startswith(p) or name.startswith(f"p9mat_{p}")
                       or name.startswith(f"p13tex_{p}")
                       for p in geom_prefixes):
                    asset.remove(el)
                    removed[key] += 1
    ET.indent(tree, space="  ")
    tree.write(xml_path, encoding="utf-8", xml_declaration=False)
    return removed


def _clone_arm(dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(BASE_ARM_OUT, dst, symlinks=True)


def measure_dinov3_scene(scene: str, arm_root: Path, tag: str
                         ) -> dict[str, Any]:
    from p2s.metrics.scene_dinov3 import evaluate_scene_dinov3
    from tools.phase16.mechanism_eval import P2_ROOT, SCENE_ROOT, arm_cameras_path

    cameras = arm_cameras_path(arm_root, scene)
    out_dir = arm_root / scene / "evaluation" / f"rgb16_{tag}"
    try:
        res = evaluate_scene_dinov3(SCENE_ROOT / scene, arm_root / scene,
                                    cameras_path=cameras, out_dir=out_dir)
    except Exception as exc:
        return {"scene": scene, "scene_dinov3": None,
                "error": f"{type(exc).__name__}: {exc}"}
    val = res.get("scene_dinov3")
    print(f"[ablation] {tag} {scene}: {val}", flush=True)
    return {"scene": scene, "scene_dinov3": val,
            "errors": res.get("errors")}


def run_ablations(out_path: Path | None = None) -> dict[str, Any]:
    completed = _read(RUNS_P16 / "p0" / "base_arm_eval.json")
    completed_metrics = completed.get("metrics") or {}
    completed_per_scene = {
        s: (v or {}).get("scene_dinov3")
        for s, v in ((completed.get("dinov3") or {}).get("per_scene") or {}).items()}
    abl_root = RUNS_P16 / "p0" / "ablations"

    # 1) no fingerprint instance (layout04 only changes)
    arm_fp = abl_root / "no_fingerprint_instance"
    _clone_arm(arm_fp)
    removed_fp = _remove_from_xml(
        arm_fp / GLOBAL_SCENE / "scene" / "scene.xml",
        FP_PREFIXES, FP_PREFIXES)
    fp_row = measure_dinov3_scene(GLOBAL_SCENE, arm_fp, "no_fp")
    fp_delta_scene = None
    if fp_row.get("scene_dinov3") is not None and \
            completed_per_scene.get(GLOBAL_SCENE) is not None:
        fp_delta_scene = float(completed_per_scene[GLOBAL_SCENE]) - float(
            fp_row["scene_dinov3"])
    fp_effect_mean = (fp_delta_scene / 9.0) if fp_delta_scene is not None else None

    # 2) no structure (all scenes)
    arm_ns = abl_root / "no_structure"
    _clone_arm(arm_ns)
    removed_ns = {}
    ns_rows = {}
    for scene in SCENES:
        removed_ns[scene] = _remove_from_xml(
            arm_ns / scene / "scene" / "scene.xml",
            STRUCTURE_PREFIXES, STRUCTURE_PREFIXES)
        ns_rows[scene] = measure_dinov3_scene(scene, arm_ns, "no_structure")
    ns_vals = [r["scene_dinov3"] for r in ns_rows.values()
               if r.get("scene_dinov3") is not None]
    ns_mean = sum(ns_vals) / len(ns_vals) if len(ns_vals) == len(SCENES) else None
    struct_effect_mean = None
    if ns_mean is not None and completed_metrics.get("delivered_arm_dinov3") is not None:
        struct_effect_mean = float(completed_metrics["delivered_arm_dinov3"]) - ns_mean

    # 3) both removed
    arm_both = abl_root / "no_fingerprint_no_structure"
    _clone_arm(arm_both)
    _remove_from_xml(arm_both / GLOBAL_SCENE / "scene" / "scene.xml",
                     (*FP_PREFIXES, *STRUCTURE_PREFIXES),
                     (*FP_PREFIXES, *STRUCTURE_PREFIXES))
    both_rows = {}
    for scene in SCENES:
        _remove_from_xml(arm_both / scene / "scene" / "scene.xml",
                         STRUCTURE_PREFIXES, STRUCTURE_PREFIXES)
        both_rows[scene] = measure_dinov3_scene(scene, arm_both, "no_fp_ns")
    both_vals = [r["scene_dinov3"] for r in both_rows.values()
                 if r.get("scene_dinov3") is not None]
    both_mean = (sum(both_vals) / len(both_vals)
                 if len(both_vals) == len(SCENES) else None)

    combined = completed_metrics.get("delivered_arm_dinov3")
    payload = {
        "stage": "phase16_base_arm_dino_attribution",
        "generated_at": _now(),
        "combined_base_arm_dinov3": combined,
        "f2_source_dinov3": F2_SOURCE_DINOV3,
        "dino_floor": DINO_FLOOR,
        "floor_passed": bool(combined is not None and combined >= DINO_FLOOR),
        "deviation_vs_f2_source": (float(combined) - F2_SOURCE_DINOV3
                                   if combined is not None else None),
        "deviations": {
            "fingerprint_instance_mean_effect":
                fp_effect_mean,
            "fingerprint_instance_scene_effect": fp_delta_scene,
            "fingerprint_instance_scene": GLOBAL_SCENE,
            "structure_injection_mean_effect": struct_effect_mean,
            "no_fingerprint_no_structure_dinov3": both_mean,
            "residual_geometry_authoring_effect_vs_f2":
                (both_mean - F2_SOURCE_DINOV3 if both_mean is not None else None),
        },
        "ablations": {
            "no_fingerprint_instance": {
                "removed": removed_fp, "per_scene": {GLOBAL_SCENE: fp_row}},
            "no_structure": {"removed_sample": removed_ns.get(SCENES[0]),
                             "per_scene": ns_rows, "mean": ns_mean},
            "no_fingerprint_no_structure": {"per_scene": both_rows,
                                            "mean": both_mean},
        },
        "completed_per_scene": completed_per_scene,
        "note": ("fresh candidate-arm Scene DINOv3 measurements; zero model "
                 "calls; attribution only, no tuning"),
    }
    out = Path(out_path) if out_path else (
        RUNS_P16 / "p0" / "base_arm_dino_attribution.json")
    _write(out, payload)
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    args = parser.parse_args(argv)
    payload = run_ablations()
    print(json.dumps({k: payload[k] for k in (
        "combined_base_arm_dinov3", "f2_source_dinov3", "dino_floor",
        "floor_passed", "deviation_vs_f2_source", "deviations")},
        indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
