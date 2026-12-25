#!/usr/bin/env python3
"""Phase 5 P9/E10: end-to-end scene reconstruction on real photos (YCB-Video).

Runs the real Scene Coordinator (gpt-6-luna) and Object Authors
(mimo-v2.6-pro) on the five adapted YCB-Video scenes.  The coordinator uses a
tabletop plan prompt (3-6 free rigid objects on a table; no kitchen fixtures)
while keeping the same budget, tool surface and object authors as RoboCasa.
Ground truth (object list/poses) lives outside the input package and is used
only for scoring.

    P2S_RUN_NETWORK=host tools/run.sh python tools/phase5/run_real_photos.py \
        --run-id real_20261215 --out /mnt/E/pixel2sim/runs_p5/real_photos
"""

from __future__ import annotations

import argparse
import datetime as _dt
import importlib.util
import json
import os
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
SCENES_ROOT = DATA_ROOT / "datasets" / "ycbv_adapted"
SCENE_IDS = ["000050", "000055", "000049", "000057", "000051"]

TABLETOP_PLAN_PROMPT = """\
You are the Scene Coordinator in pixel2sim Phase 5 (real-photo tabletop lane).
The images are 12 views of one real cluttered tabletop scene (YCB-Video).
Return ONLY a JSON object:

{"objects": [
  {"object_id": "short_unique_slug",
   "category": "short physical category",
   "segmentation_prompt": "a descriptive phrase for THIS object instance",
   "region": "tl|tr|bl|br",
   "dependencies": [],
   "free": true,
   "measure_mode": "perceived"}
]}

Rules: return 3 to 6 distinct visible rigid objects resting on the tabletop
(boxes, cans, bottles, bowls, cups, tools, clamps, etc.).  Do NOT return walls,
the table/floor itself, or the robot.  Set `free` to true for every object.
`region` is the quadrant of the FIRST image where THIS instance is most
visible (tl=top-left, tr=top-right, bl=bottom-left, br=bottom-right); use
different quadrants for different objects where possible.  ids are lowercase
letters, digits and underscores.
"""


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


def _coordinator_class():
    from p2s.agents.scene_coordinator import SceneCoordinator, _ID_RE
    from collections import Counter

    class TabletopCoordinator(SceneCoordinator):
        def _plan(self) -> dict[str, Any]:
            # Phase 11 P4: planning stability (temperature=0 planning call,
            # deterministic input-digest plan cache, duplicate/stacking merge).
            from p2s.agents.plan_stability import (
                dedup_plan_objects, normalize_planned_ids, plan_input_digest)

            model = getattr(self.client, "model", None)
            digest = plan_input_digest(self.scene_input, TABLETOP_PLAN_PROMPT,
                                       model=model)
            cache_dir = Path(os.environ.get(
                "P2S_PLAN_CACHE_DIR",
                str(self.run_dir.parent / "plan_cache")))
            cache_dir.mkdir(parents=True, exist_ok=True)
            cache_path = cache_dir / f"plan_{digest[:16]}.json"
            cache_hit = False
            if cache_path.exists():
                try:
                    payload = json.loads(cache_path.read_text(encoding="utf-8"))
                    plan = payload.get("plan")
                    if isinstance(plan, dict) and plan.get("objects"):
                        cache_hit = True
                        self._plan_usage = {"cache_hit": True}
                except (OSError, ValueError):
                    plan = None
            if not cache_hit:
                result = None
                try:
                    result = self.client.complete(
                        TABLETOP_PLAN_PROMPT, images=self._scene_images(),
                        max_tokens=self.max_tokens, temperature=0.0)
                except TypeError:
                    result = self.client.complete(
                        TABLETOP_PLAN_PROMPT, images=self._scene_images(),
                        max_tokens=self.max_tokens)
                self._plan_usage = dict(result.usage or {})
                text = result.text
                start, end = text.find("{"), text.rfind("}")
                if start < 0 or end <= start:
                    raise ValueError("tabletop plan did not contain a JSON object")
                plan = json.loads(text[start:end + 1])
                objects = plan.get("objects")
                if not isinstance(objects, list) or not objects:
                    raise ValueError("tabletop plan has no objects")
                for entry in objects:
                    entry["free"] = True
                plan = normalize_planned_ids({"objects": objects})
                kept, merged = dedup_plan_objects(plan["objects"])
                plan["objects"] = kept
                plan["plan_stability"] = {
                    "temperature": 0.0,
                    "digest": digest,
                    "dedup_merged": merged,
                    "n_dedup_merged": len(merged),
                }
                cache_path.write_text(json.dumps(
                    {"digest": digest, "model": model, "plan": plan},
                    indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            else:
                plan = normalize_planned_ids(plan)
                kept, merged = dedup_plan_objects(plan["objects"])
                plan["objects"] = kept
                plan["plan_stability"] = {
                    "temperature": 0.0, "digest": digest,
                    "dedup_merged": merged,
                    "n_dedup_merged": len(merged), "cache_hit": True,
                }
            (self.run_dir / "scene").mkdir(parents=True, exist_ok=True)
            (self.run_dir / "scene" / "plan.json").write_text(
                json.dumps(plan, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8")
            return plan

        def _free_plan_entry(self, object_id: str):
            # Tabletop objects are free rigid objects authored by the Object
            # Author; do not apply the synthetic-free-object primitive rebuild.
            return None

    return TabletopCoordinator


def run_scene(scene: str, run_root: Path) -> dict[str, Any]:
    from p2s.agents.llm_client import LLMClient

    coordinator_cls = _coordinator_class()
    scene_dir = SCENES_ROOT / scene
    run_dir = run_root / scene
    if run_dir.exists():
        raise SystemExit(f"run directory exists: {run_dir}")
    from p2s.agents.real_gates import load_real_gates
    from p2s.mcp_server.backend import RealBackend

    gates = load_real_gates()
    backend = RealBackend(desktop_refine=True)
    coordinator = coordinator_cls(
        run_dir, scene_dir, client=LLMClient(role="scene_coordinator"),
        plan_override=None, hybrid=False, backend=backend,
        max_rounds=int(gates["max_repair_rounds"]),
        repair_round_wall_seconds=float(gates["repair_round_wall_seconds"]))
    summary = coordinator.run()
    xml = run_dir / "scene" / "scene.xml"
    free_objects = set()
    plan = summary.get("plan") or {}
    for entry in plan.get("objects") or []:
        if entry.get("free"):
            free_objects.add(str(entry.get("object_id")))
    # Phase 7 P3: scene-level duplicate / penetration governance before scoring.
    repair_result: dict[str, Any] = {}
    try:
        from p2s.scene.penetration_repair import (load_config as _repair_config,
                                                  repair_scene as _repair_scene)
        repair_result = _repair_scene(run_dir, _repair_config(), apply=True,
                                      free_objects=free_objects)
    except Exception as exc:
        repair_result = {"error": f"{type(exc).__name__}: {exc}"}
    interaction_mod = _interaction_module()
    interaction = (interaction_mod.run(xml, free_objects=free_objects,
                                       anchored=False)
                   if xml.exists() else {"ok": False,
                                         "failures": ["no scene.xml"]})
    _write_json(run_dir / "scene" / "interaction_report.json", interaction)
    report = summary.get("scene_report") or {}
    scene_report_path = run_dir / "scene" / "scene_report.json"
    if repair_result and not repair_result.get("error") and scene_report_path.exists():
        try:
            report = json.loads(scene_report_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    scan = report.get("scan") or {}
    planned = [str(entry.get("object_id")) for entry in plan.get("objects") or []]
    exported = []
    for object_id in planned:
        object_dir = run_dir / "objects" / object_id
        if (object_dir / "object.xml").exists() or (
                object_dir / "score_build" / "object.xml").exists():
            exported.append(object_id)
    truth_path = SCENES_ROOT / f"{scene}_gt" / "truth.json"
    truth = json.loads(truth_path.read_text(encoding="utf-8")) if truth_path.exists() else {}
    executable_rate = (len(exported) / len(planned)) if planned else 0.0
    ppen = scan.get("ppen_percent")
    max_pen = scan.get("max_penetration_m")
    checked = scan.get("checked_pairs")
    from p2s.metrics.c5 import c5_from_scan

    c5_ok = c5_from_scan(scan, interaction)
    return {
        "scene_id": scene,
        "run_dir": str(run_dir),
        "gt_objects": len(truth.get("objects") or []),
        "gt_object_names": [item.get("name") for item in truth.get("objects") or []],
        "planned_objects": planned,
        "planned_count": len(planned),
        "exported_objects": exported,
        "executable_rate": executable_rate,
        "total_calls": summary.get("total_calls"),
        "coordinator_calls": (summary.get("budget") or {}).get("calls_used"),
        "author_calls": [entry.get("budget", {}).get("calls_used")
                         for entry in summary.get("authors") or []],
        "rounds": summary.get("rounds"),
        "scene_passed": report.get("passed"),
        "ppen_percent": ppen,
        "max_penetration_m": max_pen,
        "checked_pairs": checked,
        "exempt_pairs": scan.get("exempt_pairs"),
        "n_scene_objects": report.get("n_objects"),
        "interaction_ok": interaction.get("ok"),
        "interaction": {
            "joints_checked": interaction.get("joints_checked"),
            "free_bodies_pushed": interaction.get("free_bodies_pushed"),
            "failures": interaction.get("failures"),
        },
        "c5_ok": c5_ok,
        "time": summary.get("time"),
        "budget_stops": summary.get("budget_stops") or [],
        "recovered_from_scene_xml": False,
        "repair": {
            "error": repair_result.get("error") if isinstance(repair_result, dict) else None,
            "duplicate_actions": len(((repair_result or {}).get("duplicates") or {}).get("actions") or []),
            "penetration_adjustments": len(((repair_result or {}).get("repair") or {}).get("adjustments") or []),
            "issues": (((repair_result or {}).get("duplicates") or {}).get("issues") or []) + (((repair_result or {}).get("repair") or {}).get("issues") or []),
            "untrusted_objects": ((repair_result or {}).get("repair") or {}).get("untrusted_objects") or [],
        },
    }


def _write_doc(path: Path, payload: dict[str, Any]) -> None:
    rc = payload["robocasa_reference"]
    lines = ["# Phase 5 P9 · 真实照片验证（E10，YCB-Video）", "",
             "数据集与子集见 `docs/phase5/real_photo_subset.md`；输入包只含 RGB + 相机 + MoGe 深度，",
             "真值（物体清单/位姿）在输入目录之外仅用于评分。协调器使用 tabletop plan prompt（3–6 个自由",
             "刚性物体，free=true），物体作者与预算沿用 RoboCasa 配置；不使用真值作输入。", "",
             f"运行 ID：`{payload['run_id']}`；场景数 {len(payload['scenes'])}。", "",
             "## 逐场景结果（C4 / C5 口径）", "",
             "| scene | GT 物体数 | 规划物体数 | 可执行率（导出/规划） | 调用 | P-Pen% | checked 对 | 最大穿透 m | 交互 | C5 |",
             "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: |"]
    for row in payload["scenes"]:
        if row.get("error"):
            lines.append(f"| {row['scene_id']} | — | — | — | — | — | — | — | — | 错误：{row['error']} |")
            continue
        lines.append(
            f"| {row['scene_id']} | {row.get('gt_objects')} | "
            f"{row.get('planned_count')} | "
            f"{row.get('executable_rate', 0):.3f} "
            f"({len(row.get('exported_objects') or [])}/{row.get('planned_count')}) | "
            f"{row.get('total_calls')} | {row.get('ppen_percent')} | "
            f"{row.get('checked_pairs')} | {row.get('max_penetration_m')} | "
            f"{row.get('interaction_ok')} | {row.get('c5_ok')} |")
    scenes = [row for row in payload["scenes"] if not row.get("error")]
    total_planned = sum(row.get("planned_count") or 0 for row in scenes)
    total_exported = sum(len(row.get("exported_objects") or []) for row in scenes)
    total_calls = sum(row.get("total_calls") or 0 for row in scenes)
    lines += ["",
              f"合计：规划 {total_planned} 物体、导出 {total_exported}（可执行率 "
              f"{(total_exported / total_planned if total_planned else 0):.3f}）；"
              f"总调用 {total_calls}；C5 通过 {sum(1 for r in scenes if r.get('c5_ok'))}/{len(scenes)}。",
              "",
              "## 与 RoboCasa 对照（域差距）", "",
              f"- RoboCasa（Phase 4 hybrid_final / Phase 3 口径）：{rc['description']}",
              f"- 真实照片：真实光照/纹理/背景与相机运动，遮挡与反光更强；MoGe 深度仅用于输入观测，",
              "  无传感器深度；桌面物体全部为自由刚体（无 fixture），交互测试按统一口径推拉自由件、无关节扫掠。",
              "- 未达标项请看逐场景 P-Pen/可执行率/交互列，机制解释：真实桌面无厨房柜体先验，SAM 3/物体作者",
              "  在杂乱背景与反光表面上分割与尺寸测量难度更高，规划器可能遗漏或拆分物体。",
              "", "## 记录", "",
              f"- 运行根目录：`{payload['run_root']}`；逐场景 `summary.json`/`scene/scene_report.json`/回执 `traces/`。",
              "- 调用预算（确认值）：典型 300–600、最坏 ≤1040；实际消耗见上表。"]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--out", default=str(DATA_ROOT / "runs_p5" / "real_photos"))
    parser.add_argument("--doc", default=str(ROOT / "docs" / "phase5" / "real_photos.md"))
    parser.add_argument("--only", default=None)
    parser.add_argument("--single", default=None,
                        help="internal: run one scene in this process")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--scene-root", default=None,
                        help="adapted dataset root (default: YCB-Video)")
    parser.add_argument("--scenes", default=None,
                        help="comma-separated scene ids (default: YCB 5)")
    parser.add_argument("--no-doc", action="store_true")
    args = parser.parse_args(argv)
    global SCENES_ROOT
    if args.scene_root:
        SCENES_ROOT = Path(args.scene_root)
    scene_list = args.scenes or args.only
    scenes = [item.strip() for item in (scene_list or ",".join(SCENE_IDS)).split(",")
              if item.strip()]
    run_id = args.run_id or ("real_" + _dt.datetime.now().strftime("%Y%m%d_%H%M%S"))
    run_root = Path(args.out) / run_id
    run_root.mkdir(parents=True, exist_ok=True)
    if args.single:
        result = run_scene(args.single, run_root)
        _write_json(run_root / args.single / "real_summary.json", result)
        return 0
    def run_one(scene: str) -> dict[str, Any]:
        import subprocess

        from p2s.agents.real_runner import run_scene_with_recovery

        print(f"[real_photos] {scene}: start", flush=True)
        scene_run_dir = run_root / scene
        log_path = run_root / f"{scene}.child.log"
        scene_input = SCENES_ROOT / scene
        truth_path = SCENES_ROOT / f"{scene}_gt" / "truth.json"
        state: dict[str, Any] = {}

        def worker() -> int:
            import time
            command = [sys.executable, str(Path(__file__).resolve()),
                       "--single", scene, "--run-id", run_id,
                       "--out", args.out]
            if args.scene_root:
                command += ["--scene-root", str(SCENES_ROOT)]
            with log_path.open("w", encoding="utf-8") as log_fh:
                proc = subprocess.Popen(command, stdout=log_fh,
                                        stderr=subprocess.STDOUT)
                started = time.monotonic()
                last_heartbeat = 0.0
                while proc.poll() is None:
                    time.sleep(2.0)
                    elapsed = time.monotonic() - started
                    if elapsed - last_heartbeat >= 60.0:
                        last_heartbeat = elapsed
                        tail_line = ""
                        try:
                            log_fh.flush()
                            with log_path.open("r", encoding="utf-8",
                                               errors="replace") as reader:
                                lines = [ln.strip() for ln in reader.readlines()
                                         if ln.strip()]
                            if lines:
                                tail_line = lines[-1][:240]
                        except OSError:
                            pass
                        print(f"[real_photos] {scene}: running "
                              f"{elapsed/60.0:.1f} min | {tail_line}",
                              flush=True)
            state["returncode"] = proc.returncode
            return proc.returncode

        result = run_scene_with_recovery(
            scene, scene_run_dir, scene_input, truth_path, worker)
        if state.get("returncode") not in (0, None) and log_path.exists():
            tail = log_path.read_text(encoding="utf-8", errors="replace")[-2000:]
            result.setdefault("child_log_tail", tail)
            scene_run_dir.mkdir(parents=True, exist_ok=True)
            (scene_run_dir / "real_summary.json").write_text(
                json.dumps(result, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8")
        print(f"[real_photos] {scene}: done ok={not result.get('error')} "
              f"recovered={result.get('recovered_from_scene_xml')} "
              f"calls={result.get('total_calls')} "
              f"rc={state.get('returncode')}", flush=True)
        return result

    records: list[dict[str, Any]] = []
    workers = max(1, int(args.workers))
    if workers == 1:
        records = [run_one(scene) for scene in scenes]
    else:
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            records = list(pool.map(run_one, scenes))
    payload = {
        "schema_version": 1, "run_id": run_id, "run_root": str(run_root),
        "robocasa_reference": {
            "description": "Phase 3 C5 5/5（P-Pen 0%、最大穿透 0 m、交互 5/5）；"
                           "Phase 4 hybrid_final 背景占比 50–70%、调用 1053→464、"
                           "C5 5/5；物体可执行率 C4 20/20（100%）。",
        },
        "scenes": records,
    }
    _write_json(run_root / "real_photos_summary.json", payload)
    if not args.no_doc:
        _write_doc(Path(args.doc), payload)
    print(json.dumps({"run_id": run_id, "scenes": len(records)},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
