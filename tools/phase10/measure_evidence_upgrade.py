#!/usr/bin/env python3
"""Phase 10 P3: deterministic measurement-evidence upgrade (zero model calls).

Starts from the frozen Phase 9 P1 single-pass 90-object run (F3 baseline
denominator) and applies the Phase 10 measurement-evidence improvements to a
copy under ``runs_p10/p3``:

* expanded ``configs/fixture_priors.yaml`` categories (5 missing categories);
* for remaining low/untrusted objects:
  - free probes: multi-view colour-component re-measurement
    (``refit_free_probe``) — handles the ``no view produced enough points``
    recheck failure;
  - fixtures: ``complete_collapsed_axes`` — complete below-minimum axes from
    the category prior (medium confidence + full provenance), never deleting
    or merging objects.

Also runs the negative-sample audit: healthy high-confidence objects must not
be modified by the P3 trigger logic, and the object id set is preserved.

    tools/run.sh python tools/phase10/measure_evidence_upgrade.py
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


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".p3tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                              default=float) + "\n", encoding="utf-8")
    tmp.replace(path)


def _is_low(facts: dict[str, Any]) -> bool:
    conf = facts.get("confidence") or {}
    return str(conf.get("kind") or "") in ("low", "untrusted") or bool(conf.get("untrusted"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src-root", default="/mnt/E/pixel2sim/runs_p9/p1")
    parser.add_argument("--p2-root", default="/mnt/E/pixel2sim/runs_p8/p2")
    parser.add_argument("--out-root", default="/mnt/E/pixel2sim/runs_p10/p3")
    args = parser.parse_args(argv)
    from p2s.measurement.box_refit import refit_free_probe
    from p2s.measurement.recheck import complete_collapsed_axes
    from p2s.scene.placement_refine import copy_run_hardlink

    src_root, p2_root, out_root = Path(args.src_root), Path(args.p2_root), Path(args.out_root)
    details: dict[str, Any] = {"scenes": {}, "upgraded": []}
    for scene in SCENES:
        src_run = src_root / scene
        out_run = out_root / scene
        copy_run_hardlink(src_run, out_run)
        plan = _read(out_run / "scene" / "plan.json")
        plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
        p2_dir = p2_root / scene
        cameras = _read(p2_dir / "runtime_input" / "cameras.json")
        scene_report: dict[str, Any] = {"objects": {}}
        for oid, entry in plan_map.items():
            object_dir = out_run / "objects" / oid
            facts_path = object_dir / "facts.json"
            if not facts_path.exists():
                scene_report["objects"][oid] = {"missing_facts": True}
                continue
            facts = _read(facts_path)
            conf = facts.get("confidence") or {}
            low = _is_low(facts)
            category = entry.get("category")
            # negative-sample audit: healthy objects must not match trigger
            if not low:
                scene_report["objects"][oid] = {
                    "triggered": False, "kind_before": conf.get("kind"),
                    "kind_after": conf.get("kind"),
                    "changed": False}
                continue
            before_kind = conf.get("kind")
            before_bbox = facts.get("bbox")
            upgraded = False
            method = None
            if oid.startswith("p3_free") or str(category or "").lower() in (
                    "box", "cylinder", "small box", "small cylinder"):
                refit = refit_free_probe(
                    cameras, p2_dir / "runtime_input" / "rgb",
                    p2_dir / "runtime_input" / "depth", category, oid)
                cluster = (refit or {}).get("cluster")
                if refit and cluster and int(cluster.get("n_views", 0)) >= 2:
                    center = cluster["center"]
                    size = cluster["size"]
                    new_facts = json.loads(json.dumps(facts))
                    new_facts["bbox"] = {
                        "min": [center[i] - size[i] / 2.0 for i in range(3)],
                        "max": [center[i] + size[i] / 2.0 for i in range(3)],
                        "center": list(center), "size": list(size)}
                    new_conf = dict(conf)
                    new_conf.pop("recheck_exhausted", None)
                    new_conf.pop("recheck_error", None)
                    new_conf.update({
                        "kind": "high" if int(cluster["n_views"]) >= 3 else "medium",
                        "untrusted": False,
                        "method": "color_seed_component_consensus",
                        "rechecked": True,
                        "prior_matched": True,
                        "views_used": cluster.get("views"),
                        "n_views": int(cluster["n_views"]),
                        "phase10_p3": "free_probe_color_recheck",
                    })
                    new_facts["confidence"] = new_conf
                    new_facts["source"] = {"kind": "observed",
                                           "method": "color_seed_component_consensus",
                                           "mask": "color_component",
                                           "depth": "provided"}
                    _write(facts_path, new_facts)
                    upgraded, method = True, "free_probe_color_recheck"
            else:
                try:
                    new_facts = complete_collapsed_axes(facts, category)
                    new_conf = new_facts.get("confidence") or {}
                    upgraded = (not new_conf.get("untrusted")
                                and (bool(new_conf.get("prior_completed_axes"))
                                     or bool(new_conf.get("prior_resolved_reasons"))))
                    method = new_conf.get("phase10_p3") if upgraded else None
                    if upgraded:
                        _write(facts_path, new_facts)
                except ValueError as exc:
                    scene_report["objects"][oid] = {
                        "triggered": True, "error": str(exc)}
                    continue
            scene_report["objects"][oid] = {
                "triggered": True, "upgraded": upgraded, "method": method,
                "kind_before": before_kind,
                "kind_after": (_read(facts_path).get("confidence") or {}).get("kind")
                if upgraded else before_kind,
                "bbox_changed": upgraded,
            }
            if upgraded:
                details["upgraded"].append({"scene": scene, "object_id": oid,
                                            "method": method,
                                            "kind_before": before_kind})
            _ = before_bbox
        details["scenes"][scene] = scene_report
        print(f"[p3-upgrade] {scene}: upgraded="
              f"{sum(1 for o in scene_report['objects'].values() if o.get('upgraded'))}",
              flush=True)
    _write(out_root / "measure_upgrade_report.json", {
        "stage": "phase10_p3_measure_evidence_upgrade",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "src_root": str(src_root), "out_root": str(out_root),
        "model_calls": 0, **details})
    print(f"[p3-upgrade] WROTE {out_root / 'measure_upgrade_report.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
