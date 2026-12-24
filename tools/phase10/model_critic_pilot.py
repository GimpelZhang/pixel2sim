#!/usr/bin/env python3
"""Phase 10 P4: single-scene model visual critic pilot (F4, <=5 calls).

Scene: ``robocasa_layout08_style01`` (configs/critic_model.yaml, frozen spec).
Compares, on the same scene and the same correction budget (<=4 corrections,
|delta| <= 0.50 m):

* deterministic critic (0 model calls): top-k objects by delivery-vs-measured
  assembly residual, shift delivered pose toward the measured box centre;
* model visual critic (gpt-6-luna, <=5 calls): sees 4 runtime RGB views + the
  runtime object table (GT-free whitelist), returns JSON placement corrections.

Both branches are applied to copies of the Phase 10 P1 refined run and scored
with the frozen Phase 10 primary instrument (semantic_v2 + Umeyama).

    P2S_RUN_NETWORK=host tools/run.sh python tools/phase10/model_critic_pilot.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

FORBIDDEN_MARKERS = ("scenes_p8/_gt", "gt_objects", "gt_cameras", "gt_scene",
                     "fixture_boxes", "ground_truth")


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                               default=float) + "\n", encoding="utf-8")


def _extract_json(text: str) -> dict[str, Any] | None:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except ValueError:
        pass
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        try:
            return json.loads(text[start:end + 1])
        except ValueError:
            return None
    return None


def _scene_metrics(run_dir: Path, scene: str, p2_root: Path, gt_root: Path,
                   cache_dir: Path) -> dict[str, Any]:
    from tools.phase10.recompute_baseline import evaluate_scene

    res = evaluate_scene(scene, run_dir=run_dir,
                         p2_dir=p2_root / scene, gt_dir=gt_root / scene,
                         alignment_method="umeyama",
                         assignment_version="semantic_v2",
                         cache_dir=cache_dir)
    return {"obj_at_25": res.get("obj_at_25"),
            "pair_at_10cm": res.get("pair_at_10cm"),
            "ocd_cm": res.get("ocd_cm"),
            "matched_objects": res.get("matched_objects")}


def _object_table(run_dir: Path) -> list[dict[str, Any]]:
    from p2s.scene.placement_refine import _visual_object_boxes

    plan = _read(run_dir / "scene" / "plan.json")
    delivered = _visual_object_boxes(run_dir / "scene" / "scene.xml")
    rows = []
    for entry in plan.get("objects") or []:
        oid = str(entry.get("object_id"))
        facts = _read(run_dir / "objects" / oid / "facts.json")
        bbox = facts.get("bbox") or {}
        d = delivered.get(oid)
        rows.append({
            "object_id": oid,
            "category": entry.get("category"),
            "measured_center_m": [round(float(v), 4) for v in bbox.get("center", [])]
            if bbox.get("center") else None,
            "measured_size_m": [round(float(v), 4) for v in bbox.get("size", [])]
            if bbox.get("size") else None,
            "delivered_center_m": [round(float(v), 4) for v in d["center"]]
            if d else None,
            "delivered_size_m": [round(float(v), 4) for v in d["size"]]
            if d else None,
        })
    return rows


def _apply_corrections(run_dir: Path, corrections: list[dict[str, Any]],
                       *, max_delta_m: float, table: dict[str, dict[str, Any]]
                       ) -> list[dict[str, Any]]:
    from p2s.scene.assembly import integrate
    from p2s.scene.placement_refine import _shift_pose_only

    applied = []
    for item in corrections:
        oid = str(item.get("object_id"))
        if oid not in table:
            applied.append({"object_id": oid, "applied": False,
                            "reason": "unknown_object_id"})
            continue
        delta = np.clip(np.asarray(item.get("delta_xyz_m", [0, 0, 0]),
                                   dtype=float), -max_delta_m, max_delta_m)
        if delta.shape != (3,):
            applied.append({"object_id": oid, "applied": False,
                            "reason": "bad_delta_shape"})
            continue
        _shift_pose_only(run_dir / "objects" / oid, delta, "p4_critic_correction")
        applied.append({"object_id": oid, "applied": True,
                        "delta": delta.tolist(),
                        "confidence": item.get("confidence"),
                        "evidence": item.get("evidence"),
                        "reason": item.get("reason")})
    if any(a.get("applied") for a in applied):
        integrate(run_dir)
    return applied


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(ROOT / "configs" / "critic_model.yaml"))
    parser.add_argument("--run-root", default="/mnt/E/pixel2sim/runs_p10/p1")
    parser.add_argument("--p2-root", default="/mnt/E/pixel2sim/runs_p8/p2")
    parser.add_argument("--gt-root", default="/mnt/E/pixel2sim/scenes_p8/_gt")
    parser.add_argument("--out-root", default="/mnt/E/pixel2sim/runs_p10/p4")
    parser.add_argument("--scene", default=None)
    parser.add_argument("--no-model", action="store_true")
    args = parser.parse_args(argv)
    from p2s.agents.llm_client import ImageInput, LLMClient
    from p2s.scene.placement_refine import copy_run_hardlink

    cfg = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    pilot_cfg = cfg.get("pilot") or {}
    scene = args.scene or str(pilot_cfg.get("scene") or "robocasa_layout08_style01")
    calls_max = int(pilot_cfg.get("calls_max", 5))
    max_corr = int(pilot_cfg.get("max_corrections", 4))
    max_delta = float(pilot_cfg.get("max_delta_m", 0.50))
    prompt_file = ROOT / str((cfg.get("prompt") or {}).get("file"))
    prompt_base = prompt_file.read_text(encoding="utf-8")
    prompt_sha = hashlib.sha256(prompt_base.encode("utf-8")).hexdigest()
    expected_sha = (cfg.get("prompt") or {}).get("sha256")
    if expected_sha and expected_sha != prompt_sha:
        raise SystemExit(f"critic prompt hash mismatch: {prompt_sha} != {expected_sha}")

    out_root = Path(args.out_root)
    out_root.mkdir(parents=True, exist_ok=True)
    run_root = Path(args.run_root)
    p2_root = Path(args.p2_root)
    gt_root = Path(args.gt_root)
    cache_dir = Path("/mnt/E/pixel2sim/runs_p10/p0/alignment_cache")
    traces_dir = out_root / "traces"
    traces_dir.mkdir(parents=True, exist_ok=True)
    receipts_path = traces_dir / "tool_receipts.jsonl"

    det_dir = out_root / scene / "deterministic_critic"
    model_dir = out_root / scene / "model_critic"
    copy_run_hardlink(run_root / scene, det_dir)
    copy_run_hardlink(run_root / scene, model_dir)

    table_rows = _object_table(model_dir)
    table = {row["object_id"]: row for row in table_rows}
    baseline = _scene_metrics(model_dir, scene, p2_root, gt_root, cache_dir)

    # --- deterministic critic (0 calls) -----------------------------------
    residuals = []
    for row in table_rows:
        m = row.get("measured_center_m")
        d = row.get("delivered_center_m")
        if m is None or d is None:
            continue
        delta = np.asarray(m, dtype=float) - np.asarray(d, dtype=float)
        residuals.append((float(np.linalg.norm(delta)), row["object_id"], delta))
    residuals.sort(key=lambda item: -item[0])
    det_corrections = [
        {"object_id": oid, "delta_xyz_m": np.clip(delta, -max_delta, max_delta).tolist(),
         "confidence": 1.0, "evidence": "assembly_residual_topk"}
        for _, oid, delta in residuals[:max_corr]]
    det_applied = _apply_corrections(det_dir, det_corrections,
                                     max_delta_m=max_delta, table=table)
    det_after = _scene_metrics(det_dir, scene, p2_root, gt_root, cache_dir)

    # --- model visual critic (<=5 calls) ----------------------------------
    images_dir = p2_root / scene / "runtime_input" / "rgb"
    view_names = ["orbit00", "orbit03", "orbit06", "orbit09"]
    images = [images_dir / f"{name}.png" for name in view_names
              if (images_dir / f"{name}.png").exists()]
    payload_text = prompt_base + "\n\nSCENE: " + scene + "\nOBJECTS:\n" + json.dumps(
        table_rows, ensure_ascii=False)
    forbidden_in_payload = [marker for marker in FORBIDDEN_MARKERS
                             if marker in payload_text]
    gt_free_verified = (not forbidden_in_payload
                        and all("_gt" not in str(p) for p in images))
    payload_sha = hashlib.sha256(payload_text.encode("utf-8")).hexdigest()

    # Calls already spent on this pilot (resume-safe: receipts are append-only
    # and counted by the frozen dedup key; total across attempts <= calls_max).
    prior_calls = 0
    prior_max_seq = 0
    if receipts_path.exists():
        for line in receipts_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if rec.get("object_id") == scene and rec.get("role") == "critic":
                prior_calls += 1
                prior_max_seq = max(prior_max_seq, int(rec.get("call_seq") or 0))
    model_result: dict[str, Any] = {
        "calls": prior_calls, "ok": False, "parse_ok": False, "errors": [],
        "raw_text": None, "usage": None}
    model_corrections: list[dict[str, Any]] = []
    if not args.no_model:
        client = LLMClient(model=str(cfg.get("model") or "gpt-6-luna"),
                           config_path=ROOT / str(cfg.get("agent_config")
                                                  or "configs/agents.yaml"))
        attempt = 0
        remaining = max(0, calls_max - prior_calls)
        while attempt < min(2, remaining):
            attempt += 1
            call_seq = prior_max_seq + attempt
            started = time.monotonic()
            record: dict[str, Any] = {
                "object_id": scene, "round": 1, "role": "critic",
                "call_seq": call_seq, "model": client.model,
                "prompt_sha256": prompt_sha, "payload_sha256": payload_sha,
                "timestamp": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            }
            try:
                result = client.complete(
                    payload_text,
                    images=[ImageInput.from_path(p) for p in images],
                    max_tokens=int(pilot_cfg.get("max_tokens", 900)),
                    temperature=float(pilot_cfg.get("temperature", 0.0)))
                model_result["calls"] += 1
                elapsed_ms = round((time.monotonic() - started) * 1000.0, 1)
                record.update({"elapsed_ms": elapsed_ms, "ok": True,
                               "error": None, "usage": result.usage})
                model_result["raw_text"] = result.text
                model_result["usage"] = result.usage
                parsed = _extract_json(result.text)
                if parsed is None:
                    model_result["errors"].append("json_parse_failed")
                    record["parse_ok"] = False
                else:
                    corr = parsed.get("corrections") or []
                    if not isinstance(corr, list):
                        corr = []
                    model_corrections = corr[:max_corr]
                    model_result["parse_ok"] = True
                    model_result["ok"] = True
                    model_result["notes"] = parsed.get("notes")
                    record["parse_ok"] = True
                    record["n_corrections"] = len(model_corrections)
                    with receipts_path.open("a", encoding="utf-8") as handle:
                        handle.write(json.dumps(record, ensure_ascii=False,
                                                default=float) + "\n")
                    break
            except Exception as exc:  # typed LLM errors -> recorded honestly
                elapsed_ms = round((time.monotonic() - started) * 1000.0, 1)
                model_result["errors"].append(f"{type(exc).__name__}: {exc}")
                record.update({"elapsed_ms": elapsed_ms, "ok": False,
                               "error": f"{type(exc).__name__}: {exc}"})
            with receipts_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=False,
                                        default=float) + "\n")
    model_applied = _apply_corrections(model_dir, model_corrections,
                                       max_delta_m=max_delta, table=table)
    model_after = _scene_metrics(model_dir, scene, p2_root, gt_root, cache_dir)

    def _delta(after, before, key):
        av, bv = after.get(key), before.get(key)
        if av is None or bv is None:
            return None
        return float(av - bv)

    def _obj_delta(after, before):
        av, bv = after.get("obj_at_25"), before.get("obj_at_25")
        if av is None or bv is None:
            return None
        return float(av - bv)

    report = {
        "stage": "phase10_p4_model_critic_pilot",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "config": str(args.config),
        "scene": scene,
        "prompt_version": (cfg.get("prompt") or {}).get("version"),
        "prompt_sha256": prompt_sha,
        "payload_sha256": payload_sha,
        "gt_in_input_verified": bool(gt_free_verified),
        "forbidden_markers_found": forbidden_in_payload,
        "baseline": baseline,
        "deterministic_critic": {
            "calls": 0,
            "corrections": det_corrections,
            "applied": det_applied,
            "after": det_after,
            "obj_delta": _obj_delta(det_after, baseline),
            "pair_delta": _delta(det_after, baseline, "pair_at_10cm"),
            "ocd_delta_cm": _delta(det_after, baseline, "ocd_cm"),
        },
        "model_critic": {
            "calls_used": model_result["calls"],
            "model": cfg.get("model"),
            "n_corrections": len(model_corrections),
            "corrections": model_corrections,
            "applied": model_applied,
            "after": model_after,
            "obj_delta": _obj_delta(model_after, baseline),
            "pair_delta": _delta(model_after, baseline, "pair_at_10cm"),
            "ocd_delta_cm": _delta(model_after, baseline, "ocd_cm"),
            "parse_ok": model_result["parse_ok"],
            "errors": model_result["errors"],
            "usage": model_result["usage"],
            "raw_text": model_result["raw_text"],
        },
        "pilot_completed": True,
        "pilot_calls": int(model_result["calls"]),
        "pilot_comparison_recorded": True,
        "pilot_obj_delta": _obj_delta(model_after, baseline),
        "expansion_threshold": float((cfg.get("conditional_expansion") or {})
                                     .get("obj_delta_threshold", 0.02)),
        "expansion_decided_by_cp1": False,
        "expansion_triggered": False,
    }
    if report["pilot_obj_delta"] is not None and report["pilot_obj_delta"] < report["expansion_threshold"]:
        report["expansion_not_triggered_reason"] = (
            f"obj delta {report['pilot_obj_delta']:.4f} < threshold "
            f"{report['expansion_threshold']}")
    _write(out_root / "model_critic_pilot.json", report)
    print(json.dumps({
        "scene": scene, "baseline": baseline,
        "det_obj_delta": report["deterministic_critic"]["obj_delta"],
        "model_calls": report["pilot_calls"],
        "model_obj_delta": report["pilot_obj_delta"],
        "model_pair_delta": report["model_critic"]["pair_delta"],
        "model_ocd_delta_cm": report["model_critic"]["ocd_delta_cm"],
        "gt_in_input_verified": report["gt_in_input_verified"],
        "errors": report["model_critic"]["errors"],
    }, indent=1, default=float))
    return 0


if __name__ == "__main__":
    sys.exit(main())
