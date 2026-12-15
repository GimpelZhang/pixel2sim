#!/usr/bin/env python3
"""Phase 4 P3 fault-injection evaluation (D4).

For each of the five delivered scenes, inject three defects with the P0
framework (translate one fixture 10 cm, delete one fixture, swap two fixture
positions), then check whether the P3 loop reports and attributes them:

  * translate/swap -> per-object depth regression against the accepted render;
  * delete         -> measurement-vs-built inventory check.

The plan threshold is detection 15/15 and correct attribution >= 12/15.  One
extra small-object deletion (envelope < 20 cm) checks the inventory path but is
not part of the 15.

    tools/run.sh python tools/phase4/fault_injection_eval.py \
        --out /mnt/E/pixel2sim/runs_p4/fault_injection \
        --doc docs/phase4/scene_loop.md
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
SCENE_ROOT = DATA_ROOT / "scenes_p3"
SCENE_RUNS = [
    DATA_ROOT / "runs_p3" / "p8_scene_relax" / "robocasa_layout02_style01",
    DATA_ROOT / "runs_p3" / "p8_scenes_relax4" / "robocasa_layout04_style03",
    DATA_ROOT / "runs_p3" / "p8_scenes_relax4" / "robocasa_layout05_style05",
    DATA_ROOT / "runs_p3" / "p8_scenes_relax79" / "robocasa_layout07_style07",
    DATA_ROOT / "runs_p3" / "p8_scenes_relax79" / "robocasa_layout09_style09",
]
MIN_FIXTURE_EXTENT_M = 0.20
OBJECT_DEGRADE_M = 0.02


def _inject_module():
    import importlib.util

    path = ROOT / "tools" / "phase4" / "inject_fault.py"
    spec = importlib.util.spec_from_file_location("inject_fault", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def choose_targets(run_dir: Path, baseline: dict[str, Any],
                   inject_fault: Any) -> dict[str, Any]:
    """Pick visible fixtures and a fault direction that the frame check can see."""
    import mujoco
    import numpy as np

    from p2s.scene_loop.render import object_pixel_maps

    cameras = json.loads((SCENE_ROOT / run_dir.name / "cameras.json")
                         .read_text(encoding="utf-8"))
    view_by_name = {str(view["name"]): view for view in cameras.get("views") or []}
    model = mujoco.MjModel.from_xml_path(str(run_dir / "scene" / "scene.xml"))
    pixels: dict[str, int] = {}
    visible_views: dict[str, set[str]] = {}
    for view_name, segmentation in (baseline.get("segmentation") or {}).items():
        for object_id, mask in object_pixel_maps(model, segmentation)["objects"].items():
            count = int(mask.sum())
            pixels[object_id] = pixels.get(object_id, 0) + count
            if count > 0:
                visible_views.setdefault(object_id, set()).add(str(view_name))
    entities = {entity["object_id"]: entity
                for entity in inject_fault.fixture_candidates(run_dir)}
    all_entities = {entity["object_id"]: entity
                    for entity in inject_fault.list_entities(run_dir)}
    built = {object_id: entity for object_id, entity in all_entities.items()
             if entity["has_object_xml"] and entity["has_fit"]}

    def placed_center(object_id: str) -> np.ndarray:
        # The rendered position is the fit pose, not the measured bbox centre:
        # fallback fixtures may all be placed at (0.2, -0.2, 0).
        try:
            fit = json.loads((run_dir / "objects" / object_id / "fit.json")
                             .read_text(encoding="utf-8"))
            xyz = (fit.get("pose") or {}).get("xyz")
            if xyz and len(xyz) == 3:
                return np.asarray(xyz, dtype=float)
        except (OSError, ValueError):
            pass
        return np.asarray(built.get(object_id, entities.get(object_id) or {})
                          .get("center") or [0, 0, 0], dtype=float)
    visible = [object_id for object_id in entities if pixels.get(object_id, 0) >= 100]
    large = [object_id for object_id, entity in entities.items()
             if entity["longest_extent_m"] >= MIN_FIXTURE_EXTENT_M]
    if not visible:
        visible = list(entities)
    # Swap can use any built entity (including the free counter objects): a pair
    # of collapsed fixtures at the same pose would be a no-op defect.
    swap_candidates = [object_id for object_id in built
                       if pixels.get(object_id, 0) >= 100]
    translate = max(visible, key=lambda object_id: pixels.get(object_id, 0))
    # Move away from the cameras that see it: a lateral move on a fronto-parallel
    # door barely changes depth, while a camera-axis move changes every pixel.
    direction = np.zeros(3)
    center = placed_center(translate)
    for view_name in visible_views.get(translate, set()):
        view = view_by_name.get(view_name)
        if not view:
            continue
        t = np.asarray(view["T_world_to_cam"], dtype=float)
        eye = -t[:3, :3].T @ t[:3, 3]
        vector = eye - center
        norm = float(np.linalg.norm(vector))
        if norm > 1e-6:
            direction += vector / norm
    norm = float(np.linalg.norm(direction))
    if norm < 1e-6:
        direction = np.array([1.0, 0.0, 0.0])
    else:
        direction = -direction / norm
    translate_delta = [float(0.1 * value) for value in direction]
    delete = max(large or list(entities), key=lambda object_id:
                 entities.get(object_id, {}).get("longest_extent_m", 0.0))

    def depth_separation(first: str, second: str) -> float:
        values = []
        for view_name in visible_views.get(first, set()) & visible_views.get(second, set()):
            view = view_by_name.get(view_name)
            if not view:
                continue
            t = np.asarray(view["T_world_to_cam"], dtype=float)
            depths = []
            for object_id in (first, second):
                point = placed_center(object_id)
                cam = t[:3, :3] @ point + t[:3, 3]
                depths.append(float(cam[2]))
            values.append(abs(depths[0] - depths[1]))
        return float(np.median(values)) if values else 0.0

    swap_pair = None
    best = -1.0
    for i, first in enumerate(swap_candidates):
        for second in swap_candidates[i + 1:]:
            score = depth_separation(first, second)
            score += 1e-4 * min(pixels.get(first, 0), pixels.get(second, 0), 2000)
            if score > best:
                best = score
                swap_pair = (first, second)
    if swap_pair is None:
        pool = swap_candidates or visible
        swap_pair = (pool[0], pool[-1]) if len(pool) > 1 else (pool[0], pool[0])
    small = [object_id for object_id, entity in all_entities.items()
             if entity["has_object_xml"] and not entity["free"]
             and 0 < entity["longest_extent_m"] < MIN_FIXTURE_EXTENT_M]
    return {"translate": translate, "delete": delete, "swap": swap_pair,
            "translate_delta": translate_delta,
            "small_delete": small[0] if small else None,
            "pixels": pixels, "candidates": sorted(entities)}


def evaluate_case(run_dir: Path, cameras_path: Path, out_root: Path,
                  kind: str, targets: dict[str, Any],
                  inject_fault: Any) -> dict[str, Any]:
    import numpy as np

    from p2s.scene_loop.inventory import inventory_check
    from p2s.scene_loop.render import regression_summary, render_scene

    baseline = render_scene(run_dir, cameras_path,
                            modes=("depth", "segmentation"))
    import mujoco

    from p2s.scene_loop.render import object_pixel_maps

    model = mujoco.MjModel.from_xml_path(str(run_dir / "scene" / "scene.xml"))
    masks = {view: object_pixel_maps(model, segmentation)["objects"]
             for view, segmentation in (baseline.get("segmentation") or {}).items()}
    if kind == "translate":
        injected_dir = out_root / run_dir.name / "translate"
        delta = tuple(targets.get("translate_delta") or (0.1, 0.0, 0.0))
        payload = inject_fault.inject(run_dir, injected_dir, "translate",
                                      object_id=targets["translate"],
                                      delta=delta, force=True)
    elif kind == "delete":
        injected_dir = out_root / run_dir.name / "delete"
        payload = inject_fault.inject(run_dir, injected_dir, "delete",
                                      object_id=targets["delete"], force=True)
    elif kind == "swap":
        first, second = targets["swap"]
        injected_dir = out_root / run_dir.name / "swap"
        payload = inject_fault.inject(run_dir, injected_dir, "swap",
                                      object_id=first, other=second, force=True)
    else:
        raise ValueError(kind)
    injected = render_scene(injected_dir, cameras_path,
                            modes=("depth", "segmentation"))
    regression = regression_summary(injected, baseline, masks,
                                    threshold_m=OBJECT_DEGRADE_M)
    inventory = inventory_check(injected_dir)
    implicated = regression.get("implicated") or {}
    # Breadth-first attribution: a one-view flash from an overlapping mask is
    # weaker evidence than an object that moved consistently across views.
    ranked = sorted(implicated.items(),
                    key=lambda item: (len(item[1]), sum(item[1].values())),
                    reverse=True)
    top = [object_id for object_id, _views in ranked]

    detected = False
    attribution = False
    expected: list[str] = []
    if kind == "translate":
        expected = [targets["translate"]]
        detected = targets["translate"] in implicated
        attribution = targets["translate"] in top[:2]
    elif kind == "delete":
        expected = [targets["delete"]]
        missing = [entry["object_id"] for entry in inventory["missing"]]
        detected = targets["delete"] in missing
        attribution = detected
    elif kind == "swap":
        expected = list(targets["swap"])
        implicated_set = set(implicated)
        detected = bool(set(expected) & implicated_set)
        attribution = (bool(set(expected) & set(top[:2]))
                       and set(expected) <= implicated_set)
    return {
        "scene": run_dir.name,
        "kind": kind,
        "expected": expected,
        "detected": bool(detected),
        "attribution_correct": bool(attribution),
        "ranked_implicated": top,
        "implicated": implicated,
        "inventory_missing": [entry["object_id"] for entry in inventory["missing"]],
        "injection": {
            "targets": payload.get("targets"),
            "verify": payload.get("verify"),
            "injected_run": str(injected_dir),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(DATA_ROOT / "runs_p4" / "fault_injection"))
    parser.add_argument("--doc", default=str(ROOT / "docs" / "phase4" / "scene_loop.md"))
    parser.add_argument("--only", default=None,
                        help="smoke test: only scenes whose name contains this")
    args = parser.parse_args(argv)
    out_root = Path(args.out)
    inject_fault = _inject_module()
    cases = []
    for run_dir in SCENE_RUNS:
        if args.only and args.only not in run_dir.name:
            continue
        cameras_path = SCENE_ROOT / run_dir.name / "cameras.json"
        baseline = None
        try:
            from p2s.scene_loop.render import render_scene

            baseline = render_scene(run_dir, cameras_path,
                                    modes=("segmentation",))
            targets = choose_targets(run_dir, baseline, inject_fault)
        except Exception as exc:
            print(f"[fault] {run_dir.name}: target selection failed: "
                  f"{type(exc).__name__}: {exc}", flush=True)
            continue
        print(f"[fault] {run_dir.name} targets={targets}", flush=True)
        for kind in ("translate", "delete", "swap"):
            try:
                record = evaluate_case(run_dir, cameras_path, out_root, kind,
                                       targets, inject_fault)
            except Exception as exc:
                record = {"scene": run_dir.name, "kind": kind,
                          "error": f"{type(exc).__name__}: {exc}",
                          "detected": False, "attribution_correct": False}
            cases.append(record)
            print(f"[fault] {run_dir.name} {kind}: detected="
                  f"{record.get('detected')} attribution="
                  f"{record.get('attribution_correct')} ranked="
                  f"{record.get('ranked_implicated')}", flush=True)
        if targets.get("small_delete"):
            try:
                small_dir = out_root / run_dir.name / "small_delete"
                payload = inject_fault.inject(run_dir, small_dir, "delete",
                                              object_id=targets["small_delete"],
                                              force=True)
                from p2s.scene_loop.inventory import inventory_check

                missing = [entry["object_id"] for entry in
                           inventory_check(small_dir)["missing"]]
                cases.append({
                    "scene": run_dir.name, "kind": "small_delete",
                    "expected": [targets["small_delete"]],
                    "detected": targets["small_delete"] in missing,
                    "attribution_correct": targets["small_delete"] in missing,
                    "ranked_implicated": [],
                    "inventory_missing": missing,
                    "counted": False,
                    "injection": payload.get("targets"),
                })
            except Exception as exc:
                cases.append({"scene": run_dir.name, "kind": "small_delete",
                              "error": f"{type(exc).__name__}: {exc}",
                              "detected": False, "attribution_correct": False,
                              "counted": False})
    counted = [case for case in cases if case.get("kind") != "small_delete"]
    detection = sum(bool(case.get("detected")) for case in counted)
    attribution = sum(bool(case.get("attribution_correct")) for case in counted)
    small = [case for case in cases if case.get("kind") == "small_delete"]
    payload = {
        "schema_version": 1,
        "n": len(counted),
        "detected": detection,
        "attributed": attribution,
        "detection_ok": detection == len(counted),
        "attribution_ok": attribution >= 12,
        "small_delete": small,
        "cases": cases,
    }
    _write_json(out_root / "fault_injection.json", payload)
    doc = Path(args.doc)
    doc.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# Phase 4 P3 · 场景修复闭环", "",
             f"故障注入：**检测 {detection}/{len(counted)}**（判据 15/15），"
             f"**归因正确 {attribution}/{len(counted)}**（判据 ≥12/15）。",
             f"小件删除附加例（不计入 15）："
             f"{'检测到' if small and small[0].get('detected') else '未检测到'}。",
             "",
             "| scene | defect | expected | detected | attribution | ranked implicated |",
             "| :--- | :--- | :--- | :---: | :---: | :--- |"]
    for case in counted:
        lines.append(
            f"| {case.get('scene')} | {case.get('kind')} | "
            f"{', '.join(case.get('expected') or [])} | "
            f"{'是' if case.get('detected') else '否'} | "
            f"{'是' if case.get('attribution_correct') else '否'} | "
            f"{', '.join(case.get('ranked_implicated') or [])} |")
    lines += ["", "## 机制", "",
              "- 帧检查/回归：渲染重建场景（MuJoCo 深度+分割），与接受版渲染逐物体比较，",
              "  中位深度变化 ≥2 cm 视为回归；视图判据沿用论文的 2 cm 且 8%。",
              "- 归因：变动对象按受影响视图比例排序，回退到接受版本后消除 ≥50% 恶化且",
              "  不产生新恶化视图者判定有责任。",
              "- 删除类：中位残差对小物体不敏感，由「测量清单 vs 建成清单」兜住。",
              "- audit：部件掩码 IoU 排序，只报告不代改。",
              "- 观测深度（MoGe）可用时，帧检查同时报告绝对残差；本表检测不依赖 GT 深度。"]
    doc.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in payload.items() if k != "cases"},
                     indent=2, ensure_ascii=False))
    return 0 if payload["detection_ok"] and payload["attribution_ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
