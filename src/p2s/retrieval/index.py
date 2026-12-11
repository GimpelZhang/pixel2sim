"""NeoWorld-10K retrieval index (Phase 3 P2).

Build (one command, reproducible):

    python -m p2s.retrieval.index build --root /mnt/E/pixel2sim/retrieval

Image queries use the frozen DINOv3 embedding; text queries score the stored
category metadata (category / category_name / family / subfamily), because DINOv3
has no text tower.  Stored records also carry the kinematic structure (links and
joints) needed by the few-shot assembler.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import math
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG = REPO_ROOT / "configs" / "retrieval.yaml"
DEFAULT_ROOT = Path("/mnt/E/pixel2sim/retrieval")
DEFAULT_DATASET = Path("/mnt/E/pixel2sim/datasets/NeoWorld-10K")


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def _json_write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    tmp.replace(path)


def _structure(articulation_path: Path) -> dict[str, Any]:
    try:
        data = json.loads(articulation_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"n_links": 0, "n_joints": 0, "links": [], "joints": []}
    links = [link.get("name") for link in data.get("links") or []]
    joints = [{
        "name": joint.get("name"),
        "type": joint.get("joint_type"),
        "parent": joint.get("parent"),
        "child": joint.get("child"),
    } for joint in data.get("joints") or []]
    return {"n_links": len(links), "n_joints": len(joints),
            "links": links, "joints": joints}


def _view_paths(dataset: Path, entry: Mapping[str, Any]) -> list[str]:
    renders = entry.get("renders") or {}
    return [str(dataset / renders[name]) for name in ("front", "isometric", "side", "top")
            if name in renders]


def _record(dataset: Path, entry: Mapping[str, Any]) -> dict[str, Any]:
    annotation = (entry.get("files") or {}).get("annotations")
    structure = _structure(dataset / annotation) if annotation else \
        {"n_links": entry.get("part_count", 0), "n_joints": entry.get("joint_count", 0),
         "links": [], "joints": []}
    return {
        "object_id": entry["object_id"],
        "category": entry.get("category"),
        "category_name": entry.get("category_name"),
        "domain": entry.get("domain"),
        "family": entry.get("family"),
        "subfamily": entry.get("subfamily"),
        "renders": _view_paths(dataset, entry),
        "structure": structure,
    }


# --------------------------------------------------------------------------
# build
# --------------------------------------------------------------------------

def build_index(root: str | Path = DEFAULT_ROOT,
                dataset_root: str | Path = DEFAULT_DATASET,
                model_name: str = "vit_base_patch16_dinov3",
                device: str | None = None, batch_size: int = 48,
                limit: int | None = None, seed: int = 0) -> dict[str, Any]:
    from p2s.data.hf import load_manifest

    from p2s.retrieval.encoder import Encoder

    root = Path(root)
    dataset = Path(dataset_root)
    root.mkdir(parents=True, exist_ok=True)
    manifest = load_manifest(dataset)
    records: list[dict[str, Any]] = []
    groups: list[list[str]] = []
    skipped = 0
    for entry in manifest:
        if limit is not None and len(records) >= limit:
            break
        paths = [p for p in _view_paths(dataset, entry) if Path(p).exists()]
        if not paths:
            skipped += 1
            continue
        records.append(_record(dataset, entry))
        groups.append(paths)
    if not records:
        raise RuntimeError("no assets with render images; run tools/phase3_fetch_renders.py")

    encoder = Encoder(model_name=model_name, device=device, batch_size=batch_size)

    def progress(done: int, total: int) -> None:
        if done == total or done % (batch_size * 8) == 0:
            print(f"[retrieval-build] images {done}/{total}", flush=True)

    embeddings = encoder.embed_path_groups(groups, progress=progress).astype(np.float32)
    tmp_path = root / "embeddings.tmp.npy"
    np.save(tmp_path, embeddings)
    tmp_path.replace(root / "embeddings.npy")
    _json_write(root / "ids.json", [r["object_id"] for r in records])
    with (root / "records.jsonl").open("w", encoding="utf-8") as fh:
        for record in records:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    meta = {
        "encoder": model_name,
        "dim": int(embeddings.shape[1]),
        "n_assets": len(records),
        "views": ["front", "isometric", "side", "top"],
        "built_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "skipped_no_renders": skipped,
    }
    _json_write(root / "meta.json", meta)
    print(f"[retrieval-build] {len(records)} assets, dim {meta['dim']}, "
          f"{skipped} skipped -> {root}", flush=True)
    return meta


# --------------------------------------------------------------------------
# index and queries
# --------------------------------------------------------------------------

@dataclass
class Index:
    root: Path
    embeddings: np.ndarray
    ids: list[str]
    records: list[dict[str, Any]]
    meta: dict[str, Any]

    @classmethod
    def load(cls, root: str | Path = DEFAULT_ROOT) -> "Index":
        root = Path(root)
        embeddings = np.load(root / "embeddings.npy")
        ids = json.loads((root / "ids.json").read_text(encoding="utf-8"))
        records = [json.loads(line) for line in
                   (root / "records.jsonl").read_text(encoding="utf-8").splitlines()
                   if line.strip()]
        meta = json.loads((root / "meta.json").read_text(encoding="utf-8"))
        if len(ids) != len(records) or len(ids) != embeddings.shape[0]:
            raise ValueError("retrieval index is inconsistent; rebuild it")
        return cls(root=root, embeddings=embeddings, ids=ids, records=records, meta=meta)


def _norm_tokens(text: str) -> set[str]:
    text = re.sub(r"[^a-z0-9]+", " ", str(text).lower())
    return {token for token in text.split() if token}


def _text_score(query: str, record: Mapping[str, Any]) -> float:
    q = _norm_tokens(query)
    if not q:
        return 0.0
    best = 0.0
    for field in ("category", "category_name", "family", "subfamily", "domain"):
        value = record.get(field)
        if not value:
            continue
        tokens = _norm_tokens(value)
        if not tokens:
            continue
        intersection = len(q & tokens)
        union = len(q | tokens)
        score = intersection / union if union else 0.0
        if q <= tokens:
            score = max(score, 0.85)
        best = max(best, score)
    if _norm_tokens(record.get("category_name") or "") == q:
        best = 1.0
    return best


def _result(index: Index, position: int, score: float) -> dict[str, Any]:
    record = dict(index.records[position])
    record["score"] = round(float(score), 6)
    return record


def query_text(index: Index, text: str, k: int = 5) -> list[dict[str, Any]]:
    scored = [(_text_score(text, record), i) for i, record in enumerate(index.records)]
    scored.sort(key=lambda item: (-item[0], index.ids[item[1]]))
    return [_result(index, i, score) for score, i in scored[:k] if score > 0]


def query_image(index: Index, image_paths: Sequence[str], k: int = 5,
                exclude: Sequence[str] = (), device: str | None = None,
                model_name: str | None = None) -> list[dict[str, Any]]:
    from p2s.retrieval.encoder import Encoder

    encoder = Encoder(model_name=model_name or index.meta.get("encoder", "vit_base_patch16_dinov3"),
                      device=device)
    vector = encoder.embed_path_groups([list(image_paths)]).astype(np.float32)[0]
    scores = index.embeddings @ vector
    banned = set(exclude)
    order = [i for i in np.argsort(-scores) if index.ids[i] not in banned]
    return [_result(index, i, scores[i]) for i in order[:k]]


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the NeoWorld-10K retrieval index")
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build")
    build.add_argument("--root", default=str(DEFAULT_ROOT))
    build.add_argument("--dataset", default=str(DEFAULT_DATASET))
    build.add_argument("--model", default="vit_base_patch16_dinov3")
    build.add_argument("--device", default=None)
    build.add_argument("--batch-size", type=int, default=48)
    build.add_argument("--limit", type=int, default=None)
    query = sub.add_parser("query")
    query.add_argument("--text", default=None)
    query.add_argument("--image", action="append", default=[])
    query.add_argument("--k", type=int, default=5)
    query.add_argument("--root", default=str(DEFAULT_ROOT))
    query.add_argument("--device", default=None)
    args = parser.parse_args(argv)

    if args.command == "build":
        meta = build_index(root=args.root, dataset_root=args.dataset,
                           model_name=args.model, device=args.device,
                           batch_size=args.batch_size, limit=args.limit)
        print(json.dumps(meta, indent=2))
        return 0
    index = Index.load(args.root)
    if args.text:
        results = query_text(index, args.text, args.k)
    elif args.image:
        results = query_image(index, args.image, args.k, device=args.device)
    else:
        parser.error("query needs --text or --image")
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
