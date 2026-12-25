#!/usr/bin/env python3
"""Phase 13 P2: fetch public CC0 texture samples (PolyHaven) for the prior library.

CP0-approved public texture dataset: PolyHaven (CC0).  Downloads a
deterministic subset (>=20 samples per category) of 1k diffuse textures for
wood / stone / fabric into /mnt/E/pixel2sim/datasets/textures/polyhaven/ and
writes a source manifest with URL, license and sha256 per file.

    python3 tools/phase13/fetch_texture_dataset.py
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
import urllib.request
from pathlib import Path

DEST = Path("/mnt/E/pixel2sim/datasets/textures")
API = "https://api.polyhaven.com"
CATEGORIES = {
    "wood": ("wood",),
    "stone": ("rock", "stone"),
    "fabric": ("fabric",),
}
PER_CATEGORY = 24
MIN_SAMPLES = 20


def _get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "p2s-phase13-texture-fetch/1.0"})
    with urllib.request.urlopen(req, timeout=60) as fh:
        return json.loads(fh.read().decode("utf-8"))


def _download(url: str, dst: Path) -> str:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() and dst.stat().st_size > 0:
        return hashlib.sha256(dst.read_bytes()).hexdigest()
    req = urllib.request.Request(url, headers={"User-Agent": "p2s-phase13-texture-fetch/1.0"})
    with urllib.request.urlopen(req, timeout=120) as fh:
        data = fh.read()
    dst.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def main() -> int:
    assets = _get_json(f"{API}/assets?t=textures")
    manifest = {
        "stage": "phase13_p2_texture_dataset",
        "provider": "PolyHaven",
        "license": "CC0",
        "provider_url": "https://polyhaven.com/license",
        "api_url": f"{API}/assets?t=textures",
        "api_assets_sha256": hashlib.sha256(
            json.dumps(assets, sort_keys=True).encode("utf-8")).hexdigest(),
        "per_category_target": PER_CATEGORY,
        "categories": {},
    }
    for category, keys in CATEGORIES.items():
        ids = []
        for asset_id, meta in sorted(assets.items()):
            cats = {str(c).lower() for c in (meta.get("categories") or [])}
            if any(k in cats for k in keys):
                ids.append(asset_id)
        chosen = []
        for asset_id in ids:
            if len(chosen) >= PER_CATEGORY:
                break
            try:
                files = _get_json(f"{API}/files/{asset_id}")
                diffuse = (files.get("Diffuse") or {})
                entry = diffuse.get("1k") or {}
                fmt = entry.get("jpg") or entry.get("png") or entry.get("png_linear")
                if not fmt or not fmt.get("url"):
                    continue
                url = fmt["url"]
                suffix = ".jpg" if "jpg" in entry else ".png"
                rel = f"polyhaven/{category}/{asset_id}{suffix}"
                dst = DEST / rel
                sha = _download(url, dst)
                chosen.append({
                    "asset_id": asset_id, "file": rel,
                    "source_url": url,
                    "asset_page": f"https://polyhaven.com/a/{asset_id}",
                    "license": "CC0",
                    "bytes": dst.stat().st_size,
                    "sha256": sha,
                    "categories": sorted(meta.get("categories") or []),
                })
                print(f"[texture-fetch] {category} {asset_id} {dst.stat().st_size} B", flush=True)
            except Exception as exc:  # pragma: no cover - network path
                print(f"[texture-fetch] skip {category}/{asset_id}: {exc}", flush=True)
            time.sleep(0.05)
        manifest["categories"][category] = {
            "n_samples": len(chosen),
            "min_required": MIN_SAMPLES,
            "passed_min": len(chosen) >= MIN_SAMPLES,
            "samples": chosen,
        }
        print(f"[texture-fetch] {category}: {len(chosen)} samples", flush=True)
    out = DEST / "manifest_phase13.json"
    out.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(f"WROTE {out}")
    ok = all(v["passed_min"] for v in manifest["categories"].values())
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
