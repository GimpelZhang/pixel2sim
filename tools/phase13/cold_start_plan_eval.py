#!/usr/bin/env python3
"""Phase 13 P3: cold-start (cache disabled) planning evidence-power evaluation.

Evidence-power statement (F3④): the pipeline Jaccard 1.0 only proves cache
determinism.  This tool builds the three planning columns:

  * pipeline column  - cache replay (``plan_stability.json``; cache hit rate,
                       Jaccard, calls);
  * cold-start column- cache disabled rerun (``plan_stability_cold_start.json``;
                       fresh LLM calls, Jaccard, calls);
  * bare LLM column  - the mandated disclosure 0.352 (0.25-0.50, P12 measured)
                       carried verbatim; the pipeline column may not replace it.

    tools/run.sh python tools/phase13/cold_start_plan_eval.py            # report
    P2S_RUN_NETWORK=host tools/run.sh python tools/phase13/cold_start_plan_eval.py --run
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

SCENES = ["000050", "000055", "000049", "000057", "000051"]
OUT = Path("/mnt/E/pixel2sim/runs_p13/p3")
BARE_DISCLOSURE = {"mean": 0.352, "range": [0.25, 0.50],
                   "source": "P12 measured (real_photos_v8)"}


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _mean_jaccard(payload: dict[str, Any]) -> float | None:
    vals = [((v or {}).get("jaccard") or {}).get("ids_jaccard")
            for v in (payload.get("scenes") or {}).values()
            if isinstance(v, dict)]
    vals = [float(x) for x in vals if x is not None]
    return float(sum(vals) / len(vals)) if vals else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true",
                        help="run the cold-start (cache disabled) planning probe")
    parser.add_argument("--out-root", default=str(OUT))
    parser.add_argument("--scenes", default=",".join(SCENES))
    args = parser.parse_args(argv)
    out_root = Path(args.out_root)
    out_root.mkdir(parents=True, exist_ok=True)
    if args.run:
        import tools.phase11.plan_stability as ps
        ps.main(["--scenes", args.scenes,
                 "--out", str(out_root / "plan_stability_cold_start.json"),
                 "--out-name", "plan_stability_cold_start.json",
                 "--no-cache"])
    pipeline = _read(out_root / "plan_stability.json")
    cold = _read(out_root / "plan_stability_cold_start.json")
    hits = [bool((((v or {}).get("cache") or {}).get("a_hit"))
                 and (((v or {}).get("cache") or {}).get("b_hit")))
            for v in (pipeline.get("scenes") or {}).values()
            if isinstance(v, dict)]
    report = {
        "stage": "phase13_p3_cold_start_plan",
        "pipeline_column": {
            "jaccard_mean": _mean_jaccard(pipeline),
            "cache_hit_rate": (sum(hits) / len(hits)) if hits else None,
            "scenes": len([v for v in (pipeline.get("scenes") or {}).values()
                           if isinstance(v, dict)]),
        },
        "cold_start_column": {
            "jaccard_mean": _mean_jaccard(cold),
            "scenes": {
                k: ((v or {}).get("jaccard") or {}) for k, v in
                (cold.get("scenes") or {}).items() if isinstance(v, dict)},
            "calls": {
                k: {"a": ((v or {}).get("usage") or {}).get("a"),
                    "b": ((v or {}).get("usage") or {}).get("b")}
                for k, v in (cold.get("scenes") or {}).items()
                if isinstance(v, dict)},
        },
        "bare_llm_column": dict(BARE_DISCLOSURE),
        "note": ("pipeline Jaccard 1.0 proves cache determinism only; the "
                 "cold-start column is the cache-disabled rerun evidence; the "
                 "bare LLM disclosure is mandatory and cannot be replaced by "
                 "the pipeline column"),
    }
    out = out_root / "cold_start_plan_summary.json"
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False,
                              default=float) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=1, default=float))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
