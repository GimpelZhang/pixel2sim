#!/usr/bin/env python3
"""Phase 9 P0/F7②: pin the DINOv3 weight version and verify Phase 8 consistency.

Records the model name, HF snapshot revision, weight file SHA-256 and the
code default used by both Phase 8 and Phase 9 evaluation.  The Phase 8 clean
baseline was produced with ``p2s.metrics.similarity._dinov3`` default
(``vit_base_patch16_dinov3.lvd1689m``) loaded from the local HF cache; this
script verifies the default name in source and the single cached snapshot hash.

    python3 tools/phase9/pin_dinov3.py --out docs/phase9/dinov3_weights.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HF_CACHE = Path("/mnt/E/E_cache/hf/hub")
MODEL_REPO = "models--timm--vit_base_patch16_dinov3.lvd1689m"
EXPECTED_REV = "c6a5fb7d12bbd3cf3b0079253141c3332aaed7da"
EXPECTED_MODEL_NAME = "vit_base_patch16_dinov3.lvd1689m"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(ROOT / "docs" / "phase9" / "dinov3_weights.json"))
    parser.add_argument("--hf-cache", default=str(HF_CACHE))
    args = parser.parse_args(argv)
    repo_dir = Path(args.hf_cache) / MODEL_REPO
    snapshots = sorted(p for p in (repo_dir / "snapshots").iterdir() if p.is_dir())
    if len(snapshots) != 1:
        raise SystemExit(f"expected exactly one snapshot, found {[p.name for p in snapshots]}")
    snap = snapshots[0]
    weights = snap / "model.safetensors"
    if not weights.exists():
        raise SystemExit(f"missing weights: {weights}")
    # Verify the code default matches the pinned model name.
    sim_src = (ROOT / "src" / "p2s" / "metrics" / "similarity.py").read_text(encoding="utf-8")
    m = re.search(r'def _dinov3\(device: str, model_name: str = "([^"]+)"', sim_src)
    code_default = m.group(1) if m else None
    ref_file = repo_dir / "refs" / "main"
    ref_rev = ref_file.read_text(encoding="utf-8").strip() if ref_file.exists() else None
    from tools.phase8.paper_compare import SCENES  # noqa: E402
    baseline_file = Path("/mnt/E/pixel2sim/runs_p8/p6/appearance_only_summary.json")
    payload = {
        "model_name": EXPECTED_MODEL_NAME,
        "code_default_model_name": code_default,
        "code_default_matches": code_default == EXPECTED_MODEL_NAME,
        "hf_repo_dir": str(repo_dir),
        "snapshot_rev": snap.name,
        "refs_main": ref_rev,
        "snapshot_matches_expected": snap.name == EXPECTED_REV,
        "weights_file": str(weights),
        "weights_size_bytes": weights.stat().st_size,
        "weights_sha256": sha256_file(weights),
        "phase8_baseline_summary": str(baseline_file),
        "phase8_baseline_exists": baseline_file.exists(),
        "phase8_baseline_scene_count": len(SCENES),
        "consistency_verified": bool(
            code_default == EXPECTED_MODEL_NAME
            and snap.name == EXPECTED_REV
            and weights.exists()
            and baseline_file.exists()),
        "note": ("Phase 8 baseline (runs_p8/p7/final_appearance_only) and Phase 9 "
                 "evaluation both call p2s.metrics.similarity.encode_images "
                 "(encoder='dinov3') which loads this single cached snapshot via "
                 "timm.create_model(model_name, pretrained=True)."),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(json.dumps({k: payload[k] for k in ("model_name", "snapshot_rev",
                                               "weights_sha256",
                                               "consistency_verified")}))
    return 0 if payload["consistency_verified"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
