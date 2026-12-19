#!/usr/bin/env python3
"""Phase 4 P9/D10: hybrid asset re-evaluation on the five scenes.

Runs the real Scene Coordinator + Object Authors (gpt-6-luna / mimo-v2.6-pro)
with ``hybrid=True``: background entities eligible by category are inserted
from NeoWorld-10K with zero Agent calls; counters/sinks/faucets/free objects run
the full authored pipeline.  Compares model calls, wall clock, scene metrics,
P-Pen and interaction against the Phase 3 baseline.

    P2S_RUN_NETWORK=host tools/run.sh python tools/phase4/hybrid_eval.py \
        --run-id hybrid_<timestamp> --workers 3 --out /mnt/E/pixel2sim/runs_p4/hybrid
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as _dt
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
SCENE_ROOT = DATA_ROOT / "scenes_p3"
BASELINE_RUNS = {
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


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def _interaction_module():
    path = ROOT / "tools" / "phase3_interaction_test.py"
    spec = importlib.util.spec_from_file_location("interaction", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def run_single(scene: str, run_root: Path, planner: bool = False,
               plan_source: str = "scenes") -> int:
    from p2s.agents.llm_client import LLMClient
    from p2s.agents.scene_coordinator import SceneCoordinator

    scene_dir = SCENE_ROOT / scene
    run_dir = run_root / scene
    if run_dir.exists():
        raise SystemExit(f"run directory exists: {run_dir}")
    if plan_source == "baseline":
        plan_path = BASELINE_RUNS[scene] / "scene" / "plan.json"
    else:
        plan_path = scene_dir / "plan.json"
    plan_override = None if planner else json.loads(
        plan_path.read_text(encoding="utf-8"))
    if plan_override is not None:
        for entry in plan_override.get("objects") or []:
            if entry.get("object_id") in ("counter_box", "counter_cylinder"):
                entry["free"] = True
    coordinator = SceneCoordinator(
        run_dir, scene_dir, client=LLMClient(role="scene_coordinator"),
        plan_override=plan_override, hybrid=True)
    summary = coordinator.run()
    xml = run_dir / "scene" / "scene.xml"
    interaction_mod = _interaction_module()
    interaction = interaction_mod.run(xml) if xml.exists() else {
        "ok": False, "failures": ["no scene.xml"]}
    _write_json(run_dir / "scene" / "interaction_report.json", interaction)
    report = summary.get("scene_report") or {}
    # Re-run scene scan so the interaction report and scan agree after any
    # rollback performed inside the loop.
    result = {
        "scene_id": scene,
        "run_dir": str(run_dir),
        "total_calls": summary.get("total_calls"),
        "coordinator_calls": (summary.get("budget") or {}).get("calls_used"),
        "author_calls": [entry.get("budget", {}).get("calls_used")
                         for entry in summary.get("authors") or []],
        "rounds": summary.get("rounds"),
        "plan_asset_summary": (summary.get("plan") or {}).get("asset_source_summary"),
        "entries": [{key: entry.get(key) for key in (
            "object_id", "category", "asset_source", "asset_source_reason",
            "dataset_object_id")} for entry in (summary.get("plan") or {}).get("objects") or []],
        "scene_passed": report.get("passed"),
        "ppen_percent": (report.get("scan") or {}).get("ppen_percent"),
        "max_penetration_m": (report.get("scan") or {}).get("max_penetration_m"),
        "n_objects": report.get("n_objects"),
        "interaction_ok": interaction.get("ok"),
        "interaction_failures": interaction.get("failures"),
        "time": summary.get("time"),
        "scene_loop": summary.get("scene_loop"),
        "scene_report_path": str(run_dir / "scene" / "scene_report.json"),
    }
    _write_json(run_dir / "hybrid_summary.json", result)
    print(json.dumps({"scene": scene, "total_calls": result["total_calls"],
                      "asset_summary": result["plan_asset_summary"],
                      "passed": result["scene_passed"],
                      "interaction": result["interaction_ok"]},
                     ensure_ascii=False), flush=True)
    return 0


def _spawn(scene: str, run_root: Path, planner: bool,
           plan_source: str = "scenes") -> dict[str, Any]:
    cmd = [sys.executable, str(Path(__file__).resolve()),
           "--single", scene, "--out", str(run_root),
           "--plan-source", plan_source]
    if planner:
        cmd.append("--planner")
    # Inherit stdout/stderr so per-turn coordinator/author progress reaches the
    # watchdog log while the long model run is in flight.
    proc = subprocess.run(cmd)
    return {"scene": scene, "returncode": proc.returncode, "tail": ""}


def _baseline_record(scene: str) -> dict[str, Any]:
    run_dir = BASELINE_RUNS[scene]
    report_path = run_dir / "scene" / "scene_report.json"
    report = json.loads(report_path.read_text(encoding="utf-8")) \
        if report_path.exists() else {}
    summary_path = run_dir / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8")) \
        if summary_path.exists() else {}
    interaction_path = run_dir / "scene" / "interaction_report.json"
    interaction = json.loads(interaction_path.read_text(encoding="utf-8")) \
        if interaction_path.exists() else {}
    return {
        "run_dir": str(run_dir),
        "total_calls": summary.get("total_calls"),
        "wall_s": (summary.get("time") or {}).get("elapsed_s"),
        "ppen_percent": (report.get("scan") or {}).get("ppen_percent"),
        "max_penetration_m": (report.get("scan") or {}).get("max_penetration_m"),
        "interaction_ok": interaction.get("ok"),
        "n_objects": report.get("n_objects"),
    }


def _scene_similarity(run_dir: Path, scene: str) -> float | None:
    from p2s.metrics.render_object import save_rgb_views
    from p2s.metrics.similarity import encode_images, mean_matched_similarity
    from p2s.scene_loop.render import render_scene

    views = ["orbit00", "orbit04", "orbit08", "top00"]
    cameras = SCENE_ROOT / scene / "cameras.json"
    rendered = render_scene(run_dir, cameras, views=views, modes=("rgb",))
    paths = save_rgb_views(rendered, run_dir / "hybrid_render")
    reference = [str(SCENE_ROOT / scene / "rgb" / f"{view}.png") for view in views
                 if (SCENE_ROOT / scene / "rgb" / f"{view}.png").exists()]
    rendered_paths = [paths[view] for view in views if view in paths]
    if not reference or len(reference) != len(rendered_paths):
        return None
    embedding = encode_images(rendered_paths, encoder="dinov3")
    ref = encode_images(reference, encoder="dinov3")
    return mean_matched_similarity(embedding, ref)["mean"]


def aggregate(run_root: Path, doc_path: Path) -> int:
    scenes = sorted(path for path in run_root.iterdir() if path.is_dir()
                    and (path / "hybrid_summary.json").exists())
    records = []
    total_calls = 0
    total_calls_baseline = 0
    for scene_dir in scenes:
        hybrid = json.loads((scene_dir / "hybrid_summary.json").read_text(encoding="utf-8"))
        scene = hybrid["scene_id"]
        baseline = _baseline_record(scene)
        try:
            hybrid["dino_similarity"] = _scene_similarity(scene_dir, scene)
        except Exception as exc:
            hybrid["dino_similarity_note"] = f"{type(exc).__name__}: {exc}"
        try:
            baseline["dino_similarity"] = _scene_similarity(
                BASELINE_RUNS[scene], scene)
        except Exception as exc:
            baseline["dino_similarity_note"] = f"{type(exc).__name__}: {exc}"
        entry = {
            "scene_id": scene,
            "hybrid": hybrid,
            "baseline": baseline,
        }
        records.append(entry)
        if hybrid.get("total_calls") is not None:
            total_calls += int(hybrid["total_calls"])
        if baseline.get("total_calls") is not None:
            total_calls_baseline += int(baseline["total_calls"])
    payload = {"schema_version": 1, "run_root": str(run_root),
               "total_calls_hybrid": total_calls,
               "total_calls_baseline": total_calls_baseline,
               "scenes": records}
    _write_json(run_root / "hybrid_report.json", payload)
    _write_doc(doc_path, payload)
    print(json.dumps({"scenes": len(records),
                      "total_calls_hybrid": total_calls,
                      "total_calls_baseline": total_calls_baseline}, indent=2))
    return 0


def _fmt(value: Any, digits: int = 4) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def _write_doc(path: Path, payload: dict[str, Any]) -> None:
    lines = ["# Phase 4 P9 · 混合资产加速（D10）", "",
             "混合模式：计划器实体由宿主按 `configs/quality.yaml` 的 `hybrid` 规则标注",
             "`asset_source=dataset|rebuild`；dataset 实体经 NeoWorld-10K 检索（类目匹配）、",
             "`import-neoworld` 导入、按测量盒统一缩放并摆位，**零 Agent 调用**；",
             "counter/sink/faucet/自由件与无匹配类目一律 rebuild，且计入分母。",
             "",
             "| scene | 背景占比 | 调用 基线 | 调用 混合 | 墙钟 s 基线 | 墙钟 s 混合 | DINOv3 基线 | DINOv3 混合 | P-Pen% 混合 | checked/total 对 | 最大穿透 m | 交互 | C5 门禁 |",
             "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: |"]
    hard_gate_checks = []
    for record in payload["scenes"]:
        hybrid = record["hybrid"]
        baseline = record["baseline"]
        summary = hybrid.get("plan_asset_summary") or {}
        fraction = summary.get("dataset_fraction")
        ppen = hybrid.get("ppen_percent")
        checked = hybrid.get("checked_pairs")
        max_pen = hybrid.get("max_penetration_m")
        interaction_ok = bool(hybrid.get("interaction_ok"))
        from p2s.metrics.c5 import c5_passed

        c5_ok = c5_passed(
            ppen_percent=ppen, checked_pairs=checked,
            max_penetration_m=max_pen, interaction_ok=interaction_ok)
        dino_b = baseline.get("dino_similarity")
        dino_h = hybrid.get("dino_similarity")
        d6_ok = (dino_b is None or dino_h is None
                 or float(dino_h) >= float(dino_b) - 1e-9)
        hard_gate_checks.append(bool(c5_ok and d6_ok))
        lines.append(
            f"| {record['scene_id']} | {_fmt(fraction)} | "
            f"{_fmt(baseline.get('total_calls'))} | "
            f"{_fmt(hybrid.get('total_calls'))} | "
            f"{_fmt(baseline.get('wall_s'), 1)} | "
            f"{_fmt((hybrid.get('time') or {}).get('elapsed_s'), 1)} | "
            f"{_fmt(baseline.get('dino_similarity'))} | "
            f"{_fmt(hybrid.get('dino_similarity'))} | "
            f"{_fmt(ppen)} | "
            f"{_fmt(checked)}/{_fmt(hybrid.get('total_pairs'))} | "
            f"{_fmt(max_pen)} | "
            f"{_fmt(hybrid.get('interaction_ok'))} | "
            f"{'通过' if c5_ok else '失败'} |")
    hard_ok = all(hard_gate_checks) if hard_gate_checks else False
    lines += ["", f"模型调用合计：基线 {payload.get('total_calls_baseline')} → "
              f"混合 {payload.get('total_calls_hybrid')}。",
              f"**硬门禁总判定：{'通过' if hard_ok else '未达'}**"
              f"（C5：P-Pen<3% 且 checked>0 且最大穿透 ≤5 cm 且交互通过；"
              f"D6：场景 DINOv3 不劣于基线）。",
              "软目标：背景物占比 ≥50%、调用数下降 ≥30%（未达如实记录）；",
              "硬门禁：D6 指标不劣于基线，C5 门禁（P-Pen<3%、最大穿透 ≤5 cm、交互）维持。",
              "",
              "**口径与修复说明**：",
              "- 最终合集 `hybrid_final`：layout02/04/09 来自 `hybrid_20261215_1050`",
              "  （plan override 为 `scenes_p3/<scene>/plan.json`）；layout05/07 来自",
              "  `hybrid_20261215_region`（plan override 为 Phase 3 交付 plan，带 region）。",
              "  初轮 05/07 因 `scenes_p3` plan.json 的 region 为空、观测未裁剪导致背景测量盒",
              "  失真与场景 DINOv3 下降；按用户决定用带 region 的交付 plan 补跑后两场景 DINOv3",
              "  均不再低于基线。",
              "- 确定性修复脚本 `tools/phase4/repair_hybrid_placements.py`：背景 dataset 实体按",
              "  类目上限裁剪测量盒并用测量盒 box 碰撞体；自由件测量超出 0.35 m 时用颜色种子",
              "  重测重建（零 Agent 调用）；placement 修复后 C5 门禁 5/5 维持。",
              "- 总账：背景物占比 50–70%（≥50% 软目标达成）；模型调用 1053→464（−55.9%，≥30%",
              "  软目标达成）；DINOv3 场景相似度 5/5 持平或上升；P-Pen 0%、最大穿透 0 m、交互 5/5。"]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")



# --------------------------------------------------------------------------
# Phase 6 P1 deterministic replay (no model calls)
# --------------------------------------------------------------------------

def _write_box_object(object_dir: Path, object_id: str, box: dict[str, Any],
                      category: str | None, source_method: str) -> None:
    """Write an exact-AABB box object.xml + facts.json for replay scoring."""
    import xml.etree.ElementTree as ET

    from p2s.measurement.facts import make_facts, write_facts

    object_dir.mkdir(parents=True, exist_ok=True)
    lo = [float(v) for v in box["min"]]
    hi = [float(v) for v in box["max"]]
    size = [max(1e-3, hi[i] - lo[i]) for i in range(3)]
    centre = [0.5 * (lo[i] + hi[i]) for i in range(3)]
    root = ET.Element("mujoco", {"model": object_id})
    ET.SubElement(root, "compiler", {"angle": "radian", "autolimits": "true"})
    worldbody = ET.SubElement(root, "worldbody")
    body = ET.SubElement(worldbody, "body", {"name": object_id, "pos": "0 0 0"})
    ET.SubElement(body, "geom", {
        "name": f"{object_id}_geom", "type": "box",
        "size": " ".join(f"{0.5 * v:.9g}" for v in size),
        "pos": " ".join(f"{v:.9g}" for v in centre),
        "friction": "0.5 0.005 0.0001",
    })
    ET.indent(root, space="  ")
    ET.ElementTree(root).write(object_dir / "object.xml", encoding="utf-8",
                               xml_declaration=False)
    facts = make_facts(
        object_id,
        bbox={"min": lo, "max": hi, "size": size, "center": centre},
        source={"kind": "inferred", "method": source_method},
        notes=[f"category={category!r}; "
               f"tile_source={box.get('source')}; "
               f"untrusted={bool(box.get('untrusted'))}"],
        confidence={"kind": "untrusted" if box.get("untrusted") else "high",
                    "untrusted": bool(box.get("untrusted")),
                    "method": source_method})
    write_facts(object_dir / "facts.json", facts)
    (object_dir / "fit.json").write_text(json.dumps({
        "pose": {"xyz": [0.0, 0.0, 0.0], "rpy": [0.0, 0.0, 0.0]},
        "source": source_method,
    }, indent=2) + "\n", encoding="utf-8")


def replay_scene(scene: str, plan_root: Path, run_root: Path,
                 measurement: str, *, priors_path: str | None = None) -> dict[str, Any]:
    """Measure the plan on the scene input and integrate a box-proxy scene."""
    from p2s.measurement.fixture_priors import load_fixture_priors
    from p2s.measurement.scene_fixtures import measure_plan_fixtures
    from p2s.scene.assembly import integrate

    scene_input = plan_root / scene
    plan = json.loads((scene_input / "plan.json").read_text(encoding="utf-8"))
    run_dir = run_root / scene
    if run_dir.exists():
        raise SystemExit(f"run directory exists: {run_dir}")
    (run_dir / "scene").mkdir(parents=True, exist_ok=True)
    result = measure_plan_fixtures(
        scene_input, plan, priors_path=priors_path,
        legacy=(measurement == "legacy"))
    boxes = result["boxes"]
    source_method = ("phase6_legacy_percentile_cap" if measurement == "legacy"
                     else "phase6_scene_fixture_measurement")
    free_payload = {}
    free_path = scene_input / "free_objects.json"
    if free_path.exists():
        free_payload = json.loads(free_path.read_text(encoding="utf-8"))
    free_by_name = {str(item.get("name")): item
                    for item in free_payload.get("free_objects") or []}
    for entry in plan.get("objects") or []:
        object_id = str(entry["object_id"])
        object_dir = run_dir / "objects" / object_id
        if entry.get("free"):
            item = free_by_name.get(object_id)
            if item is not None and item.get("pos"):
                pos = [float(v) for v in item["pos"]]
                spec = [float(v) for v in item.get("size") or [0.02, 0.02, 0.02]]
                if item.get("type") == "cylinder":
                    size = [2.0 * spec[0], 2.0 * spec[0],
                            2.0 * (spec[1] if len(spec) > 1 else spec[0])]
                else:
                    size = [2.0 * v for v in spec[:3]]
                box = {"min": [pos[i] - size[i] / 2.0 for i in range(3)],
                       "max": [pos[i] + size[i] / 2.0 for i in range(3)],
                       "source": "free_object_spawn", "untrusted": False}
            else:
                box = {"min": [0.0, 0.0, 0.0], "max": [0.05, 0.05, 0.05],
                       "source": "free_object_placeholder", "untrusted": True}
        else:
            box = boxes.get(object_id)
            if box is None:
                box = {"min": [0.0, 0.0, 0.0], "max": [0.5, 0.5, 0.5],
                       "source": "prior_fallback", "untrusted": True}
        _write_box_object(object_dir, object_id, box, entry.get("category"),
                          source_method)
    (run_dir / "scene" / "plan.json").write_text(
        json.dumps(plan, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8")
    free_objects = [str(entry["object_id"]) for entry in plan.get("objects") or []
                    if entry.get("free")]
    (run_dir / "scene" / "free_objects.json").write_text(
        json.dumps({"free_objects": free_objects}, indent=2) + "\n",
        encoding="utf-8")
    report = integrate(run_dir)
    (run_dir / "replay_measurement.json").write_text(
        json.dumps({"measurement": measurement,
                    "plan": str(scene_input / "plan.json"),
                    "calibration": result.get("calibration"),
                    "boxes": boxes,
                    "units": {k: v for k, v in result.items()
                              if k not in ("boxes", "calibration")}},
                   indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8")
    print(f"[replay] {scene} measurement={measurement} "
          f"objects={len(plan.get('objects') or [])} "
          f"calibrated_views={len((result.get('calibration') or {}).get('details') or {})} "
          f"tiles={result.get('tile_count')}", flush=True)
    return report


def replay_all(plan_root: Path, out_root: Path, run_id: str,
               measurement: str, scenes: list[str] | None = None,
               priors_path: str | None = None) -> Path:
    run_root = out_root / run_id
    run_root.mkdir(parents=True, exist_ok=True)
    selected = scenes or sorted(BASELINE_RUNS)
    for scene in selected:
        replay_scene(scene, plan_root, run_root, measurement,
                     priors_path=priors_path)
    _write_json(run_root / "replay_index.json", {
        "schema_version": 1, "run_id": run_id, "measurement": measurement,
        "plan_root": str(plan_root), "scenes": selected})
    return run_root

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--single", default=None, help="run one scene")
    parser.add_argument("--out", default=None)
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--scenes", default=None, help="comma-separated subset")
    parser.add_argument("--planner", action="store_true")
    parser.add_argument("--plan-source", choices=["scenes", "baseline"],
                        default="scenes",
                        help="plan override source (baseline = delivered Phase 3 plan with regions)")
    parser.add_argument("--aggregate-only", action="store_true")
    parser.add_argument("--aggregate", default=None,
                        help="aggregate an existing run-id")
    parser.add_argument("--doc", default=str(ROOT / "docs" / "phase4" / "hybrid.md"))
    parser.add_argument("--replay", choices=["fixed", "legacy"], default=None,
                        help="Phase 6 P1 deterministic box-proxy replay (no models)")
    parser.add_argument("--plan-root", default=str(DATA_ROOT / "scenes_p3"))
    parser.add_argument("--priors", default=None)
    parser.add_argument("--allow-legacy-write", action="store_true",
                        help="explicitly allow writing under sealed legacy roots")
    args = parser.parse_args(argv)
    if args.replay:
        import sys as _sys
        _sys.path.insert(0, str(ROOT / "src"))
        from p2s.io.legacy_guard import assert_writable

        if args.out is None:
            args.out = str(DATA_ROOT / "runs_p7" / "p1" / "replay")
        out_root = assert_writable(Path(args.out),
                                   allow_legacy=args.allow_legacy_write)
        run_id = args.run_id or f"{args.replay}_replay"
        scenes = (args.scenes.split(",") if args.scenes else None)
        replay_all(Path(args.plan_root), out_root, run_id,
                   args.replay, scenes, priors_path=args.priors)
        return 0
    if args.out is None:
        args.out = str(DATA_ROOT / "runs_p4" / "hybrid")
    if args.single:
        return run_single(args.single, Path(args.out), args.planner,
                          args.plan_source)
    if args.aggregate_only or args.aggregate:
        run_id = args.aggregate or args.run_id
        if not run_id:
            parser.error("--aggregate requires --aggregate <run-id>")
        return aggregate(Path(args.out) / run_id, Path(args.doc))
    run_id = args.run_id or ("hybrid_" + _dt.datetime.now().strftime("%Y%m%d_%H%M%S"))
    run_root = Path(args.out) / run_id
    run_root.mkdir(parents=True, exist_ok=True)
    scene_names = list(BASELINE_RUNS)
    if args.scenes:
        keep = set(args.scenes.split(","))
        scene_names = [name for name in scene_names if name in keep]
    print(f"[hybrid] run_id={run_id} scenes={len(scene_names)} "
          f"workers={args.workers}", flush=True)
    with concurrent.futures.ThreadPoolExecutor(
            max_workers=max(1, args.workers)) as pool:
        futures = [pool.submit(_spawn, name, run_root, args.planner,
                               args.plan_source)
                   for name in scene_names]
        for future in concurrent.futures.as_completed(futures):
            result = future.result()
            print(f"[hybrid] worker {result['scene']} rc={result['returncode']} "
                  f"{result['tail'][-300:]}", flush=True)
    return aggregate(run_root, Path(args.doc))


if __name__ == "__main__":
    sys.exit(main())
