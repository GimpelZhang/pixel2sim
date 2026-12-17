#!/usr/bin/env python3
"""Phase 7 P1: recalibration recompute of the four metric classes (F1).

Runs on a **genuine delivery run** (``build_delivery_run.py`` output; the
box-proxy replay is not accepted) and recomputes, for the five RoboCasa
scenes:

  * C5  - ``scene_scan`` + interaction test + the single unified C5 predicate
          (``p2s.metrics.c5``);
  * D6  - scene-level DINOv3 and SigLIP-2 similarity (rendered vs observed);
  * appearance - Phase 6 ``appearance_v3_eval``口径 (aligned samples, CIELAB
          segmentation, per-geom material gate, brightness/colour/DINOv3);
  * frame check - ``static_audit`` silhouette width + edge readings with the
          existing thresholds (12%, 2 cm, 3 cm, 3 cm).

``verify_render_calibration.py`` runs first (mandatory preflight) and all
outputs go under a Phase 7 root; sealed Phase 3-6 evidence is read-only.  The
dual-generation comparison doc pairs each new value with the old-calibration
column loaded read-only from the sealed evidence files.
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
OLD_DELIVERED_RUNS = {
    "robocasa_layout02_style01": DATA_ROOT / "runs_p3" / "p8_scene_relax"
    / "robocasa_layout02_style01",
    "robocasa_layout04_style03": DATA_ROOT / "runs_p3" / "p8_scenes_relax4"
    / "robocasa_layout04_style03",
    "robocasa_layout05_style05": DATA_ROOT / "runs_p3" / "p8_scenes_relax4"
    / "robocasa_layout05_style05",
    "robocasa_layout07_style07": DATA_ROOT / "runs_p3" / "p8_scenes_relax79"
    / "robocasa_layout07_style07",
    "robocasa_layout09_style09": DATA_ROOT / "runs_p3" / "p8_scenes_relax79"
    / "robocasa_layout09_style09",
}
OLD_APPEARANCE = DATA_ROOT / "runs_p4" / "appearance" / "appearance.json"
OLD_AUDIT = DATA_ROOT / "runs_p5" / "static_audit" / "audit_eval_phase3.json"
OLD_METRICS = DATA_ROOT / "runs_p4" / "metrics" / "metrics.json"
VIEWS = ["orbit00", "orbit04", "orbit08", "top00"]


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
    result = tool.evaluate_scene(
        scene, run_dir, out_root / "appearance",
        scene_input_root=scene_input_root,
        depth_tolerance_m=0.25, fit_lights=False)
    return result


def load_old_columns() -> dict[str, Any]:
    from p2s.metrics.c5 import c5_from_scan

    old: dict[str, Any] = {"c5": {}, "appearance": {}, "frame_check": {},
                           "d6": {}}
    appearance = {}
    if OLD_APPEARANCE.exists():
        try:
            data = json.loads(OLD_APPEARANCE.read_text(encoding="utf-8"))
            appearance = {item["scene_id"]: item
                          for item in data.get("scenes") or []}
        except (OSError, ValueError):
            appearance = {}
    audit = {}
    if OLD_AUDIT.exists():
        try:
            data = json.loads(OLD_AUDIT.read_text(encoding="utf-8"))
            audit = {item["scene_id"]: item
                     for item in data.get("scenes") or []}
        except (OSError, ValueError):
            audit = {}
    metrics = {}
    if OLD_METRICS.exists():
        try:
            data = json.loads(OLD_METRICS.read_text(encoding="utf-8"))
            metrics = {item["scene_id"]: item
                       for item in data.get("scenes") or []}
        except (OSError, ValueError):
            metrics = {}
    for scene in SCENES:
        run_dir = OLD_DELIVERED_RUNS[scene]
        report_path = run_dir / "scene" / "scene_report.json"
        interaction_path = run_dir / "scene" / "interaction_report.json"
        entry: dict[str, Any] = {
            "run_dir": str(run_dir), "input_generation": "old_calibration",
        }
        if report_path.exists():
            try:
                report = json.loads(report_path.read_text(encoding="utf-8"))
                scan = report.get("scan") or {}
                interaction = (json.loads(interaction_path.read_text(
                    encoding="utf-8")) if interaction_path.exists() else {})
                entry.update({
                    "ppen_percent": scan.get("ppen_percent"),
                    "checked_pairs": scan.get("checked_pairs"),
                    "max_penetration_m": scan.get("max_penetration_m"),
                    "interaction_ok": interaction.get("ok"),
                    "c5_ok_unified": c5_from_scan(scan, interaction),
                    "evidence": str(report_path),
                })
            except (OSError, ValueError) as exc:
                entry["error"] = f"{type(exc).__name__}: {exc}"
        old["c5"][scene] = entry
        if scene in appearance:
            item = appearance[scene]
            old["appearance"][scene] = {
                "brightness_before": item.get("brightness_before"),
                "brightness_after": item.get("brightness_after"),
                "color_before": item.get("color_before"),
                "color_after": item.get("color_after"),
                "dino_before": item.get("dino_before"),
                "dino_after": item.get("dino_after"),
                "evidence": str(OLD_APPEARANCE),
            }
        if scene in audit:
            item = audit[scene]
            old["frame_check"][scene] = {
                "silhouette_issues": (item.get("silhouette") or {}).get("issues"),
                "edge_issues": (item.get("edge_readings") or {}).get("issues"),
                "evidence": str(OLD_AUDIT),
            }
        if scene in metrics:
            item = metrics[scene]
            old["d6"][scene] = {
                "dinov3": (item.get("similarity") or {}).get("mean"),
                "siglip2": None,
                "note": "old generation has scene DINOv3 only (SigLIP-2 was object-level)",
                "evidence": str(OLD_METRICS),
            }
    return old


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

    old = payload["old_generation"]
    new = payload["new_generation"]
    lines = [
        "# Phase 7 P1 · 标定代际重算双栏对照（F1）",
        "",
        "口径：新代际 = `scenes_p3`（修复后标定输入）上重建的真实交付运行"
        "（`runs_p7/p1/delivery`，零 Agent 模型调用；程序中物体几何/掩码/深度/对齐样本齐备）。"
        "旧代际 = Phase 3–5 在旧标定输入上的封存证据（只读引用，旧表不改写）。",
        "",
        f"- 输入：`{payload['scenes_root']}`（新） vs "
        f"`{payload['old_generation'].get('evidence_root', 'runs_p3/…')}`（旧）",
        f"- 校准自检：`{payload['calibration']['out']}` ok={payload['calibration']['ok']}",
        f"- 统一 C5 谓词：`ppen_percent < 3.0 and checked_pairs > 0 and "
        "abs(max_penetration_m) <= 0.05 and interaction.ok`",
        "",
        "## 1. C5（统一谓词）",
        "",
        "| scene | 旧 P-Pen% | 旧最大穿透 m | 旧 C5 | 新 P-Pen% | 新 checked | 新最大穿透 m | 新交互 | 新 C5 | 新证据 |",
        "| :--- | ---: | ---: | :---: | ---: | ---: | ---: | :---: | :---: | :--- |",
    ]
    for scene in SCENES:
        o = old["c5"].get(scene, {})
        n = new["c5"].get(scene, {})
        c5 = n.get("c5") or {}
        lines.append(
            f"| {scene} | {_fmt(o.get('ppen_percent'))} | "
            f"{_fmt(o.get('max_penetration_m'))} | {_fmt(o.get('c5_ok_unified'))} | "
            f"{_fmt(c5.get('ppen_percent'))} | {_fmt(c5.get('checked_pairs'))} | "
            f"{_fmt(c5.get('max_penetration_m'))} | {_fmt(c5.get('interaction_ok'))} | "
            f"{_fmt(c5.get('ok'))} | `{n.get('run_dir')}/scene/scene_report.json` |")
    lines += [
        "",
        "## 2. D6（场景级 DINOv3 / SigLIP-2）",
        "",
        "| scene | 旧 DINOv3 | 旧 SigLIP-2 | 新 DINOv3 | 新 SigLIP-2 | 新证据 |",
        "| :--- | ---: | ---: | ---: | ---: | :--- |",
    ]
    for scene in SCENES:
        o = old["d6"].get(scene, {})
        n = new["d6"].get(scene, {})
        lines.append(
            f"| {scene} | {_fmt(o.get('dinov3'))} | "
            f"{_fmt(o.get('siglip2')) if o.get('siglip2') is not None else '—（旧代际未算场景级）'} | "
            f"{_fmt((n.get('dinov3') or {}).get('mean'))} | "
            f"{_fmt((n.get('siglip2') or {}).get('mean'))} | "
            f"`{payload['out_root']}/d6.json` |")
    lines += [
        "",
        "对象级 D6（20 测试物体）不消费 `scenes_p3`（证据来自 `testset_p3`），"
        "按输入消费面清单不属重算范围；如需同口径复核由 `tools/phase5/metrics_v2_eval.py`"
        "参数化入口复跑。",
        "",
        "## 3. appearance（亮度/色差/DINOv3）",
        "",
        "| scene | 旧亮度前 | 旧亮度后 | 新亮度前 | 新亮度后 | 旧色差前 | 旧色差后 | 新色差前 | 新色差后 | 旧 DINOv3 前→后 | 新 DINOv3 前→后 | 新材质采纳 |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- | :--- | ---: |",
    ]
    for scene in SCENES:
        o = old["appearance"].get(scene, {})
        n = new["appearance"].get(scene, {})
        accepted = len(((n.get("materials") or {}).get("accepted") or {}))
        lines.append(
            f"| {scene} | {_fmt(o.get('brightness_before'))} | "
            f"{_fmt(o.get('brightness_after'))} | "
            f"{_fmt(n.get('brightness_before'))} | {_fmt(n.get('brightness_after'))} | "
            f"{_fmt(o.get('color_before'))} | {_fmt(o.get('color_after'))} | "
            f"{_fmt(n.get('color_before'))} | {_fmt(n.get('color_after'))} | "
            f"{_fmt(o.get('dino_before'))}→{_fmt(o.get('dino_after'))} | "
            f"{_fmt(n.get('dino_before'))}→{_fmt(n.get('dino_after'))} | "
            f"{accepted} |")
    lines += [
        "",
        "## 4. frame check（轮廓宽度 12% / 边缘行 2 cm / 射线交会 3 cm / 面偏移 3 cm）",
        "",
        "| scene | 旧 silhouette issues | 旧 edge issues | 新 silhouette issues | 新 edge issues | 新证据 |",
        "| :--- | ---: | ---: | ---: | ---: | :--- |",
    ]
    for scene in SCENES:
        o = old["frame_check"].get(scene, {})
        n = new["frame_check"].get(scene, {})
        lines.append(
            f"| {scene} | {_fmt(o.get('silhouette_issues'))} | "
            f"{_fmt(o.get('edge_issues'))} | "
            f"{n.get('silhouette', {}).get('issues', '—')} | "
            f"{n.get('edge_readings', {}).get('issues', '—')} | "
            f"`{payload['out_root']}/frame_check.json` |")
    lines += [
        "",
        "## 5. 说明",
        "",
        "- 旧代际列只读引用封存证据（`runs_p3/…/scene_report.json`、"
        "`runs_p4/appearance/appearance.json`、`runs_p4/metrics/metrics.json`、"
        "`runs_p5/static_audit/audit_eval_phase3.json`），未改写旧文档数字。",
        "- 新代际四类指标只认真实交付运行产物；box-proxy replay 的数字不进入本表。",
        "- 旧代际 DINOv3 场景列取自 Phase 4 metrics 表；Phase 6 P4 的 appearance"
        " 在新标定输入 + P1 fixed replay 上的软指标结果见 `docs/phase6/appearance_v3.md`，"
        "为框体几何上的单列重评，不替代本表真实交付运行数字。",
    ]
    write_text(path, "\n".join(lines) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-root",
                        default=str(DATA_ROOT / "runs_p7" / "p1" / "delivery"))
    parser.add_argument("--scenes-root", default=str(DATA_ROOT / "scenes_p3"))
    parser.add_argument("--out",
                        default=str(DATA_ROOT / "runs_p7" / "p1" / "recalib"))
    parser.add_argument("--doc",
                        default=str(ROOT / "docs" / "phase7"
                                    / "recalib_comparison.md"))
    parser.add_argument("--skip-calibration-check", action="store_true",
                        help="only for unit/debug runs; production always checks")
    parser.add_argument("--skip-appearance", action="store_true")
    parser.add_argument("--skip-frame-check", action="store_true")
    parser.add_argument("--skip-d6", action="store_true")
    parser.add_argument("--fixture-eval", action="store_true",
                        help="also run fixture_fidelity_eval on the run root")
    args = parser.parse_args(argv)
    from p2s.io.legacy_guard import assert_writable, write_json

    out_root = assert_writable(Path(args.out))
    out_root.mkdir(parents=True, exist_ok=True)
    scenes_root = Path(args.scenes_root)
    calibration: dict[str, Any] = {"ok": True, "skipped": True, "out": None}
    if not args.skip_calibration_check:
        from tools.phase7.calibration_preflight import ensure_calibration

        calibration = ensure_calibration(out_root,
                                         scenes_root=scenes_root)
        if not calibration.get("ok"):
            print(json.dumps({"ok": False, "calibration": calibration},
                             indent=2))
            return 1
    run_root = Path(args.run_root)
    new: dict[str, Any] = {"c5": {}, "d6": {}, "appearance": {},
                           "frame_check": {}}
    for scene in SCENES:
        run_dir = run_root / scene
        scene_input = scenes_root / scene
        if not (run_dir / "scene" / "scene.xml").exists():
            new["c5"][scene] = {"scene_id": scene, "error": "missing scene.xml"}
            continue
        print(f"[recalib] {scene}: C5", flush=True)
        new["c5"][scene] = compute_c5(scene, run_dir)
        if not args.skip_d6:
            print(f"[recalib] {scene}: D6", flush=True)
            new["d6"][scene] = compute_d6(scene, run_dir, scene_input,
                                          out_root)
        if not args.skip_appearance:
            print(f"[recalib] {scene}: appearance", flush=True)
            new["appearance"][scene] = compute_appearance(
                scene, run_dir, scenes_root, out_root)
        if not args.skip_frame_check:
            print(f"[recalib] {scene}: frame check", flush=True)
            new["frame_check"][scene] = _frame_check(scene, run_dir,
                                                     scene_input)
    write_json(out_root / "c5.json", new["c5"])
    write_json(out_root / "d6.json", new["d6"])
    write_json(out_root / "appearance.json", new["appearance"])
    write_json(out_root / "frame_check.json", new["frame_check"])
    fixture_eval: dict[str, Any] = {}
    if args.fixture_eval:
        tool = _load_tool("tools/phase6/fixture_fidelity_eval.py",
                          "phase6_fixture_fidelity_eval")
        out_path = out_root / "fixture_fidelity.json"
        rc = tool.main(["--run-root", str(run_root), "--out", str(out_path)])
        fixture_eval = {"returncode": rc, "out": str(out_path)}
    old = load_old_columns()
    old["evidence_root"] = str(DATA_ROOT / "runs_p3")
    payload = {
        "schema_version": 1,
        "scenes_root": str(scenes_root),
        "run_root": str(run_root),
        "out_root": str(out_root),
        "calibration": calibration,
        "new_generation": new,
        "old_generation": old,
        "fixture_eval": fixture_eval,
    }
    write_json(out_root / "recompute_summary.json", payload)
    write_comparison_doc(Path(args.doc), payload)
    print(json.dumps({
        "c5": {scene: (new["c5"].get(scene) or {}).get("c5", {}).get("ok")
               for scene in SCENES},
        "fixture_eval": fixture_eval,
        "out": str(out_root),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
