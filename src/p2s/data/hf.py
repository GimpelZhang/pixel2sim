"""NeoWorld-10K download helpers (T1).

The dataset is public (`gated: false`), so no token is needed and none is ever
stored here.  Large files live under ``$P2S_DATA_ROOT/datasets/NeoWorld-10K``
(default ``/mnt/E/pixel2sim``); the HuggingFace cache is ``$HF_HOME``.
"""

from __future__ import annotations

import json
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Iterable

REPO_ID = "Doxi-AI/NeoWorld-10K"
DEFAULT_DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
LIGHT_PATTERNS = ["objects/*/*.json", "objects/*/object.urdf"]
SKIP_SUFFIXES = (".usdz", ".blend")


def dataset_dir(root: str | Path | None = None) -> Path:
    return Path(root) if root else DEFAULT_DATA_ROOT / "datasets" / "NeoWorld-10K"


def manifest_path(root: str | Path | None = None) -> Path:
    return dataset_dir(root) / "manifest.jsonl"


def _ensure_hf_env() -> None:
    os.environ.setdefault("HF_HOME", "/mnt/E/E_cache/hf")


def fetch_manifest(root: str | Path | None = None, force: bool = False) -> Path:
    """Download only manifest.jsonl via snapshot_download."""
    from huggingface_hub import snapshot_download

    _ensure_hf_env()
    dest = dataset_dir(root)
    dest.mkdir(parents=True, exist_ok=True)
    target = manifest_path(root)
    if target.exists() and not force:
        return target
    snapshot_download(REPO_ID, repo_type="dataset", local_dir=str(dest),
                      allow_patterns=["manifest.jsonl"], max_workers=4)
    if not target.exists():
        raise FileNotFoundError(f"manifest not downloaded to {target}")
    return target


def fetch_light(root: str | Path | None = None, workers: int = 16) -> Path:
    """Round 1: articulation/physics/meta JSON + object.urdf for all assets.

    Driven file-by-file from manifest.jsonl rather than snapshot_download:
    progress lines every ``progress_every`` files keep the watchdog's stall
    detector informed, and a 100k-file repository listing is avoided.
    """
    dest = dataset_dir(root)
    dest.mkdir(parents=True, exist_ok=True)
    manifest = load_manifest(root)
    files: list[str] = []
    for entry in manifest:
        meta = entry.get("files") or {}
        for key in ("annotations", "physics", "meta", "urdf"):
            path = meta.get(key)
            if path:
                files.append(path)
    result = _fetch_files(files, dest, workers=workers, label="fetch-light")
    if result["failures"]:
        raise RuntimeError(f"{len(result['failures'])} light files failed: "
                           f"{result['failures'][:3]}")
    return dest


def load_manifest(root: str | Path | None = None) -> list[dict[str, Any]]:
    path = manifest_path(root)
    with path.open(encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def load_samples(path: str | Path) -> list[dict[str, Any]]:
    with Path(path).open(encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def sample_paths(entry: dict[str, Any], include_renders: bool = True) -> list[str]:
    """All manifest paths for one asset except usdz/blend."""
    paths: list[str] = []
    for value in entry.get("files", {}).values():
        if isinstance(value, str):
            paths.append(value)
    paths.extend(entry.get("parts") or [])
    paths.extend(entry.get("collisions") or [])
    if include_renders:
        paths.extend((entry.get("renders") or {}).values())
    out = []
    seen = set()
    for p in paths:
        if p.lower().endswith(SKIP_SUFFIXES) or p in seen:
            continue
        seen.add(p)
        out.append(p)
    return out


def _download_one(filename: str, dest: Path, attempts: int = 3) -> tuple[str, str | None]:
    from huggingface_hub import hf_hub_download

    _ensure_hf_env()
    target = dest / filename
    if target.exists() and target.stat().st_size > 0:
        return filename, None
    last: str | None = None
    for attempt in range(1, attempts + 1):
        try:
            hf_hub_download(REPO_ID, filename, repo_type="dataset", local_dir=str(dest))
            if target.exists() and target.stat().st_size > 0:
                return filename, None
            last = "downloaded file missing or empty"
        except Exception as exc:  # network/transient
            last = f"{type(exc).__name__}: {exc}"
        time.sleep(min(2 ** attempt, 10))
    return filename, last


def _fetch_files(files: list[str], dest: Path, workers: int, label: str,
                 progress_every: int = 100) -> dict[str, Any]:
    files = list(dict.fromkeys(files))
    done = 0
    failures: list[dict[str, str]] = []
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(_download_one, f, dest): f for f in files}
        for fut in as_completed(futures):
            name, err = fut.result()
            done += 1
            if err:
                failures.append({"file": name, "error": err})
            if done % progress_every == 0 or done == len(files):
                print(f"[{label}] {done}/{len(files)} files, "
                      f"{len(failures)} failures, {time.time() - t0:.0f}s", flush=True)
    return {"files": len(files), "downloaded": len(files) - len(failures),
            "failures": failures, "seconds": round(time.time() - t0, 1)}


def fetch_samples(root: str | Path | None, samples: Iterable[dict[str, Any]],
                  workers: int = 16, include_renders: bool = True,
                  progress_every: int = 100) -> dict[str, Any]:
    """Round 2: fetch every non-usdz/non-blend file for the sampled assets."""
    dest = dataset_dir(root)
    files: list[str] = []
    for entry in samples:
        files.extend(sample_paths(entry, include_renders=include_renders))
    return _fetch_files(files, dest, workers=workers, label="fetch-samples",
                        progress_every=progress_every)


def fetch_renders(root: str | Path | None = None, workers: int = 16,
                  progress_every: int = 200) -> dict[str, Any]:
    """Phase 3 P2: fetch the 4 render images for every manifest asset.

    Already-present files are skipped, so re-running after an interruption
    resumes.  Returns the ``_fetch_files`` summary.
    """
    manifest = load_manifest(root)
    files: list[str] = []
    for entry in manifest:
        files.extend((entry.get("renders") or {}).values())
    return _fetch_files(files, dataset_dir(root), workers=workers,
                        label="fetch-renders", progress_every=progress_every)


def fetch_asset_files(object_ids: Iterable[str], root: str | Path | None = None,
                      workers: int = 8) -> dict[str, Any]:
    """Fetch the meshes (``parts/`` glb files) for a handful of assets.

    Used by P3 after selecting the 20 test objects: the light round fetched only
    JSON/URDF, while rendering needs the per-link meshes.
    """
    manifest = {entry["object_id"]: entry for entry in load_manifest(root)}
    files: list[str] = []
    missing: list[str] = []
    for object_id in object_ids:
        entry = manifest.get(object_id)
        if entry is None:
            missing.append(object_id)
            continue
        files.extend(entry.get("parts") or [])
        mesh = (entry.get("files") or {}).get("mesh")
        if mesh:
            files.append(mesh)
    result = _fetch_files(list(dict.fromkeys(files)), dataset_dir(root),
                          workers=workers, label="fetch-assets",
                          progress_every=50)
    result["unknown_objects"] = missing
    return result
