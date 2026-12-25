#!/usr/bin/env python3
"""Phase 14 P2: public CC0 texture sample expansion (<=72 new samples).

Extends the Phase 13 PolyHaven CC0 manifest (24 samples/category) with up to
24 additional samples per category (wood / stone / fabric; 72 new max, no
model calls), writing ``manifest_phase14.json`` with source URL, asset page,
license, bytes and sha256 for every sample (old + new).  Xet v2: public images
enter the fitter only; pixels never enter the renderer.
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
ADDITIONAL = 24


def _get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "p2s-phase14-texture-fetch/1.0"})
    with urllib.request.urlopen(req, timeout=60) as fh:
        return json.loads(fh.read().decode("utf-8"))


def _download(url: str, dst: Path) -> str:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() and dst.stat().st_size > 0:
        return hashlib.sha256(dst.read_bytes()).hexdigest()
    req = urllib.request.Request(url, headers={"User-Agent": "p2s-phase14-texture-fetch/1.0"})
    with urllib.request.urlopen(req, timeout=120) as fh:
        data = fh.read()
    dst.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def main() -> int:
    base = json.loads((DEST / "manifest_phase13.json").read_text(encoding="utf-8"))
    assets = _get_json(f"{API}/assets?t=textures")
    manifest = {
        "stage": "phase14_p2_texture_dataset_expansion",
        "provider": "PolyHaven",
        "license": "CC0",
        "provider_url": "https://polyhaven.com/license",
        "api_url": f"{API}/assets?t=textures",
        "base_manifest": "manifest_phase13.json",
        "base_manifest_sha256": hashlib.sha256(
            (DEST / "manifest_phase13.json").read_bytes()).hexdigest(),
        "api_assets_sha256": hashlib.sha256(
            json.dumps(assets, sort_keys=True).encode("utf-8")).hexdigest(),
        "additional_target_per_category": ADDITIONAL,
        "categories": {},
    }
    n_new = 0
    for category, keys in CATEGORIES.items():
        old = list((base.get("categories") or {}).get(category, {}).get("samples") or [])
        used = {s["asset_id"] for s in old}
        samples = list(old)
        candidates = []
        for asset_id, meta in sorted(assets.items()):
            cats = {str(c).lower() for c in (meta.get("categories") or [])}
            if asset_id not in used and any(k in cats for k in keys):
                candidates.append((asset_id, meta))
        added = 0
        for asset_id, meta in candidates:
            if added >= ADDITIONAL:
                break
            try:
                files = _get_json(f"{API}/files/{asset_id}")
                diffuse = files.get("Diffuse") or {}
                entry = diffuse.get("1k") or {}
                fmt = entry.get("jpg") or entry.get("png") or entry.get("png_linear")
                if not fmt or not fmt.get("url"):
                    continue
                url = fmt["url"]
                suffix = ".jpg" if "jpg" in entry else ".png"
                rel = f"polyhaven/{category}/{asset_id}{suffix}"
                dst = DEST / rel
                sha = _download(url, dst)
                samples.append({
                    "asset_id": asset_id, "file": rel, "source_url": url,
                    "asset_page": f"https://polyhaven.com/a/{asset_id}",
                    "license": "CC0", "bytes": dst.stat().st_size,
                    "sha256": sha, "categories": sorted(meta.get("categories") or []),
                    "phase14_added": True,
                })
                added += 1
                n_new += 1
                print(f"[texture-fetch14] {category} {asset_id}", flush=True)
            except Exception as exc:
                print(f"[texture-fetch14] skip {category}/{asset_id}: {exc}", flush=True)
            time.sleep(0.05)
        manifest["categories"][category] = {
            "n_samples": len(samples),
            "n_phase13": len(old),
            "n_added": added,
            "min_required": 20,
            "passed_min": len(samples) >= 20,
            "samples": samples,
        }
        print(f"[texture-fetch14] {category}: {len(samples)} samples (+{added})", flush=True)
    out = DEST / "manifest_phase14.json"
    out.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(f"WROTE {out} new_total={n_new}")
    return 0 if n_new <= 72 and all(
        v["passed_min"] for v in manifest["categories"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
