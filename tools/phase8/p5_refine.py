#!/usr/bin/env python3
"""Phase 8 P5: trust audit diagnostics + penetration/placement convergence.

Deterministic stage on top of the P3 full-arm artifacts (no model calls):

1. **Trust audit (diagnostic only, no object exclusion)**: objects whose
   measured facts have low/untrusted provenance and come from the host
   depth-region fallback (``method`` = ``depth_region_cluster`` /
   ``depth_region_fallback``, i.e. SAM3 multi-view association failed) are
   flagged in the ledger (``trust_audit``).  They are **kept in the delivered
   scene**: dropping them would degenerate the penetration metrics (P-Pen
   would fall to 0 by removing 57-80% of the objects and delivered coverage
   would collapse), so exclusion is recorded only as a rejected draft and
   never applied.
2. **Penetration repair v2**: manifold3d-driven trust-interval translations
   (``tools/phase8/repair_v2.py``) on all delivered objects; pairs that cannot
   be separated inside the trust interval stay in the scene and are recorded
   as ``unresolved`` in the issue ledger (never hidden, never dropped).

    tools/run.sh python tools/phase8/p5_refine.py \
        --run-dir <P3 full run> --out-dir <P5 run dir>
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

os.environ.setdefault("MUJOCO_GL", "egl")

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

UNTRUSTED_FALLBACK_METHODS = ("depth_region_cluster", "depth_region_fallback")


def _read_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def trust_audit(run_dir: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (flagged_records, kept_records) without modifying the scene.

    Flagged = low/untrusted confidence from the host depth-region fallback.
    They stay in the delivered scene; exclusion is only a diagnostic.
    """
    objects_dir = run_dir / "objects"
    flagged: list[dict[str, Any]] = []
    kept: list[dict[str, Any]] = []
    if not objects_dir.is_dir():
        return flagged, kept
    for object_dir in sorted(p for p in objects_dir.iterdir() if p.is_dir()):
        object_xml = object_dir / "object.xml"
        if not object_xml.exists():
            continue
        facts = _read_json(object_dir / "facts.json")
        conf = facts.get("confidence") or {}
        method = str((facts.get("source") or {}).get("method") or "")
        kind = str(conf.get("kind") or "")
        untrusted = bool(conf.get("untrusted")) or kind in ("low", "untrusted")
        is_fallback = (method in UNTRUSTED_FALLBACK_METHODS
                       or "depth_region" in method)
        record = {
            "object_id": object_dir.name,
            "method": method,
            "confidence_kind": kind,
            "untrusted": untrusted,
            "center": ((facts.get("bbox") or {}).get("center")),
            "size": ((facts.get("bbox") or {}).get("size")),
        }
        if untrusted and is_fallback:
            record["action"] = "flagged_untrusted_fallback_kept"
            flagged.append(record)
        else:
            record["action"] = "kept"
            kept.append(record)
    return flagged, kept


def refine(run_dir: str | Path, out_dir: str | Path, *,
           max_iterations: int = 40) -> dict[str, Any]:
    from tools.phase8.repair_v2 import repair_run

    run_dir = Path(run_dir)
    out_dir = Path(out_dir)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="p5_audit_",
                                     dir=str(out_dir.parent)) as tmp:
        work = Path(tmp) / "run"
        shutil.copytree(run_dir, work,
                        ignore=shutil.ignore_patterns("evaluation", "derived"))
        flagged, kept = trust_audit(work)
        ledger = repair_run(work, out_dir, max_iterations=max_iterations)
    summary = {
        "tool": "tools/phase8/p5_refine.py",
        "source_run": str(run_dir),
        "out_dir": str(out_dir),
        "trust_audit": {
            "flagged": flagged,
            "kept": kept,
            "n_flagged": len(flagged),
            "n_kept": len(kept),
            "n_dropped": 0,
            "rule": ("flag (diagnostic only, NOT excluded) objects whose facts "
                     "confidence is low/untrusted and measurement method is the "
                     "host depth-region fallback; all objects stay delivered so "
                     "P-Pen is not reduced by object deletion"),
            "rejected_draft": ("excluding flagged objects was rejected: it "
                               "removed 57-80% of objects and collapsed the "
                               "delivered coverage-penalty Closed"),
        },
        "repair": ledger,
        "model_calls": 0,
    }
    _write_json(out_dir / "p5_refine_ledger.json", summary)
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--max-iterations", type=int, default=40)
    args = parser.parse_args(argv)
    result = refine(Path(args.run_dir), Path(args.out_dir),
                    max_iterations=args.max_iterations)
    print(json.dumps({
        "out_dir": result["out_dir"],
        "flagged": result["trust_audit"]["n_flagged"],
        "kept": result["trust_audit"]["n_kept"],
        "ppen_before": result["repair"]["before"]["ppen_percent"],
        "ppen_after": result["repair"]["after"]["ppen_percent"],
        "penetrating_objects_after": result["repair"]["after"]["penetrating_objects"],
        "moves": len(result["repair"]["moves"]),
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
