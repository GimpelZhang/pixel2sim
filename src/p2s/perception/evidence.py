"""Evidence-pack I/O with source tags (P5 step 5).

Layout under ``evidence/``::

    mask/<view>.npy                     object mask          source: predicted
    mask_text/<view>.npy                text-only SAM mask   source: predicted
    mask_parts/<link>/<view>.npy        per-Link mask        source: predicted
    depth/<view>.npy                    aligned depth (m)    source: aligned
    depth_raw/<view>.npy                model depth (m)      source: predicted
    meta.json                           sources and alignment diagnostics
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

SOURCES = ("ground_truth", "predicted", "aligned")


def write_evidence(out_dir: str | Path, object_masks: dict[str, np.ndarray],
                   part_masks: dict[str, dict[str, np.ndarray]],
                   depths: dict[str, np.ndarray],
                   raw_depths: dict[str, np.ndarray] | None = None,
                   meta: dict[str, Any] | None = None,
                   text_masks: dict[str, np.ndarray] | None = None) -> Path:
    out = Path(out_dir)
    for view, mask in object_masks.items():
        path = out / "mask" / f"{view}.npy"
        path.parent.mkdir(parents=True, exist_ok=True)
        np.save(path, np.asarray(mask, dtype=bool))
    for view, mask in (text_masks or {}).items():
        path = out / "mask_text" / f"{view}.npy"
        path.parent.mkdir(parents=True, exist_ok=True)
        np.save(path, np.asarray(mask, dtype=bool))
    for link, per_view in part_masks.items():
        for view, mask in per_view.items():
            path = out / "mask_parts" / link / f"{view}.npy"
            path.parent.mkdir(parents=True, exist_ok=True)
            np.save(path, np.asarray(mask, dtype=bool))
    for view, depth in depths.items():
        path = out / "depth" / f"{view}.npy"
        path.parent.mkdir(parents=True, exist_ok=True)
        np.save(path, np.asarray(depth, dtype=np.float32))
    for view, depth in (raw_depths or {}).items():
        path = out / "depth_raw" / f"{view}.npy"
        path.parent.mkdir(parents=True, exist_ok=True)
        np.save(path, np.asarray(depth, dtype=np.float32))
    payload = {"sources": {"object_mask": "predicted", "part_mask": "predicted",
                           "depth": "aligned", "depth_raw": "predicted"}}
    payload.update(meta or {})
    (out / "meta.json").write_text(json.dumps(payload, indent=2) + "\n",
                                   encoding="utf-8")
    return out


def load_evidence(out_dir: str | Path) -> dict[str, Any]:
    out = Path(out_dir)
    meta = json.loads((out / "meta.json").read_text(encoding="utf-8"))
    object_masks: dict[str, np.ndarray] = {}
    for path in sorted((out / "mask").glob("*.npy")):
        object_masks[path.stem] = np.load(path).astype(bool)
    parts: dict[str, dict[str, np.ndarray]] = {}
    for link_dir in sorted((out / "mask_parts").glob("*")):
        parts[link_dir.name] = {p.stem: np.load(p).astype(bool)
                                for p in sorted(link_dir.glob("*.npy"))}
    depths = {p.stem: np.load(p).astype(np.float32)
              for p in sorted((out / "depth").glob("*.npy"))}
    raw = {p.stem: np.load(p).astype(np.float32)
           for p in sorted((out / "depth_raw").glob("*.npy"))}
    return {"meta": meta, "object_masks": object_masks, "part_masks": parts,
            "depths": depths, "raw_depths": raw}
