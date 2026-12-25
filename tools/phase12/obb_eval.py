#!/usr/bin/env python3
"""Phase 12 P2: assemble the OBB contribution table and F1 summary.

Evaluates the OBB-refined run (``runs_p12/p2``, built on the Phase 12 P1 run)
with the frozen instrument, compares against ``runs_p12/p1`` and writes:

* ``runs_p12/p2/obb_contribution.json`` — per-object OBB decisions and the
  Obj/Pair pass changes they cause (gained/lost objects and pairs);
* ``runs_p12/p2/obb_summary.json`` — F1 terminal numbers (P1+P2 pipeline),
  the contribution table, unit-test result and docstring consistency check.

    python3 tools/phase12/obb_eval.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import inspect
import json
import subprocess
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
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                               default=float) + "\n", encoding="utf-8")


def _plan_share(residual: dict[str, Any]) -> float | None:
    scene_means: list[float] = []
    for scene in residual.get("scenes") or []:
        vals = []
        for obj in scene.get("objects") or []:
            if not obj.get("matched"):
                continue
            m = float(obj.get("error_measurement_m") or 0.0)
            a = float(obj.get("error_assembly_m") or 0.0)
            if m + a > 0:
                vals.append(m / (m + a))
        if vals:
            scene_means.append(sum(vals) / len(vals))
    if not scene_means:
        return None
    return float(sum(scene_means) / len(scene_means))


def _ensure_eval(run_root: Path, label: str) -> dict[str, Any]:
    import tools.phase10.placement_refine_eval as pre
    import tools.phase10.placement_residual as pr

    summary_path = run_root / "placement_summary.json"
    residual_path = run_root / "placement_residual_post.json"
    if not summary_path.exists():
        pre.main(["--run-root", str(run_root), "--out", str(summary_path),
                  "--label", label])
    if not residual_path.exists():
        pr.main(["--run-root", str(run_root), "--out", str(residual_path)])
    return {"summary": _read(summary_path), "residual": _read(residual_path)}


def _obj_pass_map(residual: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for scene in residual.get("scenes") or []:
        sid = scene.get("scene_id")
        for obj in scene.get("objects") or []:
            if obj.get("matched"):
                out[(sid, obj.get("gt_id"))] = {
                    "passed": bool(obj.get("passed")),
                    "error_total_m": obj.get("error_total_m"),
                    "error_measurement_m": obj.get("error_measurement_m"),
                }
    return out


def _pair_pass_map(residual: dict[str, Any]) -> dict[tuple[str, str, str], dict[str, Any]]:
    out: dict[tuple[str, str, str], dict[str, Any]] = {}
    for scene in residual.get("scenes") or []:
        sid = scene.get("scene_id")
        for pair in scene.get("pairs") or []:
            key = (sid, tuple(sorted(pair.get("pair") or [])))
            out[key] = {"passed": bool(pair.get("passed_total")),
                        "offset_error_total_m": pair.get("offset_error_total_m")}
    return out


def _docstring_consistent() -> bool:
    from p2s.measurement import obb_fit

    doc = (obb_fit.fit_obb.__doc__ or "").lower()
    src = inspect.getsource(obb_fit.fit_obb)
    return ("rotating calipers" in doc and "prior" in doc
            and "yaw_from_rotating_calipers" in src
            and "constrain_box" in src)


def _unit_test_passed() -> dict[str, Any]:
    cmd = [sys.executable, "-m", "pytest", "-q",
           "tests/unit/measurement/test_phase12_obb.py"]
    proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
    tail = (proc.stdout or "").strip().splitlines()[-1:] or [""]
    return {"passed": proc.returncode == 0, "returncode": proc.returncode,
            "tail": tail[0] if tail else ""}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs-root", default="/mnt/E/pixel2sim/runs_p12")
    parser.add_argument("--skip-unit-test", action="store_true")
    args = parser.parse_args(argv)
    runs_root = Path(args.runs_root)
    run_root = runs_root / "p2"
    p1_root = runs_root / "p1"
    after = _ensure_eval(run_root, "p12_p2_obb")
    before = _ensure_eval(p1_root, "p12_p1_prior_scale")
    s_after, r_after = after["summary"], after["residual"]
    s_before, r_before = before["summary"], before["residual"]
    obj_b = _obj_pass_map(r_before)
    obj_a = _obj_pass_map(r_after)
    pair_b = _pair_pass_map(r_before)
    pair_a = _pair_pass_map(r_after)
    gained_obj = sorted(["%s/%s" % k for k in obj_a
                         if obj_a[k]["passed"] and not obj_b.get(k, {}).get("passed")])
    lost_obj = sorted(["%s/%s" % k for k in obj_b
                       if obj_b[k]["passed"] and not obj_a.get(k, {}).get("passed")])
    def _pair_name(k):
        sid, pair = k
        return "%s/%s-%s" % (sid, pair[0], pair[1])

    gained_pair = sorted([_pair_name(k) for k in pair_a
                          if pair_a[k]["passed"] and not pair_b.get(k, {}).get("passed")])
    lost_pair = sorted([_pair_name(k) for k in pair_b
                        if pair_b[k]["passed"] and not pair_a.get(k, {}).get("passed")])
    # per-object decisions from the runner reports
    per_object: list[dict[str, Any]] = []
    for scene in SCENES:
        report = _read(run_root / scene / "scene" / "obb_report.json")
        for oid, rec in sorted((report.get("objects") or {}).items()):
            per_object.append({"scene": scene, "object_id": oid, **rec})
    contribution = {
        "stage": "phase12_p2_obb_contribution",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "n_objects_with_obb": len(per_object),
        "n_adopted": sum(1 for r in per_object if r.get("adopted")),
        "obj_passed_gained": gained_obj,
        "obj_passed_lost": lost_obj,
        "pair_passed_gained": gained_pair,
        "pair_passed_lost": lost_pair,
        "per_object": per_object,
    }
    _write(run_root / "obb_contribution.json", contribution)
    unit = ({"passed": None, "skipped": True}
            if args.skip_unit_test else _unit_test_passed())
    share_after = _plan_share(r_after)
    payload = {
        "stage": "phase12_p2_obb_eval",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "run_root": str(run_root),
        "instrument": {"assignment_version": "semantic_v2",
                       "alignment_method": "umeyama"},
        "obj_at_25": s_after.get("obj_at_25"),
        "pair_at_10cm": s_after.get("pair_at_10cm"),
        "ocd_cm": s_after.get("ocd_cm"),
        "matched_objects_total": s_after.get("matched_objects_total"),
        "measurement_residual_share": share_after,
        "measurement_residual_share_formula": (
            "per-object |meas|/(|meas|+|asm|) over matched GT objects, "
            "scene mean, 9-scene equal-weight mean (Phase 12 protocol)"),
        "measurement_residual_share_legacy_mean_norm": (
            ((r_after.get("aggregate") or {}).get("error_shares_by_mean_norm")
             or {}).get("measurement")),
        "residual_before_after": {
            "before_p1": {
                "obj_at_25": s_before.get("obj_at_25"),
                "pair_at_10cm": s_before.get("pair_at_10cm"),
                "ocd_cm": s_before.get("ocd_cm"),
                "measurement_residual_share": _plan_share(r_before),
            },
            "after_p2": {
                "obj_at_25": s_after.get("obj_at_25"),
                "pair_at_10cm": s_after.get("pair_at_10cm"),
                "ocd_cm": s_after.get("ocd_cm"),
                "measurement_residual_share": share_after,
            },
        },
        "contribution_table": {
            "n_objects_with_obb": contribution["n_objects_with_obb"],
            "n_adopted": contribution["n_adopted"],
            "obj_passed_gained": gained_obj,
            "obj_passed_lost": lost_obj,
            "pair_passed_gained": gained_pair,
            "pair_passed_lost": lost_pair,
            "per_object_file": str(run_root / "obb_contribution.json"),
        },
        "unit_test_passed": bool(unit.get("passed")),
        "unit_test": unit,
        "docstring_consistent_with_implementation": bool(_docstring_consistent()),
        "model_calls": 0,
    }
    out = run_root / "obb_summary.json"
    _write(out, payload)
    print(f"WROTE {out}")
    print(json.dumps({k: payload[k] for k in (
        "obj_at_25", "pair_at_10cm", "ocd_cm", "matched_objects_total",
        "measurement_residual_share", "contribution_table", "unit_test_passed",
        "docstring_consistent_with_implementation")}, indent=1, default=float))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
