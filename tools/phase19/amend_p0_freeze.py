#!/usr/bin/env python3
"""Record P0 amendments in docs/phase19/p0_freeze.json (no re-freeze of
original before-hashes; verify_freeze honours amendments with before/after)."""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
for p in (str(ROOT / "src"), str(ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from tools.phase19.p0_freeze import (  # noqa: E402
    FROZEN_FILES, P18_EVIDENCE, P18_SCRIPTS, P19_EVIDENCE, attached_keys,
    _resolve,
)

MANIFEST = ROOT / "docs" / "phase19" / "p0_freeze.json"
REASONS = {
    "configs/gate_p19.yaml":
        "P0 amendment A1/A2/A3/A5 (design ruling 2026-12-27/28): recall gate v2 "
        "(GT visible surface coverage, per-object recall_new>=recall_old; "
        "nonempty view ratio disclosure-only), prompt rule v2 (phrase-first "
        "<=8 words, visible attribute + stable anchor, no long compound "
        "clauses), cleaning baselines sealed as probe; F3 positive gate "
        "parity removed (not in plan); A5 occlusion-aware reprojection "
        "precision (visible |z-depth|<=0.03m, ordered pairs denom>=32) + "
        "eligible GT denominator (visible views>=2 & V>=0.2). No threshold "
        "loosening.",
    "docs/phase19/protocol.md":
        "P0 amendment A1-A6: recall gate v2, prompt rule v2, cleaning probe "
        "sealed, residual-source three-column statement (mask 39 / chain 14 "
        "/ structural 31), A5 consistency instrument correction, A6 raw_orig "
        "guard anchor correction + stratified/sanity/fidelity disclosures. "
        "No threshold loosening.",
    "tools/phase19/final_gate.py":
        "P0 amendment: F3 gate aligned to plan (parity not required); "
        "supported combined checklist checks (d1+freeze, phase20+merge). "
        "No threshold loosening.",
    "tests/unit/metrics/test_phase19_gate.py":
        "P0 amendment: unit tests updated for recall gate v2, prompt rule v2, "
        "cleaning sealed.",
    "tools/phase19/p0_freeze.py":
        "P0 amendment: attached evidence list includes no_plan_link_rows.json "
        "and exposed attached_keys().",
    "docs/phase19/bridge_table.md":
        "P0 amendment: residual-source section 2b (mask 39/chain 14/"
        "structural 31; cleaning sealed; recall/prompt rule v2).",
    "runs_p19/p0/prompt_sensitivity.json":
        "P0 amendment A2: prompt_design_notes updated (in-sample schema "
        "validation, not P1 prompt set; prompt rule v2).",
    "runs_p19/p0/specs.json":
        "P0 amendment A1-A6: machine-readable recall gate v2, prompt rule v2, "
        "cleaning sealed, residual-source fields, no_plan_link appendix, A5 "
        "occlusion-aware consistency + eligible denominator, A6 P1 "
        "disclosure parameters.",
    "runs_p19/p0/bridge_table.json":
        "P0 amendment A1-A4: residual-source fields + prompt rule v2 + "
        "recall gate v2 + sealed cleaning.",
    "runs_p19/p0/no_plan_link_rows.json":
        "P0 appendix added per design ruling 2026-12-27 (no_plan_link rows).",
}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reason-extra", action="append", default=None)
    args = parser.parse_args(argv)
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    files = dict(manifest.get("files") or {})
    attached = dict(manifest.get("attached_files") or {})
    amendments = dict(manifest.get("amendments") or {})
    now = _dt.datetime.now().astimezone().isoformat(timespec="seconds")
    reasons = dict(REASONS)
    for item in args.reason_extra or []:
        key, _, reason = item.partition("=")
        reasons[key] = reason
    changed: list[str] = []
    # include all currently listed attached keys (new keys added at current hash)
    for key in attached_keys():
        if key not in attached:
            attached[key] = sha(_resolve(key))
            changed.append(f"added:{key}")
        elif key not in files:
            cur = sha(_resolve(key))
            if cur != attached[key]:
                rec = dict(amendments.get(key) or {})
                hist = list(rec.get("history") or [])
                hist.append({"hash": rec.get("current_hash") or attached[key],
                             "reason": rec.get("reason"),
                             "replaced_at": rec.get("amended_at")})
                rec.update({"before_hash": rec.get("before_hash") or attached[key],
                            "current_hash": cur,
                            "reason": reasons.get(key, "P0 amendment (design ruling 2026-12-27)"),
                            "amended_at": now, "history": hist})
                amendments[key] = rec
                changed.append(f"amended:{key}")
    for key in FROZEN_FILES:
        if key not in files:
            files[key] = sha(_resolve(key))
            changed.append(f"added:{key}")
            continue
        cur = sha(_resolve(key))
        if cur != files[key]:
            rec = dict(amendments.get(key) or {})
            hist = list(rec.get("history") or [])
            if rec.get("current_hash"):
                hist.append({"hash": rec["current_hash"],
                             "reason": rec.get("reason"),
                             "replaced_at": rec.get("amended_at")})
            rec.update({"before_hash": rec.get("before_hash") or files[key],
                        "current_hash": cur,
                        "reason": reasons.get(key, "P0 amendment (design ruling 2026-12-27)"),
                        "amended_at": now, "history": hist})
            amendments[key] = rec
            changed.append(f"amended:{key}")
    manifest["files"] = files
    manifest["attached_files"] = attached
    manifest["amendments"] = amendments
    MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False)
                        + "\n", encoding="utf-8")
    print(json.dumps({"changed": changed,
                      "n_amendments": len(amendments)}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
