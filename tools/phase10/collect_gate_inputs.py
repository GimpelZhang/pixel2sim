#!/usr/bin/env python3
"""Phase 10 P7: assemble final_gate input values from task summaries.

Reads the per-task summary artifacts under ``runs_p10`` (plus the P0 residual
decomposition) and writes ``runs_p10/final_gate_inputs.json``; then evaluates
the frozen gate config via ``tools/phase10/final_gate.py`` to produce
``runs_p10/final_gate.json``.

    python3 tools/phase10/collect_gate_inputs.py
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_RUNS = Path("/mnt/E/pixel2sim/runs_p10")


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def collect(runs_root: Path = DEFAULT_RUNS,
            repo_root: Path = ROOT) -> dict[str, Any]:
    f1s = _read(runs_root / "p1" / "placement_summary.json")
    f2s = _read(runs_root / "p2" / "room_structure_summary.json")
    f3s = _read(runs_root / "p3" / "measure_evidence_summary.json")
    f4s = _read(runs_root / "p4" / "model_critic_pilot.json")
    f5s = _read(runs_root / "p5" / "real_photos_summary.json")
    f6s = _read(runs_root / "p6" / "judge_artic_summary.json")
    f7s = _read(runs_root / "p7" / "closeout_summary.json")
    residual = _read(runs_root / "p0" / "placement_residual.json")
    residual_doc = repo_root / "docs" / "phase10" / "placement_residual.md"
    f1 = {
        "obj_at_25": f1s.get("obj_at_25"),
        "pair_at_10cm": f1s.get("pair_at_10cm"),
        "ocd_cm": f1s.get("ocd_cm"),
        "residual_decomposition_recorded": bool(residual and residual_doc.exists()
                                                and residual.get("decomposition")),
        "attribution": f1s.get("attribution"),
    } if (f1s or residual) else {}
    f2 = {
        "scene_dinov3": f2s.get("scene_dinov3"),
        "closed_coverage_fixed_denominator_percent": f2s.get(
            "closed_coverage_fixed_denominator_percent"),
        "structure_geometry_scenes": f2s.get("structure_geometry_scenes"),
        "clean_render_audit": f2s.get("clean_render_audit") or {},
        "structure_area_ratio": f2s.get("structure_area_ratio"),
    } if f2s else {}
    f3 = {
        "low_untrusted_fraction": f3s.get("low_untrusted_fraction"),
        "fixture_priors_hit_rate": f3s.get("fixture_priors_hit_rate"),
        "fixture_priors_missing_categories_filled": f3s.get(
            "fixture_priors_missing_categories_filled"),
        "recheck_success_rate": f3s.get("recheck_success_rate"),
        "negative_sample_false_deletion": f3s.get("negative_sample_false_deletion"),
    } if f3s else {}
    f4 = dict(f4s) if f4s else {}
    f5 = {
        "ycb_c5_passed": f5s.get("ycb_c5_passed"),
        "lighting_boundary_passed": f5s.get("lighting_boundary_passed"),
        "executability_percent": f5s.get("executability_percent"),
        "material_delta_e": f5s.get("material_delta_e"),
        "hb_contrast_completed": bool(f5s.get("hb_contrast_completed")),
    } if f5s else {}
    f6 = dict(f6s) if f6s else {}
    f7 = dict(f7s) if f7s else {}
    return {"F1": f1, "F2": f2, "F3": f3, "F4": f4, "F5": f5, "F6": f6, "F7": f7}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs-root", default=str(DEFAULT_RUNS))
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)
    runs_root = Path(args.runs_root)
    inputs = collect(runs_root)
    out = Path(args.out) if args.out else runs_root / "final_gate_inputs.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(inputs, indent=2, ensure_ascii=False, default=float) + "\n",
                   encoding="utf-8")
    print(f"WROTE {out}")
    from tools.phase10.final_gate import main as gate_main
    return gate_main(["--summary", str(out),
                      "--out", str(runs_root / "final_gate.json")])


if __name__ == "__main__":
    raise SystemExit(main())
