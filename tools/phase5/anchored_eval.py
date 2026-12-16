#!/usr/bin/env python3
"""Phase 5 P2/E3: anchored vs free scene export and steady-state comparison.

For each of the five delivered scenes, exports both the free-joint scene and
the anchored scene (fixtures welded to the world, free objects keeping their
free joint, hinge/slide joints untouched), then records:

  * steady-state checks (NaN, warnings, speed/drift, joint drift);
  * interaction test under the unified scope (joint sweep only on articulated
    parts, 5 N push only on free objects, fixtures untouched);
  * scene scan P-Pen / max penetration.

    tools/run.sh python tools/phase5/anchored_eval.py \
        --out /mnt/E/pixel2sim/runs_p5/anchored \
        --doc docs/phase5/anchored.md
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
RUN_ROOT = DATA_ROOT / "runs_p4" / "hybrid" / "hybrid_final"
SCENES = [
    "robocasa_layout02_style01",
    "robocasa_layout04_style03",
    "robocasa_layout05_style05",
    "robocasa_layout07_style07",
    "robocasa_layout09_style09",
]


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def _interaction_module():
    path = ROOT / "tools" / "phase3_interaction_test.py"
    spec = importlib.util.spec_from_file_location("phase3_interaction_test", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _overlay(source: Path, target: Path) -> None:
    if target.exists():
        shutil.rmtree(target)
    (target / "objects").mkdir(parents=True)
    for object_dir in (source / "objects").iterdir():
        if object_dir.is_dir():
            os.symlink(object_dir.resolve(), target / "objects" / object_dir.name,
                       target_is_directory=True)
    scene_dir = target / "scene"
    scene_dir.mkdir(parents=True)
    for name in ("plan.json", "free_objects.json"):
        path = source / "scene" / name
        if path.exists():
            shutil.copy2(path, scene_dir / name)


def _free_objects(run_dir: Path) -> set[str]:
    path = run_dir / "scene" / "free_objects.json"
    if not path.exists():
        return set()
    data = json.loads(path.read_text(encoding="utf-8"))
    values = data.get("free_objects") or []
    if values and isinstance(values[0], dict):
        return {str(item.get("name")) for item in values}
    return {str(item) for item in values}


def evaluate(scene: str, out_root: Path) -> dict[str, Any]:
    from p2s.scene.assembly import export_scene
    from p2s.scene.scan import steady_state_scene

    source = RUN_ROOT / scene
    result: dict[str, Any] = {"scene_id": scene, "modes": {}, "error": None}
    interaction_mod = _interaction_module()
    try:
        for mode in ("free", "anchored"):
            target = out_root / mode / scene
            _overlay(source, target)
            free = _free_objects(source)
            report = export_scene(target, anchored=(mode == "anchored"),
                                  free_objects=free)
            xml = target / "scene" / "scene.xml"
            steady = steady_state_scene(xml, anchored=(mode == "anchored"))
            interaction = interaction_mod.run(xml, free_objects=free,
                                              anchored=(mode == "anchored"))
            failures = [item.get("check") for item in
                        (steady.get("failures") or [])]
            result["modes"][mode] = {
                "scene_xml": str(xml),
                "anchored": report.get("anchored"),
                "removed_freejoints": report.get("removed_freejoints"),
                "frozen_joints": report.get("frozen_joints") or [],
                "passed": report.get("passed"),
                "scan": {key: report["scan"].get(key) for key in (
                    "penetrating_pairs", "checked_pairs", "total_pairs",
                    "exempt_pairs", "ppen_percent", "max_penetration_m")},
                "steady_ok": steady.get("ok"),
                "steady_failure_checks": failures,
                "steady_nan": (steady.get("checks") or {}).get("nan_detected"),
                "steady_warning_increased": (steady.get("checks") or {}).get(
                    "warning_increased"),
                "steady_root_drift_ms": (steady.get("checks") or {}).get(
                    "root_drift_1s_to_2s_m"),
                "steady_joint_drift": (steady.get("checks") or {}).get(
                    "joint_drift"),
                "steady_simulated_s": (steady.get("checks") or {}).get(
                    "simulated_s"),
                "interaction_ok": interaction.get("ok"),
                "joints_checked": interaction.get("joints_checked"),
                "joints_skipped_non_movable": interaction.get(
                    "joints_skipped_non_movable"),
                "free_bodies_pushed": interaction.get("free_bodies_pushed"),
                "fixtures_not_pushed": interaction.get("fixtures_not_pushed"),
                "free_objects_restricted": interaction.get(
                    "free_objects_restricted"),
                "interaction_failures": interaction.get("failures"),
                "joint_sweep_ok": report.get("joint_sweep", {}).get("ok"),
                "joints_swept": report.get("joint_sweep", {}).get(
                    "joints_checked"),
            }
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result


def _write_doc(path: Path, results: list[dict[str, Any]]) -> None:
    lines = ["# Phase 5 P2/E3 · anchored 导出与稳态对照", "",
             "口径：静态 fixture（非自由件）删除根 body 的 free joint（焊到 world），",
             "自由件保留 free joint，门/抽屉的 hinge/slide 关节不变；交互测试统一为",
             "「开合只测铰接件、5 N 推拉只测自由件、fixture 两类都不施力」。", "",
             "| scene | 模式 | removed freejoint | frozen joints | 稳态 ok | NaN | warning ↑ | root drift m | joint drift fail | 交互 ok | joints (skipped) | 推拉 free | fixture 未施力 | P-Pen% | 最大穿透 m |",
             "| :--- | :--- | ---: | ---: | :---: | :---: | :---: | ---: | ---: | :---: | ---: | ---: | ---: | ---: | ---: |"]
    for result in results:
        if result.get("error"):
            lines.append(f"| {result['scene_id']} | error | — | — | — | — | — | — | — | — | — | — | — | {result['error']} |")
            continue
        for mode in ("free", "anchored"):
            entry = result["modes"][mode]
            joint_fail = sum(1 for value in (entry.get("steady_joint_drift") or {}).values()
                             if not value.get("ok", True))
            lines.append(
                f"| {result['scene_id']} | {mode} | "
                f"{entry.get('removed_freejoints')} | "
                f"{len(entry.get('frozen_joints') or [])} | "
                f"{entry.get('steady_ok')} | {entry.get('steady_nan')} | "
                f"{entry.get('steady_warning_increased')} | "
                f"{entry.get('steady_root_drift_ms')} | {joint_fail} | "
                f"{entry.get('interaction_ok')} | "
                f"{entry.get('joints_checked')} ({entry.get('joints_skipped_non_movable')}) | "
                f"{entry.get('free_bodies_pushed')} | "
                f"{entry.get('fixtures_not_pushed')} | "
                f"{entry.get('scan', {}).get('ppen_percent')} | "
                f"{entry.get('scan', {}).get('max_penetration_m')} |")
    lines += ["", "稳态判定：anchored 模式下无 NaN、无 MuJoCo warning、joint drift 不超限；",
              "free 模式按 Phase 4 口径 drift/speed/joint_drift 为报告项（不阻塞），NaN/warning 阻塞。"]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(DATA_ROOT / "runs_p5" / "anchored"))
    parser.add_argument("--doc", default=str(ROOT / "docs" / "phase5"
                                             / "anchored.md"))
    args = parser.parse_args(argv)
    out_root = Path(args.out)
    results = []
    for scene in SCENES:
        if not (RUN_ROOT / scene / "objects").is_dir():
            results.append({"scene_id": scene, "error": "source run missing"})
            continue
        print(f"[anchored] {scene}", flush=True)
        result = evaluate(scene, out_root)
        results.append(result)
        for mode, entry in (result.get("modes") or {}).items():
            print(f"  {mode}: passed={entry.get('passed')} "
                  f"steady={entry.get('steady_ok')} "
                  f"interaction={entry.get('interaction_ok')} "
                  f"pushed={entry.get('free_bodies_pushed')}", flush=True)
    _write_json(out_root / "anchored_eval.json",
                {"schema_version": 1, "scenes": results})
    _write_doc(Path(args.doc), results)
    return 0 if all(not r.get("error") for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
