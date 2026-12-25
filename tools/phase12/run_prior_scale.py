#!/usr/bin/env python3
"""Phase 12 P1: prior calibration + multi-view scale refit runner.

Zero model calls, deterministic, GT-free.  Starts from the frozen Phase 11
terminal run (``runs_p11/p1``) and writes a refined copy under ``runs_p12/p1``
(or the ablation output root):

1. Collect raw (unconstrained) multi-view evidence boxes across the 9 scenes
   and calibrate ``fixture_priors`` intervals from unsupervised cross-object
   measurement quantiles only (``prior_calibration.calibrate_priors``; no GT).
2. Per non-free object compute the multi-view scale/centre consensus
   (``scale_refit.refit_object_scale``).
3. Apply the Phase 12 confidence-weighted adoption rule depending on ``--mode``:

   * ``prior_only`` — objects whose current facts box was prior-clipped:
     re-apply the calibrated prior through ``constrain_box_confident``
     (low-confidence boxes are NOT clipped -> the unconstrained evidence box
     is used);
   * ``scale_only`` — objects with consistent multi-view evidence
     (``n_cluster_views >= 2``, centre dispersion <= 0.12 m, union/median
     agreement <= 0.15 m): adopt the scale consensus centre/size;
   * ``both`` (default) — union of the two triggers; the adopted box is the
     scale consensus (union centre, consensus size) constrained by the
     calibrated prior with confidence weighting.

4. Apply adopted centre shifts to facts + pose (``_shift_facts_and_pose``)
   and re-integrate the scene; per-object decisions are recorded in
   ``<out>/<scene>/scene/prior_scale_report.json``.

    python3 tools/phase12/run_prior_scale.py --mode both
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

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
CONSENSUS_MIN_VIEWS = 2
CONSENSUS_MAX_DISPERSION_M = 0.12
CONSENSUS_MAX_AGREEMENT_M = 0.15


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


def _is_free(oid: str, entry: dict[str, Any]) -> bool:
    if oid.startswith("p3_free"):
        return True
    if entry.get("free"):
        return True
    return str(entry.get("category") or "").lower() in (
        "box", "cylinder", "small box", "small cylinder")


def _was_clipped(facts: dict[str, Any]) -> bool:
    remeasure = facts.get("remeasure") or {}
    if remeasure.get("clipped"):
        return True
    reasons = list((facts.get("confidence") or {}).get("reasons") or [])
    reasons += list(remeasure.get("reasons") or [])
    return any("clipped" in str(r) for r in reasons)


def _collect_observations(src_root: Path, scenes: list[str]
                          ) -> list[dict[str, Any]]:
    from p2s.measurement.scale_refit import refit_object_scale

    observations: list[dict[str, Any]] = []
    for scene in scenes:
        run_dir = src_root / scene
        plan = _read(run_dir / "scene" / "plan.json")
        plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
        for obj_dir in sorted(p for p in (run_dir / "objects").iterdir()
                              if p.is_dir()):
            oid = obj_dir.name
            entry = plan_map.get(oid) or {}
            if oid not in plan_map or _is_free(oid, entry):
                continue
            facts = _read(obj_dir / "facts.json")
            category = (facts.get("category")
                        or _read(obj_dir / "object.json").get("category_name")
                        or entry.get("category") or "")
            refit = refit_object_scale(
                obj_dir,
                reference_center=(facts.get("bbox") or {}).get("center"))
            if not refit:
                continue
            raw_box = refit.get("union_box") or {
                "center": refit.get("consensus_center"),
                "size": refit.get("consensus_size")}
            if not raw_box.get("size"):
                continue
            observations.append({"scene": scene, "object_id": oid,
                                 "category": category,
                                 "size": raw_box["size"]})
    return observations


def _constrained_box(category: str, raw_box: dict[str, Any], confidence: Any,
                     priors: dict[str, Any]) -> dict[str, Any]:
    from p2s.measurement.prior_calibration import constrain_box_confident

    res = constrain_box_confident(category, raw_box, confidence, priors=priors)
    return res


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src-root", default="/mnt/E/pixel2sim/runs_p11/p1")
    parser.add_argument("--out-root", default="/mnt/E/pixel2sim/runs_p12/p1")
    parser.add_argument("--scenes", default=",".join(SCENES))
    parser.add_argument("--mode", default="both",
                        choices=["both", "prior_only", "scale_only"])
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    from p2s.measurement.fixture_priors import load_fixture_priors
    from p2s.measurement.prior_calibration import calibrate_priors
    from p2s.measurement.scale_refit import refit_object_scale
    from p2s.scene.assembly import integrate
    from p2s.scene.placement_refine import (_shift_facts_and_pose,
                                            copy_run_hardlink)

    src_root, out_root = Path(args.src_root), Path(args.out_root)
    scenes = [s.strip() for s in args.scenes.split(",") if s.strip()]
    base_priors = load_fixture_priors()
    observations = _collect_observations(src_root, scenes)
    calibration = calibrate_priors(base_priors, observations)
    calibrated_priors = calibration["priors"]
    if not args.dry_run:
        _write(out_root / "prior_calibration.json", calibration)

    summary: dict[str, Any] = {
        "stage": "phase12_p1_prior_scale_refine",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "mode": args.mode,
        "src_root": str(src_root),
        "out_root": str(out_root),
        "rules": {"consensus_min_views": CONSENSUS_MIN_VIEWS,
                  "consensus_max_dispersion_m": CONSENSUS_MAX_DISPERSION_M,
                  "consensus_max_agreement_m": CONSENSUS_MAX_AGREEMENT_M,
                  "prior_purity": calibration["report"]["purity_sources"]},
        "prior_calibration": calibration["report"],
        "scenes": {},
        "model_calls": 0,
    }
    for scene in scenes:
        src_run = src_root / scene
        out_run = out_root / scene
        if not args.dry_run:
            copy_run_hardlink(src_run, out_run)
        plan = _read(src_run / "scene" / "plan.json")
        plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
        decisions: dict[str, Any] = {}
        adopted = 0
        for obj_dir in sorted(p for p in (src_run / "objects").iterdir()
                              if p.is_dir()):
            oid = obj_dir.name
            entry = plan_map.get(oid)
            if entry is None or _is_free(oid, entry):
                continue
            facts = _read(obj_dir / "facts.json")
            box = facts.get("bbox") or {}
            if box.get("center") is None or box.get("size") is None:
                continue
            category = (facts.get("category")
                        or _read(obj_dir / "object.json").get("category_name")
                        or entry.get("category") or "")
            confidence = facts.get("confidence") or {}
            refit = refit_object_scale(obj_dir, reference_center=box["center"])
            if not refit:
                continue
            n_views = int(refit.get("n_cluster_views") or 0)
            disp = refit.get("center_dispersion_m")
            agreement = refit.get("union_median_agreement_m")
            high_conf_consensus = bool(
                n_views >= CONSENSUS_MIN_VIEWS
                and disp is not None and disp <= CONSENSUS_MAX_DISPERSION_M
                and agreement is not None
                and agreement <= CONSENSUS_MAX_AGREEMENT_M)
            clipped = _was_clipped(facts)
            low_conf_clipped = bool(clipped and n_views < 2)
            union = refit.get("union_box") or {
                "center": refit.get("consensus_center"),
                "size": refit.get("consensus_size")}
            consensus_box = {
                "center": union.get("center")
                if (union.get("center") and agreement is not None
                    and agreement <= CONSENSUS_MAX_AGREEMENT_M)
                else refit.get("consensus_center"),
                "size": refit.get("consensus_size")}
            # confidence used for prior clipping: the larger of the recorded
            # fact view count and the current evidence cluster view count
            conf_eff = dict(confidence) if isinstance(confidence, dict) else {}
            try:
                conf_eff["n_views"] = max(int(conf_eff.get("n_views") or 0),
                                          int(n_views))
            except (TypeError, ValueError):
                conf_eff["n_views"] = n_views
            # candidate boxes per arm
            prior_box = _constrained_box(category, union, confidence,
                                         calibrated_priors)
            scale_cons = _constrained_box(category, consensus_box, conf_eff,
                                          calibrated_priors)
            trigger_prior = clipped
            trigger_scale = high_conf_consensus
            if args.mode == "prior_only":
                adopt = trigger_prior
                candidate = prior_box if adopt else None
            elif args.mode == "scale_only":
                adopt = trigger_scale
                candidate = ({"bbox": consensus_box,
                              "size": consensus_box["size"],
                              "center": consensus_box["center"],
                              "clipped": False, "untrusted": False,
                              "skipped_low_confidence": False,
                              "reasons": ["scale consensus"]}
                             if adopt else None)
            else:
                adopt = bool(trigger_scale or low_conf_clipped)
                if trigger_scale:
                    candidate = scale_cons
                elif low_conf_clipped:
                    candidate = prior_box
                else:
                    candidate = None
            rec = {
                "category": category,
                "n_cluster_views": n_views,
                "center_dispersion_m": disp,
                "union_median_agreement_m": agreement,
                "size_consistent": refit.get("size_consistent"),
                "scale_ratio_to_current": refit.get("scale_ratio_to_current"),
                "was_clipped": clipped,
                "low_conf_clipped": low_conf_clipped,
                "high_conf_consensus": high_conf_consensus,
                "trigger_prior": trigger_prior,
                "trigger_scale": trigger_scale,
                "adopted": bool(adopt),
                "candidate_center": (candidate or {}).get("center"),
                "candidate_size": (candidate or {}).get("size"),
                "skipped_low_confidence": (candidate or {}).get(
                    "skipped_low_confidence"),
                "reasons": (candidate or {}).get("reasons"),
            }
            if adopt and candidate is not None:
                new_center = np.asarray(candidate["center"], dtype=float)
                old_center = np.asarray(box["center"], dtype=float)
                delta = new_center - old_center
                new_bbox = {
                    "center": new_center.tolist(),
                    "size": [float(v) for v in candidate["size"]],
                    "min": (new_center - np.asarray(candidate["size"],
                                                    dtype=float) / 2.0).tolist(),
                    "max": (new_center + np.asarray(candidate["size"],
                                                    dtype=float) / 2.0).tolist(),
                }
                rec["delta"] = delta.tolist()
                rec["delta_norm_m"] = float(np.linalg.norm(delta))
                if float(np.linalg.norm(delta)) >= 1e-6 or rec[
                        "size_consistent"] is not None:
                    adopted += 1
                    if not args.dry_run:
                        rec["applied"] = _shift_facts_and_pose(
                            out_run / "objects" / oid, new_bbox=new_bbox,
                            delta=delta,
                            method="phase12_prior_scale_refit",
                            extra={"n_views": n_views,
                                   "mode": args.mode,
                                   "skipped_low_confidence": rec[
                                       "skipped_low_confidence"]})
            decisions[oid] = rec
        if adopted and not args.dry_run:
            integrate(out_run)
        if not args.dry_run:
            _write(out_run / "scene" / "prior_scale_report.json",
                   {"scene_id": scene, "mode": args.mode,
                    "adopted_objects": adopted, "objects": decisions})
        summary["scenes"][scene] = {"adopted_objects": adopted,
                                    "objects": len(decisions)}
        print(f"[p1-prior-scale] {scene} mode={args.mode} "
              f"adopted={adopted}/{len(decisions)}", flush=True)
    if not args.dry_run:
        _write(out_root / "prior_scale_refine_summary.json", summary)
    print(f"[p1-prior-scale] WROTE {out_root / 'prior_scale_refine_summary.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
