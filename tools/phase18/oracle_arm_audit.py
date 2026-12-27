#!/usr/bin/env python3
"""Phase 18 P0 diagnostic 3: audit the real flaws of the P13 oracle arm.

Evaluation-side only (does not modify P13 artifacts).  Two real flaws are
audited (plan §8 P0③; no claim about "box-projection" or "occlusion depth"):

  1. non-free objects whose oracle_input ``evidence/mask`` falls back to the
     runtime mask (either no GT mapping or an empty/missing GT mask), instead
     of the GT-depth-derived oracle mask;
  2. ``_plan_to_gt_mapping`` many-to-one mappings: several plan objects share
     one GT object's oracle mask.

    tools/run.sh python tools/phase18/oracle_arm_audit.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DATA_ROOT = Path("/mnt/E/pixel2sim")
RUNS_P13 = DATA_ROOT / "runs_p13" / "p4"
ORACLE_INPUT = RUNS_P13 / "oracle_input"
ORACLE_MASKS = RUNS_P13 / "cache" / "gt_masks"
REPRO_RUN = DATA_ROOT / "runs_p12" / "p2"
CACHE_DIR = RUNS_P13 / "cache"
SCENES = [
    "robocasa_layout02_style01",
    "robocasa_layout03_style01",
    "robocasa_layout04_style03",
    "robocasa_layout05_style05",
    "robocasa_layout06_style01",
    "robocasa_layout07_style07",
    "robocasa_layout08_style01",
    "robocasa_layout09_style09",
    "robocasa_layout10_style01",
]
DEFAULT_OUT = DATA_ROOT / "runs_p18" / "p0" / "oracle_arm_audit.json"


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


def _now() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _is_free(oid: str, plan_map: dict[str, Any]) -> bool:
    if oid.startswith(("p3_free", "free_")):
        return True
    return bool((plan_map.get(oid) or {}).get("free"))


def compute(out_path: Path | None = None) -> dict[str, Any]:
    from tools.phase13.ceiling_arm_eval import _plan_to_gt_mapping

    rows: list[dict[str, Any]] = []
    fallback_objects: list[dict[str, Any]] = []
    shared_mask_groups: list[dict[str, Any]] = []
    per_scene: dict[str, Any] = {}
    for scene in SCENES:
        scene_dir = ORACLE_INPUT / scene
        plan = _read(scene_dir / "scene" / "plan.json")
        plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
        mapping = _plan_to_gt_mapping(scene, plan_map, CACHE_DIR)
        gt_to_plan: dict[str, list[str]] = {}
        for oid, gt_id in mapping.items():
            gt_to_plan.setdefault(str(gt_id), []).append(str(oid))
        shared = {gt_id: oids for gt_id, oids in gt_to_plan.items()
                  if len(oids) > 1}
        if shared:
            shared_mask_groups.append({"scene_id": scene,
                                       "shared_gt_mask": shared})
        scene_rows = []
        for obj_dir in sorted(p for p in (scene_dir / "objects").iterdir()
                              if p.is_dir()):
            oid = obj_dir.name
            free = _is_free(oid, plan_map)
            gt_id = mapping.get(oid)
            mask_gt_dir = ORACLE_MASKS / scene / oid
            runtime_mask = REPRO_RUN / scene / "objects" / oid / "evidence" / "mask"
            has_gt_masks = (mask_gt_dir.is_dir()
                            and any(mask_gt_dir.glob("*.npy")))
            runtime_mask_exists = (runtime_mask.is_dir()
                                   and any(runtime_mask.glob("*.npy")))
            mask_link = obj_dir / "evidence" / "mask"
            link_target = None
            try:
                if mask_link.is_symlink():
                    link_target = str(mask_link.resolve())
            except OSError:
                link_target = None
            # Flaw 1: non-free object uses runtime masks instead of GT masks.
            fallback = bool(not free and not has_gt_masks)
            row = {
                "scene_id": scene,
                "object_id": oid,
                "free": free,
                "mapped_gt_id": gt_id,
                "gt_mask_dir": str(mask_gt_dir),
                "gt_mask_dir_has_masks": bool(has_gt_masks),
                "runtime_mask_fallback": fallback,
                "mask_link_target": link_target,
                "mask_target_is_gt_dir": bool(
                    link_target and str(mask_gt_dir.resolve()) in link_target),
                "runtime_mask_exists": bool(runtime_mask_exists),
            }
            rows.append(row)
            scene_rows.append(row)
            if fallback:
                fallback_objects.append({
                    "scene_id": scene, "object_id": oid,
                    "mapped_gt_id": gt_id,
                    "has_mapping": gt_id is not None,
                    "runtime_mask_used": bool(runtime_mask_exists),
                })
        per_scene[scene] = {
            "n_plan_objects": len(plan_map),
            "n_mapped": len(mapping),
            "n_free": sum(1 for oid in plan_map if _is_free(oid, plan_map)),
            "n_shared_gt_mask_groups": len(shared),
            "n_runtime_mask_fallbacks": sum(
                1 for r in scene_rows if r["runtime_mask_fallback"]),
            "mapping": mapping,
        }

    non_free_total = sum(1 for r in rows if not r["free"])
    free_total = sum(1 for r in rows if r["free"])
    payload = {
        "stage": "phase18_p0_oracle_arm_audit",
        "generated_at": _now(),
        "diagnostic_note": (
            "Evaluation-side audit of P13 oracle artifacts; read-only, no "
            "P13 artifact is modified and the P13 verdict/numbers stand."),
        "inputs": {
            "oracle_input": str(ORACLE_INPUT),
            "oracle_masks": str(ORACLE_MASKS),
            "repro_run": str(REPRO_RUN),
        },
        "summary": {
            "n_plan_objects_total": len(rows),
            "n_non_free_total": non_free_total,
            "n_free_total": free_total,
            "n_runtime_mask_fallback_non_free": len(fallback_objects),
            "n_scenes_with_shared_gt_masks": len(shared_mask_groups),
            "n_shared_gt_mask_groups": sum(
                len(g["shared_gt_mask"]) for g in shared_mask_groups),
            "n_objects_multi_mapped_to_shared_gt_mask": sum(
                len(oids) for g in shared_mask_groups
                for oids in g["shared_gt_mask"].values() if len(oids) > 1),
        },
        "flaw_1_runtime_mask_fallback": {
            "definition": (
                "non-free plan object in the oracle input whose evidence/mask "
                "was not replaced by a non-empty GT-depth-derived oracle mask "
                "and therefore falls back to the runtime mask (missing GT "
                "mapping or empty GT mask)"),
            "count": len(fallback_objects),
            "objects": fallback_objects,
        },
        "flaw_2_shared_gt_masks": {
            "definition": (
                "_plan_to_gt_mapping many-to-one: several plan objects mapped "
                "to the same GT object share one oracle mask"),
            "groups": shared_mask_groups,
        },
        "per_scene": per_scene,
        "rows": rows,
    }
    _write(Path(out_path or DEFAULT_OUT), payload)
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)
    payload = compute(Path(args.out))
    print(f"WROTE {args.out}")
    print(json.dumps(payload["summary"], indent=1))
    print(json.dumps(payload["flaw_1_runtime_mask_fallback"]["objects"],
                     indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
