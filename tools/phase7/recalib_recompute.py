#!/usr/bin/env python3
"""Phase 7 P1: recalibration recompute of the four metric classes (F1).

Runs on genuine delivery runs (box-proxy replay is not accepted) and computes
for the five RoboCasa scenes:

  * C5  - ``scene_scan`` + interaction test + the single unified C5 predicate
          (``p2s.metrics.c5``);
  * D6  - scene-level DINOv3 and SigLIP-2 similarity (rendered vs observed);
  * appearance - Phase 6 ``appearance_v3_eval``口径 (aligned samples, CIELAB
          segmentation, per-geom material gate, brightness/colour/DINOv3);
  * frame check - ``static_audit`` silhouette width + edge readings with the
          existing thresholds (12%, 2 cm, 3 cm, 3 cm).

Three arms (Phase 7 review revision):
  * ``old_input_refit``  - old program structure (p8_scenes_final) refit on the
                           old broken-calibration input (old calibration arm);
  * ``new_input_refit``  - the same old program structures refit on scenes_p3
                           (calibration-isolated arm);
  * ``new_input_primitive`` - measured-box primitive geometry on scenes_p3.
Calibration attribution is only drawn from the two old-program arms; the
primitive arm is reported separately and never mixed into the attribution.

``verify_render_calibration.py`` runs first for new-input arms; outputs go
under a Phase 7 root and sealed Phase 3-6 evidence is read-only.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from pathlib import Path
from typing import Any

os.environ.setdefault("MUJOCO_GL", "egl")

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))
DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))

SCENES = [
    "robocasa_layout02_style01",
    "robocasa_layout04_style03",
    "robocasa_layout05_style05",
    "robocasa_layout07_style07",
    "robocasa_layout09_style09",
]
VIEWS = ["orbit00", "orbit04", "orbit08", "top00"]
ARM_LABELS = {
    "old_input_refit": "旧标定+旧程序重拟合",
    "new_input_refit": "新标定+旧程序重拟合",
    "new_input_primitive": "新标定+新原始几何",
}


def _load_tool(rel_path: str, name: str):
    path = ROOT / rel_path
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _write_json(path: Path, payload: Any) -> None:
    from p2s.io.legacy_guard import write_json

    write_json(path, payload)


def _frame_check(scene: str, run_dir: Path, scene_input: Path) -> dict[str, Any]:
    from p2s.scene_loop import static_audit

    silhouette = static_audit.silhouette_audit(run_dir, scene_input)
    edges = static_audit.edge_readings_audit(run_dir, scene_input)
    return {
        "scene_id": scene,
        "run_dir": str(run_dir),
        "thresholds": {
            "silhouette_width_rel": static_audit.SILHOUETTE_WIDTH_REL_TOL,
            "edge_row_agree_m": static_audit.EDGE_ROW_AGREE_M,
            "edge_intersection_tol_m": static_audit.EDGE_INTERSECTION_TOL_M,
            "face_offset_tol_m": static_audit.FACE_OFFSET_TOL_M,
        },
        "silhouette": {
            "issues": len(silhouette.get("issues") or []),
            "objects_flagged": sorted({entry["object_id"] for entry in
                                       silhouette.get("issues") or []}),
            "entries": silhouette.get("issues") or [],
        },
        "edge_readings": {
            "issues": len(edges.get("issues") or []),
            "objects_flagged": sorted({entry["object_id"] for entry in
                                       edges.get("issues") or []}),
            "entries": edges.get("issues") or [],
        },
    }


def compute_d6(scene: str, run_dir: Path, scene_input: Path,
               out_root: Path) -> dict[str, Any]:
    from p2s.metrics.render_object import save_rgb_views
    from p2s.metrics.similarity import (encode_images,
                                        mean_matched_similarity)
    from p2s.scene_loop.render import render_scene

    cameras_path = scene_input / "cameras.json"
    rendered = render_scene(run_dir, cameras_path, views=VIEWS, modes=("rgb",))
    rendered_paths = save_rgb_views(rendered, out_root / "renders" / scene)
    reference_paths = [str(scene_input / "rgb" / f"{view}.png") for view in VIEWS
                       if (scene_input / "rgb" / f"{view}.png").exists()]
    rendered_list = [rendered_paths[view] for view in VIEWS
                     if view in rendered_paths]
    result: dict[str, Any] = {
        "scene_id": scene, "run_dir": str(run_dir), "views": VIEWS,
        "dinov3": None, "siglip2": None, "errors": [],
    }
    if len(reference_paths) != len(rendered_list) or not reference_paths:
        result["errors"].append("view count mismatch or missing references")
        return result
    for encoder, key in (("dinov3", "dinov3"), ("siglip2", "siglip2")):
        try:
            emb = encode_images(rendered_list, encoder=encoder)
            ref = encode_images(reference_paths, encoder=encoder)
            result[key] = mean_matched_similarity(emb, ref)
        except Exception as exc:
            result["errors"].append(f"{encoder}: {type(exc).__name__}: {exc}")
    return result


def compute_c5(scene: str, run_dir: Path) -> dict[str, Any]:
    import mujoco

    from p2s.metrics.c5 import c5_details
    from p2s.scene.assembly import _fixture_exemptions, _load_free_objects
    from p2s.scene.scan import scene_scan

    xml = run_dir / "scene" / "scene.xml"
    model = mujoco.MjModel.from_xml_path(str(xml))
    names = [mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, i) or ""
             for i in range(model.nbody)]
    objects = sorted({name.split("__", 1)[0] for name in names if "__" in name})
    free = _load_free_objects(run_dir, objects)
    exempt = _fixture_exemptions(objects, free)
    scan = scene_scan(xml, exempt_objects=exempt, free_objects=free)
    interaction_mod = _load_tool("tools/phase3_interaction_test.py",
                                 "phase3_interaction_test")
    interaction = interaction_mod.run(xml, free_objects=free, anchored=False)
    return {
        "scene_id": scene,
        "run_dir": str(run_dir),
        "scan": {key: scan.get(key) for key in (
            "total_pairs", "exempt_pairs", "checked_pairs",
            "penetrating_pairs", "penetrating_pairs_no_exempt",
            "ppen_percent", "ppen_percent_checked", "ppen_percent_no_exempt",
            "max_penetration_m", "max_penetration_all_m", "tol_m",
            "ppen_max_percent", "max_penetration_limit_m", "exempt_by_reason")},
        "interaction": {
            "ok": interaction.get("ok"),
            "joints_checked": interaction.get("joints_checked"),
            "free_bodies_pushed": interaction.get("free_bodies_pushed"),
            "failures": interaction.get("failures"),
        },
        "c5": c5_details(scan, interaction),
    }


def compute_appearance(scene: str, run_dir: Path, scene_input_root: Path,
                       out_root: Path) -> dict[str, Any]:
    tool = _load_tool("tools/phase6/appearance_v3_eval.py",
                      "phase6_appearance_v3_eval")
    return tool.evaluate_scene(
        scene, run_dir, out_root / "appearance",
        scene_input_root=scene_input_root,
        depth_tolerance_m=0.25, fit_lights=False)


def compute_arm(arm: str, run_root: Path, scenes_root: Path,
                out_root: Path, *, skip_d6: bool = False,
                skip_appearance: bool = False,
                skip_frame_check: bool = False) -> dict[str, Any]:
    result: dict[str, Any] = {"c5": {}, "d6": {}, "appearance": {},
                              "frame_check": {}}
    arm_out = out_root / arm
    for scene in SCENES:
        run_dir = run_root / scene
        scene_input = scenes_root / scene
        if not (run_dir / "scene" / "scene.xml").exists():
            result["c5"][scene] = {"scene_id": scene,
                                   "error": "missing scene.xml"}
            continue
        print(f"[recalib] {arm}/{scene}: C5", flush=True)
        result["c5"][scene] = compute_c5(scene, run_dir)
        if not skip_d6:
            print(f"[recalib] {arm}/{scene}: D6", flush=True)
            result["d6"][scene] = compute_d6(scene, run_dir, scene_input,
                                             arm_out)
        if not skip_appearance:
            print(f"[recalib] {arm}/{scene}: appearance", flush=True)
            result["appearance"][scene] = compute_appearance(
                scene, run_dir, scenes_root, arm_out)
        if not skip_frame_check:
            print(f"[recalib] {arm}/{scene}: frame check", flush=True)
            result["frame_check"][scene] = _frame_check(scene, run_dir,
                                                        scene_input)
    _write_json(arm_out / "c5.json", result["c5"])
    _write_json(arm_out / "d6.json", result["d6"])
    _write_json(arm_out / "appearance.json", result["appearance"])
    _write_json(arm_out / "frame_check.json", result["frame_check"])
    return result


def _fmt(value: Any, digits: int = 4) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def write_comparison_doc(path: Path, payload: dict[str, Any]) -> None:
    from p2s.io.legacy_guard import write_text

    arms = payload["arms"]
    arm_order = [name for name in ("old_input_refit", "new_input_refit",
                                   "new_input_primitive") if name in arms]
    lines = [
        "# Phase 7 P1 · 标定代际重算三栏对照（F1，审查修订版）", "",
        "> **三栏口径**：",
        "> 1. **旧标定+旧程序重拟合**（`delivery_refit_old`，输入 `scenes_p3_broken_baseline`，"
        "旧程序结构 `runs_p3/p8_scenes_final` 在同一确定性重拟合流程下）；",
        "> 2. **新标定+旧程序重拟合**（`delivery_refit`，输入 `scenes_p3`，同一旧程序结构+同一"
        "重拟合流程；**标定变量隔离列**）；",
        "> 3. **新标定+新原始几何**（`delivery`，输入 `scenes_p3`，测量盒生成的原始盒/圆柱程序；"
        "**几何类不同，单列说明，不参与标定归因**）。",
        "> **归因规则**：标定效应只从「旧程序两臂」（第 1 栏 vs 第 2 栏，程序结构、重拟合方法与证据"
        "生成流程相同，差异仅为输入标定）的差异得出；第 3 栏单列，不跨几何类归因。旧封存 Phase 3–5"
        " 交付数字保留在 `docs/phase3..6` 与 `runs_p3`（只读），未被改写。",
        "",
        "口径：新输入 = `scenes_p3`（修复后标定输入）；统一 C5 谓词 = "
        "`ppen_percent < 3.0 and checked_pairs > 0 and abs(max_penetration_m) <= 0.05 "
        "and interaction.ok`；所有臂零 Agent 模型调用。",
        "",
        f"- 新输入校准自检：`{payload['calibration'].get('out')}` "
        f"ok={payload['calibration'].get('ok')}",
        f"- 旧输入（损坏基线，仅旧标定臂使用）：`{payload.get('old_scenes_root')}`"
        "（已知缺陷输入，不做校准自检）",
        "",
        "## 1. C5（统一谓词；含免豁免与全对穿透披露）",
        "",
        "| scene | arm | P-Pen% | checked | 最大穿透 m | P-Pen%（no_exempt） | "
        "max_penetration_all m | 交互（joints/free pushed） | C5 | 证据 |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | :--- | :---: | :--- |",
    ]
    for scene in SCENES:
        for arm in arm_order:
            entry = arms[arm]["c5"].get(scene) or {}
            c5 = entry.get("c5") or {}
            scan = entry.get("scan") or {}
            interaction = entry.get("interaction") or {}
            inter_text = (f"{interaction.get('ok')} "
                          f"({interaction.get('joints_checked')}/"
                          f"{interaction.get('free_bodies_pushed')})")
            lines.append(
                f"| {scene} | {ARM_LABELS[arm]} | "
                f"{_fmt(c5.get('ppen_percent'))} | {_fmt(c5.get('checked_pairs'))} | "
                f"{_fmt(c5.get('max_penetration_m'))} | "
                f"{_fmt(scan.get('ppen_percent_no_exempt'))} | "
                f"{_fmt(scan.get('max_penetration_all_m'))} | "
                f"{inter_text} | {_fmt(c5.get('ok'))} | "
                f"`{payload['out_root']}/{arm}/c5.json` |")
    lines += [
        "",
        "**C5 表口径说明**：",
        "- 豁免结构：`_fixture_exemptions` 将非自由物体之间的 fixture–fixture 对全部标记为 "
        "`cross_object_fixture_contact_exempt`（每场景 28 对；理由：盒/原语或简化柜体无法表达 "
        "designed assembly 的台面-柜体/嵌入装配配合；Phase 3 既有约定）。因此 checked 对（约 17 对）"
        "只含自由物体对与自由物体–fixture 对；`ppen_percent`/`max_penetration_m` 按 checked 对计算，"
        "表内同时给出 `ppen_percent_no_exempt` 与 `max_penetration_all_m` 以披露豁免 fixture 对间的"
        "穿透/重叠。",
        "- 交互口径：`interaction` 证据为各臂 `recalib/<arm>/c5.json` 的 `interaction` 字段"
        "（含 `joints_checked`、`free_bodies_pushed`、`ok`）；`scene_report.json` 不含 interaction "
        "字段，不作交互证据指针。`joints_checked = 0` 表示这些场景无门/抽屉关节，"
        "「交互通过」仅指自由体推移 2/2 通过，非门/抽屉开合测试。",
        "",
        "## 2. D6（场景级 DINOv3 / SigLIP-2）",
        "",
        "| scene | arm | 新 DINOv3 | 新 SigLIP-2 | 证据 |",
        "| :--- | :--- | ---: | ---: | :--- |",
    ]
    for scene in SCENES:
        for arm in arm_order:
            entry = arms[arm]["d6"].get(scene) or {}
            lines.append(
                f"| {scene} | {ARM_LABELS[arm]} | "
                f"{_fmt((entry.get('dinov3') or {}).get('mean'))} | "
                f"{_fmt((entry.get('siglip2') or {}).get('mean'))} | "
                f"`{payload['out_root']}/{arm}/d6.json` |")
    lines += [
        "",
        "⚠ D6 绝对数值同样受几何类影响：旧程序两臂（第 1/2 栏）之间可比并用于标定归因；"
        "第 3 栏为原始几何臂，仅单列参考。旧封存 Phase 4 DINOv3 场景列保留在 "
        "`runs_p4/metrics/metrics.json`（只读）。",
        "",
        "## 3. appearance（亮度/色差/DINOv3）",
        "",
        "| scene | arm | 亮度前 | 亮度后 | 色差前 | 色差后 | DINOv3 前→后 | 采纳材质 | 证据 |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | :--- | ---: | :--- |",
    ]
    for scene in SCENES:
        for arm in arm_order:
            entry = arms[arm]["appearance"].get(scene) or {}
            accepted = len(((entry.get("materials") or {}).get("accepted") or {}))
            lines.append(
                f"| {scene} | {ARM_LABELS[arm]} | "
                f"{_fmt(entry.get('brightness_before'))} | "
                f"{_fmt(entry.get('brightness_after'))} | "
                f"{_fmt(entry.get('color_before'))} | "
                f"{_fmt(entry.get('color_after'))} | "
                f"{_fmt(entry.get('dino_before'))}→{_fmt(entry.get('dino_after'))} | "
                f"{accepted} | `{payload['out_root']}/{arm}/appearance.json` |")
    lines += [
        "",
        "## 4. frame check（轮廓宽度 12% / 边缘行 2 cm / 射线交会 3 cm / 面偏移 3 cm）",
        "",
        "| scene | arm | silhouette issues | edge issues | 证据 |",
        "| :--- | :--- | ---: | ---: | :--- |",
    ]
    for scene in SCENES:
        for arm in arm_order:
            entry = arms[arm]["frame_check"].get(scene) or {}
            lines.append(
                f"| {scene} | {ARM_LABELS[arm]} | "
                f"{entry.get('silhouette', {}).get('issues', '—')} | "
                f"{entry.get('edge_readings', {}).get('issues', '—')} | "
                f"`{payload['out_root']}/{arm}/frame_check.json` |")
    lines += [
        "",
        "## 5. 标定归因与局限",
        "",
        "- **标定变量隔离**：第 1 栏与第 2 栏使用同一旧程序结构（`runs_p3/p8_scenes_final`）、"
        "同一证据生成流程与同一确定性重拟合配置（`configs/optimizer.det.yaml`），仅输入标定不同；"
        "标定效应 = 两栏差值。第 3 栏为原始几何臂（单盒/圆柱原语），几何类不同，"
        "不参与标定归因（用户确认口径 (a)）。",
        "- 各臂对无旧程序的物体使用测量盒原始几何补位（逐物体 `structure_source` 记录于"
        "交付 summary）；旧程序结构未被修改，仅重拟合参数默认值与位姿并重新构建。",
        "- 旧程序重拟合的 fit 状态披露：42 个旧程序 + 8 个补位物体中，绝大多数旧程序 fit "
        "`admitted` 为 false 或 `kept_initial`（41 次 fit 中仅约 4 次 admitted、部分 fit "
        "失败保持初始位姿），说明标定效应主要来自测量/位姿输入差异，拟合参数多数保持初值；"
        "逐物体 fit 记录见 `runs_p7/p1/delivery_refit_summary.json` 与 "
        "`runs_p7/p1/delivery_refit_old_summary.json`。",
        "- 部分旧程序结构在重建时 physics validation=False（旧结构拓扑/自交等问题，object.xml "
        "仍已导出并参与扫描）；逐场景 `built.validated` 记录见 `delivery_refit` 与 "
        "`delivery_refit_old` 的 `delivery_summary.json`。",
        "- 新代际四类指标只认真实交付运行产物；box-proxy replay 的数字不进入本表。",
        "- fixture 保真重试结果见 `docs/phase7/fixture_fidelity_p7.md`（硬门禁通过、软 60% 未达如实）。",
    ]
    write_text(path, "\n".join(lines) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-root",
                        default=str(DATA_ROOT / "runs_p7" / "p1" / "delivery"))
    parser.add_argument("--refit-run-root",
                        default=str(DATA_ROOT / "runs_p7" / "p1"
                                    / "delivery_refit"))
    parser.add_argument("--old-refit-run-root",
                        default=str(DATA_ROOT / "runs_p7" / "p1"
                                    / "delivery_refit_old"))
    parser.add_argument("--scenes-root", default=str(DATA_ROOT / "scenes_p3"))
    parser.add_argument("--old-scenes-root",
                        default=str(DATA_ROOT / "scenes_p3_broken_baseline"))
    parser.add_argument("--out",
                        default=str(DATA_ROOT / "runs_p7" / "p1" / "recalib"))
    parser.add_argument("--doc",
                        default=str(ROOT / "docs" / "phase7"
                                    / "recalib_comparison.md"))
    parser.add_argument("--skip-calibration-check", action="store_true")
    parser.add_argument("--skip-appearance", action="store_true")
    parser.add_argument("--skip-frame-check", action="store_true")
    parser.add_argument("--skip-d6", action="store_true")
    parser.add_argument("--fixture-eval", action="store_true")
    parser.add_argument("--doc-only", action="store_true")
    args = parser.parse_args(argv)
    from p2s.io.legacy_guard import assert_writable, write_json

    out_root = assert_writable(Path(args.out))
    out_root.mkdir(parents=True, exist_ok=True)
    if args.doc_only:
        payload = json.loads((out_root / "recompute_summary.json")
                             .read_text(encoding="utf-8"))
        write_comparison_doc(Path(args.doc), payload)
        print(json.dumps({"doc": args.doc}, ensure_ascii=False))
        return 0
    scenes_root = Path(args.scenes_root)
    old_scenes_root = Path(args.old_scenes_root)
    calibration: dict[str, Any] = {"ok": True, "skipped": True, "out": None}
    if not args.skip_calibration_check:
        from tools.phase7.calibration_preflight import ensure_calibration

        calibration = ensure_calibration(out_root, scenes_root=scenes_root)
        if not calibration.get("ok"):
            print(json.dumps({"ok": False, "calibration": calibration},
                             indent=2))
            return 1
    arm_roots = {
        "new_input_primitive": (Path(args.run_root), scenes_root),
        "new_input_refit": (Path(args.refit_run_root), scenes_root),
        "old_input_refit": (Path(args.old_refit_run_root), old_scenes_root),
    }
    arms: dict[str, Any] = {}
    for arm, (run_root, input_root) in arm_roots.items():
        if not any((run_root / scene / "scene" / "scene.xml").exists()
                   for scene in SCENES):
            print(f"[recalib] arm {arm} missing under {run_root}; skipped",
                  flush=True)
            continue
        print(f"[recalib] arm {arm}: recomputing ({run_root})", flush=True)
        arms[arm] = compute_arm(
            arm, run_root, input_root, out_root,
            skip_d6=args.skip_d6, skip_appearance=args.skip_appearance,
            skip_frame_check=args.skip_frame_check)
    fixture_eval: dict[str, Any] = {}
    if args.fixture_eval:
        tool = _load_tool("tools/phase6/fixture_fidelity_eval.py",
                          "phase6_fixture_fidelity_eval")
        out_path = out_root / "fixture_fidelity.json"
        rc = tool.main(["--run-root", str(args.run_root),
                        "--out", str(out_path)])
        fixture_eval = {"returncode": rc, "out": str(out_path)}
    payload = {
        "schema_version": 2,
        "scenes_root": str(scenes_root),
        "old_scenes_root": str(old_scenes_root),
        "run_roots": {arm: str(root) for arm, (root, _) in arm_roots.items()},
        "out_root": str(out_root),
        "calibration": calibration,
        "arms": arms,
        "fixture_eval": fixture_eval,
    }
    write_json(out_root / "recompute_summary.json", payload)
    write_comparison_doc(Path(args.doc), payload)
    print(json.dumps({
        "arms": list(arms),
        "c5": {arm: {scene: (arms[arm]["c5"].get(scene) or {}).get(
            "c5", {}).get("ok") for scene in SCENES} for arm in arms},
        "fixture_eval": fixture_eval,
        "out": str(out_root),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
