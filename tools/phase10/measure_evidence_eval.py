#!/usr/bin/env python3
"""Phase 10 P3: F3 measurement-evidence evaluation (frozen denominators)."""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import statistics
import sys
from pathlib import Path
from typing import Any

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
BASELINE_MISSING_CATEGORIES = [
    "cylinder", "kitchen island", "range", "range hood", "kitchen range"]


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _low_untrusted(conf: dict[str, Any]) -> bool:
    return str(conf.get("kind") or "") in ("low", "untrusted") or bool(conf.get("untrusted"))


def evaluate(run_root: Path, baseline_root: Path | None = None) -> dict[str, Any]:
    from p2s.measurement.fixture_priors import category_prior, load_fixture_priors

    priors = load_fixture_priors()
    rows = []
    upgraded_list = []
    false_trigger = 0
    deleted = 0
    for scene in SCENES:
        run_dir = run_root / scene
        plan = _read(run_dir / "scene" / "plan.json")
        planned = [str(e.get("object_id")) for e in plan.get("objects") or []]
        plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
        low = 0
        prior_hit = 0
        triggered = 0
        success = 0
        missing_cats = set()
        for oid in planned:
            object_dir = run_dir / "objects" / oid
            facts = _read(object_dir / "facts.json")
            if not facts:
                low += 1
                continue
            conf = facts.get("confidence") or {}
            category = plan_map.get(oid, {}).get("category")
            prior = category_prior(category, priors)
            if prior.get("matched"):
                prior_hit += 1
            else:
                missing_cats.add(str(category))
            is_low = _low_untrusted(conf)
            if is_low:
                low += 1
            is_triggered = any(k in conf for k in (
                "remeasure_queued", "recheck_attempted", "rechecked",
                "recheck_exhausted"))
            if is_triggered:
                triggered += 1
                if conf.get("rechecked") and not conf.get("recheck_exhausted"):
                    success += 1
            if conf.get("phase10_p3"):
                upgraded_list.append({"scene": scene, "object_id": oid,
                                      "kind": conf.get("kind")})
            if baseline_root is not None:
                base_facts = _read(baseline_root / scene / "objects" / oid / "facts.json")
                base_conf = base_facts.get("confidence") or {}
                if not _low_untrusted(base_conf):
                    if facts.get("bbox") != base_facts.get("bbox") or _low_untrusted(conf):
                        false_trigger += 1
        # deletion check: object directory ids identical between baseline and run
        if baseline_root is not None:
            base_ids = {p.name for p in (baseline_root / scene / "objects").iterdir()
                        if p.is_dir()}
            run_ids = {p.name for p in (run_dir / "objects").iterdir()
                       if p.is_dir()}
            deleted += len(base_ids - run_ids)
        n = len(planned)
        rows.append({
            "scene_id": scene, "planned_objects": n,
            "low_untrusted": low,
            "low_untrusted_fraction": low / n if n else None,
            "fixture_priors_hit": prior_hit,
            "fixture_priors_hit_rate": prior_hit / n if n else None,
            "recheck_triggered": triggered,
            "recheck_success": success,
            "recheck_success_rate": success / triggered if triggered else None,
            "missing_categories": sorted(missing_cats),
        })
    total_planned = sum(r["planned_objects"] for r in rows)
    total_low = sum(r["low_untrusted"] for r in rows)
    total_hit = sum(r["fixture_priors_hit"] for r in rows)
    total_trig = sum(r["recheck_triggered"] for r in rows)
    total_succ = sum(r["recheck_success"] for r in rows)
    filled = sum(1 for c in BASELINE_MISSING_CATEGORIES
                 if category_prior(c, priors).get("matched"))
    summary = {
        "stage": "phase10_p3_measure_evidence_eval",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "run_root": str(run_root),
        "baseline_root": str(baseline_root) if baseline_root else None,
        "planned_objects_total": total_planned,
        "low_untrusted_objects_total": total_low,
        "low_untrusted_fraction": total_low / total_planned if total_planned else None,
        "fixture_priors_hit_total": total_hit,
        "fixture_priors_hit_rate": total_hit / total_planned if total_planned else None,
        "fixture_priors_missing_categories_filled": filled,
        "fixture_priors_baseline_missing_categories": BASELINE_MISSING_CATEGORIES,
        "recheck_triggered_total": total_trig,
        "recheck_success_total": total_succ,
        "recheck_success_rate": total_succ / total_trig if total_trig else None,
        "negative_sample_false_deletion": int(deleted),
        "negative_sample_false_trigger": int(false_trigger),
        "upgraded_objects": upgraded_list,
        "per_scene": rows,
    }
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-root", default="/mnt/E/pixel2sim/runs_p10/p3")
    parser.add_argument("--baseline-root", default="/mnt/E/pixel2sim/runs_p9/p1")
    parser.add_argument("--out", default="/mnt/E/pixel2sim/runs_p10/p3/measure_evidence_summary.json")
    args = parser.parse_args(argv)
    summary = evaluate(Path(args.run_root),
                       Path(args.baseline_root) if args.baseline_root else None)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2, ensure_ascii=False,
                              default=float) + "\n", encoding="utf-8")
    print(json.dumps({k: summary[k] for k in (
        "planned_objects_total", "low_untrusted_fraction",
        "fixture_priors_hit_rate", "fixture_priors_missing_categories_filled",
        "recheck_success_rate", "negative_sample_false_deletion",
        "negative_sample_false_trigger")}, indent=1))
    print(f"WROTE {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
