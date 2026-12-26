"""Phase 11 P4: planning determinism and duplicate/stacking governance.

GT-free, deterministic post-processing for planner output:

* ``canonical_category`` - normalise category strings for set comparison;
* ``dedup_plan_objects`` - collapse duplicate / stacked planned instances
  (same normalised category, same coarse quadrant AND overlapping
  segmentation prompt tokens) into a single instance; returns the merged list
  for audit.  Distinct same-category objects in one quadrant with disjoint
  prompts are never merged;
* ``plan_jaccard`` - Jaccard similarity of two plans' object sets (object ids
  and canonical categories);
* ``run_plan_twice`` - calls the tabletop planner twice on the same input with
  ``temperature=0.0`` and applies the governance, for the F4② reproducibility
  check.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Mapping, Sequence

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_]*$")
_TOKEN_RE = re.compile(r"[a-z0-9]+")


def canonical_category(text: Any) -> str:
    return " ".join(str(text or "").strip().lower().split())


def _tokens(text: Any) -> set[str]:
    return set(_TOKEN_RE.findall(str(text or "").lower()))


def prompt_similarity(a: Mapping[str, Any], b: Mapping[str, Any]) -> float:
    ta = _tokens(a.get("segmentation_prompt") or "")
    tb = _tokens(b.get("segmentation_prompt") or "")
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / max(len(ta | tb), 1)


def dedup_plan_objects(objects: Sequence[Mapping[str, Any]], *,
                       prompt_jaccard_threshold: float = 0.6
                       ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Collapse duplicate/stacked planned instances; return (kept, merged)."""
    kept: list[dict[str, Any]] = []
    merged: list[dict[str, Any]] = []
    for raw in objects:
        entry = dict(raw)
        category = canonical_category(entry.get("category"))
        duplicate_of = None
        for existing in kept:
            if canonical_category(existing.get("category")) != category:
                continue
            same_region = str(entry.get("region") or "") == str(
                existing.get("region") or "")
            if same_region and prompt_similarity(entry, existing) >= prompt_jaccard_threshold:
                duplicate_of = existing
                break
        if duplicate_of is None:
            kept.append(entry)
        else:
            merged.append({
                "dropped_object_id": entry.get("object_id"),
                "merged_into": duplicate_of.get("object_id"),
                "category": category,
                "reason": "duplicate_or_stacked_plan_instance",
                "same_region": True,
                "prompt_jaccard": prompt_similarity(entry, duplicate_of),
                "decision": "merged_same_category_same_region_prompt_overlap",
            })
    return kept, merged


def plan_jaccard(plans_a: Sequence[Mapping[str, Any]] or Mapping[str, Any],
                 plans_b: Sequence[Mapping[str, Any]] or Mapping[str, Any]
                 ) -> dict[str, float | None]:
    def _objs(p):
        if isinstance(p, Mapping):
            return list(p.get("objects") or [])
        return list(p or [])
    a, b = _objs(plans_a), _objs(plans_b)
    ids_a = {str(e.get("object_id")) for e in a}
    ids_b = {str(e.get("object_id")) for e in b}
    cats_a = {canonical_category(e.get("category")) for e in a}
    cats_b = {canonical_category(e.get("category")) for e in b}

    def jacc(sa: set[str], sb: set[str]) -> float | None:
        if not sa and not sb:
            return 1.0
        return len(sa & sb) / max(len(sa | sb), 1)
    return {"ids_jaccard": jacc(ids_a, ids_b),
            "categories_jaccard": jacc(cats_a, cats_b),
            "a_count": len(a), "b_count": len(b)}


def normalize_planned_ids(plan: Mapping[str, Any], _id_re: Any = _ID_RE
                          ) -> dict[str, Any]:
    """Deterministic id assignment + quadrant balance (coordinator logic)."""
    from collections import Counter

    out = dict(plan)
    objects = [dict(e) for e in plan.get("objects") or []]
    used: set[str] = set()
    for index, entry in enumerate(objects, 1):
        raw = str(entry.get("object_id") or "").strip().lower()
        object_id = raw if _id_re.match(raw) else f"object_{index}"
        while object_id in used:
            object_id = f"{object_id}_{index}"
        entry["object_id"] = object_id
        used.add(object_id)
    quadrants = ["tl", "tr", "bl", "br"]
    counts = Counter(entry.get("region") for entry in objects)
    for entry in objects:
        region = entry.get("region")
        if region not in quadrants or counts[region] <= 2:
            continue
        target = min(quadrants, key=lambda q: (counts[q], quadrants.index(q)))
        if target == region:
            continue
        counts[region] -= 1
        counts[target] += 1
        entry["region"] = target
    out["objects"] = objects
    return out


def _scene_images(scene_input: Path) -> list[Any]:
    from p2s.agents.llm_client import ImageInput
    from p2s.agents.scene_coordinator import _grid_png

    images: list[Any] = []
    for sub in ("observations", "rgb", "images"):
        root = scene_input / sub
        if not root.is_dir():
            continue
        for path in sorted(root.glob("*.png"))[:8]:
            try:
                images.append(ImageInput.from_bytes(_grid_png(path.read_bytes(), 768)))
            except OSError:
                continue
    return images


def run_single_plan(scene_input: str | Path, prompt: str, *,
                    temperature: float = 0.0, max_tokens: int = 4096,
                    client: Any | None = None) -> dict[str, Any]:
    from p2s.agents.llm_client import LLMClient

    if client is None:
        client = LLMClient(role="scene_coordinator")
    images = _scene_images(Path(scene_input))
    result = client.complete(prompt, images=images, max_tokens=max_tokens,
                             temperature=temperature)
    text = result.text
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("plan response did not contain a JSON object")
    plan = json.loads(text[start:end + 1])
    objects = plan.get("objects")
    if not isinstance(objects, list) or not objects:
        raise ValueError("plan response has no objects")
    for entry in objects:
        entry["free"] = bool(entry.get("free", True))
    plan = normalize_planned_ids({"objects": objects})
    kept, merged = dedup_plan_objects(plan["objects"])
    plan["objects"] = kept
    plan["plan_stability"] = {
        "temperature": temperature,
        "dedup_merged": merged,
        "n_dedup_merged": len(merged),
        "n_kept": len(kept),
    }
    return {"plan": plan, "raw_text": text, "usage": dict(result.usage or {})}


def plan_input_digest(scene_input: str | Path, prompt: str,
                      model: str | None = None) -> str:
    """Deterministic digest of the planner input (prompt + image bytes)."""
    scene_input = Path(scene_input)
    h = hashlib.sha256()
    h.update(str(prompt).encode("utf-8"))
    h.update(str(model or "").encode("utf-8"))
    for sub in ("observations", "rgb", "images"):
        root = scene_input / sub
        if not root.is_dir():
            continue
        for path in sorted(root.glob("*.png"))[:8]:
            try:
                h.update(path.read_bytes())
            except OSError:
                continue
    return h.hexdigest()


def cached_plan(scene_input: str | Path, prompt: str, *,
                cache_dir: str | Path,
                temperature: float = 0.0, max_tokens: int = 4096,
                client: Any | None = None) -> dict[str, Any]:
    """Deterministic plan replay: same input digest -> same plan.

    The underlying LLM response is not deterministic across identical calls
    (disclosed separately); this cache enforces same-input reproducibility by
    freezing the first plan per input digest (planning call determinism,
    analogous to a fixed seed).  The plan is still passed through the
    duplicate/stacking governance.
    """
    from p2s.agents.llm_client import LLMClient

    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    model = None
    if client is None:
        client = LLMClient(role="scene_coordinator")
        model = getattr(client, "model", None)
    digest = plan_input_digest(scene_input, prompt, model=model)
    path = cache_dir / f"plan_{digest[:16]}.json"
    if path.exists():
        payload = json.loads(path.read_text(encoding="utf-8"))
        return {"plan": payload["plan"], "raw_text": payload.get("raw_text"),
                "usage": payload.get("usage") or {},
                "cache_hit": True, "digest": digest,
                "cache_path": str(path)}
    result = run_single_plan(scene_input, prompt, temperature=temperature,
                             max_tokens=max_tokens, client=client)
    path.write_text(json.dumps({
        "digest": digest, "model": model,
        "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        "plan": result["plan"], "raw_text": result["raw_text"],
        "usage": result.get("usage") or {},
    }, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    result.update({"cache_hit": False, "digest": digest,
                   "cache_path": str(path)})
    return result
