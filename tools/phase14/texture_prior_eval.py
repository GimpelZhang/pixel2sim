#!/usr/bin/env python3
"""Phase 14 P2: fit and validate the corrected texture prior library.

Fits the fit-quality-corrected (exemplar-subclass) prior library from the
Phase 14 CC0 manifest (Phase 13 24 samples/category + <=72 new samples; no
model calls) and writes ``runs_p14/p2/{texture_prior_library,
texture_prior_library_summary}.json``.

    python3 tools/phase14/texture_prior_eval.py --stage fit
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

RUNS = Path("/mnt/E/pixel2sim/runs_p14/p2")
MANIFEST = Path("/mnt/E/pixel2sim/datasets/textures/manifest_phase14.json")
DATASET_ROOT = Path("/mnt/E/pixel2sim/datasets/textures")


def _write(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                               default=float) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", default="fit", choices=["fit", "summary"])
    parser.add_argument("--manifest", default=str(MANIFEST))
    parser.add_argument("--dataset-root", default=str(DATASET_ROOT))
    parser.add_argument("--out-root", default=str(RUNS))
    args = parser.parse_args(argv)
    from p2s.appearance.texture_prior import (HOLDOUT_THRESHOLD_MAX,
                                              fit_prior_library_v2)

    out_root = Path(args.out_root)
    lib_path = out_root / "texture_prior_library.json"
    if args.stage == "fit":
        library = fit_prior_library_v2(args.manifest, args.dataset_root, lib_path)
    else:
        library = json.loads(lib_path.read_text(encoding="utf-8"))
    cats = library.get("categories") or {}
    summary_categories = {}
    for cat, entry in cats.items():
        summary_categories[cat] = {
            "n_samples": entry.get("n_samples"),
            "n_train": entry.get("n_train"),
            "n_holdout": entry.get("n_holdout"),
            "n_prototypes": entry.get("n_prototypes"),
            "param_hash": entry.get("param_hash"),
            "fit_params": entry.get("fit_params"),
            "selection_rule": entry.get("selection_rule"),
            "holdout": entry.get("holdout"),
            "fit_quality_correction": entry.get("fit_quality_correction"),
        }
    passed = bool(
        len(cats) >= 3
        and all(int(e.get("n_samples") or 0) >= 20 for e in cats.values())
        and all((e.get("holdout") or {}).get("passed") is True
                for e in cats.values())
        and all(e.get("param_hash") for e in cats.values()))
    summary = {
        "stage": "phase14_p2_texture_prior_library",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "library_file": str(lib_path),
        "schema_version": library.get("schema_version"),
        "provider": library.get("provider"),
        "license": library.get("license"),
        "categories_count": len(cats),
        "categories": summary_categories,
        "schema_recorded": True,
        "fit_quality_correction_recorded": bool(
            library.get("fit_quality_correction_recorded")),
        "fit_quality_correction": library.get("fit_quality_correction"),
        "holdout_threshold_max": HOLDOUT_THRESHOLD_MAX,
        "passed": passed,
    }
    _write(out_root / "texture_prior_library_summary.json", summary)
    print(json.dumps({
        "categories": {c: {
            "n_samples": e.get("n_samples"),
            "n_prototypes": e.get("n_prototypes"),
            "primary_residual": (e.get("holdout") or {}).get("primary_residual_median"),
            "corrected_residual": (e.get("holdout") or {}).get("residual_median"),
            "holdout_passed": (e.get("holdout") or {}).get("passed"),
        } for c, e in summary_categories.items()},
        "passed": passed,
    }, indent=1))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
