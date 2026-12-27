"""Phase 19 P1: GT-free segmentation-prompt regeneration + re-segmentation.

Pipeline (frozen by Phase 19 plan §6 / docs/phase19/specs.md):

  * one planning call per scene (gpt-6-luna) sees the 16 runtime RGB views and
    the runtime plan (object ids/categories/descriptions/original prompts)
    and returns view-stable, object-anchored positive prompts (phrase-first
    <= 8 words, visible attribute + stable appliance anchor, no negation, no
    image direction words);
  * outputs are validated; missing object entries / missing ``instance_of``
    anchors / invalid or duplicate prompts fall back to the original prompt
    and are recorded (never silent);
  * up to 2 retries on call/parse failure; after retries the scene records a
    negative result and keeps all original prompts;
  * local SAM3 re-segments each object with its regeneration prompt into
    ``objects/<oid>/evidence/mask_regen/<view>.npy`` (original
    ``evidence/mask/`` is preserved);
  * measurement chain loader: when ``P2S_PROMPT_REGEN`` is enabled masks are
    read from ``evidence/mask_regen/`` first; missing/empty views fall back to
    ``evidence/mask/`` with ``mask_source`` recorded and mask sha256 digests.

No GT reads anywhere (GT-free scan helper included).
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SAM3_CHECKPOINT = Path("/mnt/E/pixel2sim/models/sam3/sam3.pt")
DEFAULT_MODEL = "gpt-6-luna"
LONG_EDGE_PX = 768
MAX_PROMPT_WORDS = 12
SOFT_PROMPT_WORDS = 8
MAX_RETRIES = 2  # transport/parse failures: initial call + up to 2 retries
VALIDATION_RETRIES = 1  # deterministic validation failure -> one retry
GT_FREE_MARKERS = ("scenes_p8/_gt", "gt_objects", "gt_cameras", "gt_scene",
                   "fixture_boxes", "ground_truth")
# closed head-noun table (design ruling 2026-12-27); plural forms accepted
NOUN_HEADS = {
    "cabinet", "cabinets", "run", "runs", "sink", "sinks", "refrigerator",
    "refrigerators", "fridge", "fridges", "oven", "ovens", "range", "ranges",
    "cooktop", "cooktops", "hood", "hoods", "dishwasher", "dishwashers",
    "microwave", "microwaves", "counter", "counters", "countertop",
    "countertops", "island", "islands", "drawer", "drawers", "shelf",
    "shelves", "wall", "walls", "window", "windows", "box", "boxes",
    "cylinder", "cylinders", "plant", "plants", "pot", "pots",
}
# P0-5 probe literals (schema-validation evidence; P1 must stay out-of-sample)
PROBE_LITERALS = [
    "the sink cabinet run",
    "the cabinet run with the light countertop beside the range",
    "cabinets under the blue countertop next to the kitchen range",
    "the cooktop beneath the wall-mounted range hood on the rear countertop",
    "cabinets under the rear countertop",
]
HYPHEN_COMPOUND_RE = re.compile(r"\b[A-Za-z0-9]+-[A-Za-z0-9-]+\b")


def _word_edit_distance(a: list[str], b: list[str]) -> int:
    prev = list(range(len(b) + 1))
    for i, ta in enumerate(a, 1):
        cur = [i]
        for j, tb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1,
                           prev[j - 1] + (ta != tb)))
        prev = cur
    return prev[-1]


def prompt_near_probe_literal(prompt: str) -> bool:
    toks = TOKEN_RE.findall(str(prompt or "").lower())
    for literal in PROBE_LITERALS:
        if _word_edit_distance(toks,
                               TOKEN_RE.findall(literal.lower())) < 2:
            return True
    return False

NEGATION_RE = re.compile(
    r"\b(not|no|never|without|except|excluding|besides|other\s+than|"
    r"instead\s+of|rather\s+than)\b", re.I)
IMAGE_DIRECTION_RE = re.compile(
    r"\b(top[- ]?left|top[- ]?right|bottom[- ]?left|bottom[- ]?right|"
    r"upper[- ]?left|lower[- ]?left|upper[- ]?right|lower[- ]?right|"
    r"left\s+side\s+of\s+the\s+image|right\s+side\s+of\s+the\s+image|"
    r"in\s+the\s+image|on\s+the\s+left|on\s+the\s+right|"
    r"in\s+the\s+background|in\s+the\s+foreground)\b", re.I)
TOKEN_RE = re.compile(r"[a-z0-9]+")
STOPWORDS = {"a", "an", "the", "of", "and", "with", "for", "to", "on", "in",
             "at", "by", "or", "is", "are", "this", "that", "its"}


def now() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def prompt_regen_enabled() -> bool:
    return str(os.environ.get("P2S_PROMPT_REGEN", "")).strip().lower() in (
        "1", "true", "yes", "on")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _tokens(text: str) -> list[str]:
    return [t for t in TOKEN_RE.findall(str(text or "").lower())
            if t not in STOPWORDS]


def _vocab(entry: Mapping[str, Any], oid: str) -> set[str]:
    words = set(_tokens(str((entry or {}).get("category") or "")))
    words.update(t for t in TOKEN_RE.findall(str(oid).lower())
                 if t not in STOPWORDS)
    return words


PLAN_REGEN_PROMPT = """You are the Scene Coordinator in pixel2sim Phase 19.
You see the 16 runtime RGB views of ONE static kitchen scene. Produce improved
segmentation prompts so SAM 3 can tell each object apart from its same-class
neighbours.

Return ONLY one JSON object (no markdown, no extra text):
{{
  "scene_id": "<scene_id>",
  "objects": [
    {{"object_id": "<existing object_id>",
      "regen_prompt": "<view-stable object-anchored positive phrase>",
      "instance_of": "<anchor object_id in this plan, or null>"}}
  ]
}}

Original runtime plan objects (do not add/remove object_ids):
{plan_json}

Prompt rules (frozen v2, MUST follow every one):
- Phrase first: aim for <= 8 words (hard validator rejects > 12 words);
  short noun phrase naming THIS instance.
- MAIN HEAD NOUN REQUIRED: every regen_prompt must contain one concrete fixture
  head noun from: cabinet, cabinet run, sink, refrigerator, fridge, oven,
  range, cooktop, hood, dishwasher, microwave, counter, countertop, island,
  drawer, shelf, wall, window, box, cylinder, plant, pot; plus a visible
  attribute or a stable appliance/object anchor actually visible in the views.
- Do NOT use hyphenated compound adjectives (validator rejects any word with
  a hyphen): write "light countertop cabinet run", never "light-counter ..."
  or "purple-counter ...".
- Avoid long compound spatial clauses (e.g. "the cabinet run under the
  kitchen sink beside the dishwasher" style wraparound clauses do not
  segment); prefer attribute + anchor such as "the cabinet beside the
  refrigerator".
- Positive phrasing only: NEVER use negation words (not, no, without, except,
  excluding, other than, instead of).
- NEVER use image-direction words (top-left, bottom-right, left side of the
  image, in the background, ...).
- Every object_id must appear exactly once; regen_prompt strings must be
  unique across objects.
- instance_of names the anchor object_id from this plan when the phrase is
  anchored on another object; use null only for self-describing free probes.
- Use visible runtime evidence only; never mention ground truth, layout
  tables, hidden objects, or camera calibration.

Generic format examples (neutral, not from this probe set):
  "the cabinet beside the refrigerator"
  "the hood above the kitchen range"
"""


def _extract_json(text: str) -> dict[str, Any]:
    raw = str(text or "").strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", raw, re.S)
    candidate = fenced.group(1).strip() if fenced else raw
    start, end = candidate.find("{"), candidate.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("response contains no JSON object")
    data = json.loads(candidate[start:end + 1])
    if not isinstance(data, dict):
        raise ValueError("response JSON is not an object")
    return data


def _read_images(scene_dir: Path, long_edge: int = LONG_EDGE_PX
                 ) -> tuple[list[Any], list[str]]:
    from io import BytesIO

    from PIL import Image

    from p2s.agents.llm_client import ImageInput

    meta = {}
    if (scene_dir / "scene_meta.json").exists():
        try:
            meta = json.loads((scene_dir / "scene_meta.json")
                              .read_text(encoding="utf-8"))
        except (OSError, ValueError):
            meta = {}
    views = [str(v) for v in (meta.get("view_ids") or [])]
    if not views:
        views = sorted(p.stem for p in (scene_dir / "rgb").glob("*.png"))
    images = []
    used = []
    for view in views:
        path = scene_dir / "rgb" / f"{view}.png"
        if not path.exists():
            continue
        with Image.open(path) as image:
            image = image.convert("RGB")
            width, height = image.size
            longest = max(width, height)
            if longest > long_edge:
                scale = float(long_edge) / float(longest)
                image = image.resize((max(1, int(round(width * scale))),
                                      max(1, int(round(height * scale)))),
                                     Image.LANCZOS)
            buf = BytesIO()
            image.save(buf, format="PNG")
        images.append(ImageInput.from_bytes(buf.getvalue()))
        used.append(view)
    return images, used


def validate_regen_entry(entry: Mapping[str, Any] | None,
                         oid: str, plan_map: Mapping[str, Any],
                         all_entries: Mapping[str, Any]) -> dict[str, Any]:
    """Validate one regenerated prompt entry against the frozen v2 rules."""
    reasons: list[str] = []
    if not isinstance(entry, Mapping):
        return {"valid": False, "reasons": ["missing_entry"],
                "prompt": None, "instance_of": None}
    prompt = str(entry.get("regen_prompt") or entry.get("prompt") or "").strip()
    instance_of = entry.get("instance_of")
    if instance_of in ("", "null", "None", "none"):
        instance_of = None
    if not prompt:
        reasons.append("empty_prompt")
    else:
        words = prompt.split()
        if len(words) > MAX_PROMPT_WORDS:
            reasons.append(f"word_count_{len(words)}_gt_{MAX_PROMPT_WORDS}")
        if NEGATION_RE.search(prompt):
            reasons.append("negation_forbidden")
        if IMAGE_DIRECTION_RE.search(prompt):
            reasons.append("image_direction_forbidden")
        if HYPHEN_COMPOUND_RE.search(prompt):
            reasons.append("hyphen_compound_forbidden")
        prompt_toks = set(TOKEN_RE.findall(prompt.lower()))
        if not (prompt_toks & NOUN_HEADS):
            reasons.append("missing_head_noun")
    own = plan_map.get(oid) or {}
    free = bool(own.get("free") or str(oid).startswith(("p3_free", "free_")))
    anchor_ok = False
    anchor_reason = None
    if instance_of is not None:
        if str(instance_of) not in plan_map or str(instance_of) == oid:
            reasons.append("instance_of_missing_object")
            anchor_reason = "instance_of_not_in_plan"
        else:
            anchor_ok = True
            anchor_reason = f"instance_of:{instance_of}"
    if not anchor_ok and prompt:
        prompt_tokens = set(_tokens(prompt))
        other_vocab: set[str] = set()
        for other_id, other_entry in plan_map.items():
            if other_id == oid:
                continue
            other_vocab.update(_vocab(other_entry or {}, other_id))
        if prompt_tokens & other_vocab:
            anchor_ok = True
            anchor_reason = "anchor_token_in_prompt"
        elif prompt_tokens & _vocab(own, oid):
            anchor_ok = True
            anchor_reason = ("free_self_describing" if free
                             else "own_category_or_id_token")
        else:
            reasons.append("not_object_anchored")
    # uniqueness across validated entries
    for other_id, other in sorted(all_entries.items()):
        if other_id == oid or not isinstance(other, Mapping):
            continue
        other_prompt = str(other.get("regen_prompt")
                           or other.get("prompt") or "").strip().lower()
        if prompt and other_prompt == prompt.lower() and other_id < oid:
            reasons.append("duplicate_prompt")
            break
    return {
        "valid": not reasons,
        "reasons": reasons,
        "prompt": prompt or None,
        "instance_of": instance_of,
        "anchor": anchor_ok,
        "anchor_reason": anchor_reason,
        "word_count": len(prompt.split()) if prompt else 0,
        "soft_word_count_gt_8": bool(
            prompt and len(prompt.split()) > SOFT_PROMPT_WORDS),
        "head_noun_present": bool(prompt) and bool(
            set(TOKEN_RE.findall(prompt.lower())) & NOUN_HEADS),
        "prompt_near_probe_literal": bool(
            prompt and prompt_near_probe_literal(prompt)),
    }


def generate_plan_regen(scene_id: str, runtime_input_dir: str | Path,
                        plan: Mapping[str, Any], *,
                        out_path: str | Path | None = None,
                        client: Any | None = None,
                        model: str = DEFAULT_MODEL,
                        max_tokens: int = 4096) -> dict[str, Any]:
    """One planning call per scene (+<=2 retries) producing validated prompts."""
    runtime_input_dir = Path(runtime_input_dir)
    plan_map = {str(e.get("object_id")): dict(e)
                for e in (plan.get("objects") or [])}
    images, views = _read_images(runtime_input_dir)
    plan_view = [{
        "object_id": oid,
        "category": entry.get("category"),
        "description": entry.get("description"),
        "segmentation_prompt": entry.get("segmentation_prompt"),
        "free": bool(entry.get("free")),
    } for oid, entry in sorted(plan_map.items())]
    prompt = PLAN_REGEN_PROMPT.format(
        scene_id=scene_id,
        plan_json=json.dumps(plan_view, indent=2, ensure_ascii=False))
    prompt_sha = _sha256_bytes(prompt.encode("utf-8"))
    started = now()
    t0 = time.monotonic()
    if client is None:
        from p2s.agents.llm_client import LLMClient
        client = LLMClient(model=model, config_path=None)
    attempts: list[dict[str, Any]] = []
    raw_data: dict[str, Any] | None = None
    last_error = None
    usage_total: dict[str, Any] = {}
    model_used = model
    api_failures = 0
    validation_retry_used = False
    validation_retry_reasons: dict[str, list[str]] = {}
    prompt_current = prompt
    while raw_data is None and api_failures <= MAX_RETRIES:
        attempt = len(attempts) + 1
        try:
            result = client.complete(prompt_current, images=images,
                                     max_tokens=max_tokens,
                                     temperature=0.0)
            usage = dict(getattr(result, "usage", {}) or {})
            for k, v in usage.items():
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    usage_total[k] = usage_total.get(k, 0) + v
            model_used = str(getattr(result, "model", model))
            data = _extract_json(getattr(result, "text", ""))
            entries = data.get("objects")
            if not isinstance(entries, list) or not entries:
                raise ValueError("response JSON has no non-empty objects list")
            raw_entries_pre: dict[str, Any] = {}
            for item in entries:
                if isinstance(item, Mapping) and item.get("object_id") is not None:
                    raw_entries_pre[str(item["object_id"])] = item
            invalid: dict[str, list[str]] = {}
            for oid in plan_map:
                v = validate_regen_entry(raw_entries_pre.get(oid), oid,
                                         plan_map, raw_entries_pre)
                if not v["valid"]:
                    invalid[oid] = list(v["reasons"])
            if invalid and not validation_retry_used:
                validation_retry_used = True
                validation_retry_reasons = invalid
                attempts.append({"attempt": attempt, "ok": True,
                                 "stage": "validation_failed_retry",
                                 "invalid": invalid})
                lines = "; ".join(
                    f"{oid}: {','.join(rs)}"
                    for oid, rs in sorted(invalid.items()))
                prompt_current = prompt + (
                    "\n\nYOUR PREVIOUS OUTPUT FAILED VALIDATION:\n"
                    + lines + "\nFix every object and return the full JSON "
                    "again. Requirements: a concrete main head noun "
                    "(cabinet/cabinet run/sink/refrigerator/...), <= 8 words, "
                    "no hyphenated compound adjectives, no negation, unique "
                    "prompts, valid instance_of.")
                continue
            raw_data = data
            attempts.append({"attempt": attempt, "ok": True,
                             "n_objects": len(entries),
                             "validation_invalid": invalid})
        except Exception as exc:  # transport / parse / schema
            api_failures += 1
            last_error = f"{type(exc).__name__}: {exc}"
            attempts.append({"attempt": attempt, "ok": False,
                             "error": last_error})
    wall = time.monotonic() - t0
    ok = raw_data is not None
    raw_entries: dict[str, Any] = {}
    if ok:
        for item in raw_data.get("objects") or []:
            if isinstance(item, Mapping) and item.get("object_id") is not None:
                raw_entries[str(item["object_id"])] = item
    objects_out: dict[str, Any] = {}
    for oid, entry in sorted(plan_map.items()):
        orig_prompt = str(entry.get("segmentation_prompt") or entry.get(
            "category") or "")
        if not ok:
            objects_out[oid] = {
                "original_prompt": orig_prompt,
                "regen_prompt": None,
                "instance_of": None,
                "validation": {"valid": False, "reasons": ["plan_call_failed"]},
                "source": "fallback_original",
                "fallback_reason": "plan_call_failed_use_original",
                "final_prompt": orig_prompt,
            }
            continue
        raw_entry = raw_entries.get(oid)
        validation = validate_regen_entry(raw_entry, oid, plan_map, raw_entries)
        if validation["valid"]:
            objects_out[oid] = {
                "original_prompt": orig_prompt,
                "regen_prompt": validation["prompt"],
                "instance_of": validation["instance_of"],
                "validation": validation,
                "source": "regen",
                "fallback_reason": None,
                "final_prompt": validation["prompt"],
            }
        else:
            reasons = validation["reasons"]
            fallback_reason = ("missing_from_response"
                               if reasons == ["missing_entry"]
                               else "prompt_invalid")
            objects_out[oid] = {
                "original_prompt": orig_prompt,
                "regen_prompt": validation.get("prompt"),
                "instance_of": validation.get("instance_of"),
                "validation": validation,
                "source": "fallback_original",
                "fallback_reason": fallback_reason,
                "final_prompt": orig_prompt,
            }
    payload = {
        "stage": "phase19_p1_plan_regen",
        "scene_id": scene_id,
        "generated_at": started,
        "wall_seconds": round(wall, 2),
        "model": model_used,
        "requested_model": model,
        "calls": len(attempts),
        "attempts": attempts,
        "ok": ok,
        "error": last_error,
        "usage": usage_total,
        "prompt_sha256": prompt_sha,
        "validation_retry": {
            "used": bool(validation_retry_used),
            "reasons": validation_retry_reasons,
            "rule": "deterministic validation failure -> one automatic retry; "
                    "still invalid -> prompt_invalid fallback original",
        },
        "views": views,
        "image_count": len(images),
        "long_edge_px": LONG_EDGE_PX,
        "objects": objects_out,
        "n_regen_valid": sum(1 for v in objects_out.values()
                             if v["source"] == "regen"),
        "n_fallback_original": sum(
            1 for v in objects_out.values() if v["source"] == "fallback_original"),
        "n_prompt_invalid_fallback": sum(
            1 for v in objects_out.values()
            if v["source"] == "fallback_original"
            and v["fallback_reason"] == "prompt_invalid"),
        "n_soft_word_count_gt_8": sum(
            1 for v in objects_out.values()
            if v["source"] == "regen"
            and (v.get("validation") or {}).get("soft_word_count_gt_8")),
        "n_prompt_near_probe_literal": sum(
            1 for v in objects_out.values()
            if v["source"] == "regen"
            and (v.get("validation") or {}).get("prompt_near_probe_literal")),
    }
    if out_path:
        out = Path(out_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                                  default=float) + "\n", encoding="utf-8")
    return payload


def resegment_scene(scene_id: str, runtime_input_dir: str | Path,
                    objects_root: str | Path,
                    plan_regen: Mapping[str, Any], *,
                    work_dir: str | Path,
                    checkpoint: str | Path = DEFAULT_SAM3_CHECKPOINT,
                    confidence: float = 0.5, timeout: float = 2400.0,
                    device: str = "cuda") -> dict[str, Any]:
    """Run local SAM3 with regenerated prompts -> evidence/mask_regen/*.npy."""
    from p2s.gpu_lock import gpu_serial
    from p2s.perception.workers import run_sam3

    runtime_input_dir = Path(runtime_input_dir)
    objects_root = Path(objects_root)
    work_dir = Path(work_dir)
    if work_dir.exists():
        shutil.rmtree(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    view_paths = sorted((runtime_input_dir / "rgb").glob("*.png"))
    views_req = []
    objects = plan_regen.get("objects") or {}
    for oid in sorted(objects):
        prompt = str(objects[oid].get("final_prompt") or "")
        if not prompt:
            continue
        for vp in view_paths:
            views_req.append({
                "name": f"{oid}__{vp.stem}",
                "image": str(vp.resolve()),
                "object_prompt": prompt,
                "part_prompts": {}, "box_prompt": None,
                "combined": False, "union_prompts": None, "part_boxes": {},
            })
    t0 = time.monotonic()
    with gpu_serial(f"p19_regen_{scene_id}"):
        result = run_sam3({
            "checkpoint": str(checkpoint), "device": device,
            "confidence": float(confidence), "out": str(work_dir),
            "views": views_req,
        }, timeout=float(timeout))
    wall = time.monotonic() - t0
    object_reports: dict[str, Any] = {}
    for oid in sorted(objects):
        obj_dir = objects_root / scene_id / "objects" / oid
        mask_dir = obj_dir / "evidence" / "mask_regen"
        if mask_dir.exists():
            shutil.rmtree(mask_dir)
        mask_dir.mkdir(parents=True, exist_ok=True)
        per_view = {}
        n_nonempty = 0
        total_pixels = 0
        for vp in view_paths:
            src = work_dir / f"{oid}__{vp.stem}" / "object.npy"
            if not src.exists():
                continue
            mask = np.load(src).astype(bool)
            np.save(mask_dir / f"{vp.stem}.npy", mask)
            px = int(mask.sum())
            per_view[vp.stem] = px
            if px > 0:
                n_nonempty += 1
            total_pixels += px
        object_reports[oid] = {
            "prompt": objects[oid].get("final_prompt"),
            "prompt_source": objects[oid].get("source"),
            "n_views": len(per_view),
            "n_nonempty_views": n_nonempty,
            "total_pixels": total_pixels,
            "per_view_pixels": per_view,
        }
    shutil.rmtree(work_dir, ignore_errors=True)
    report = {
        "stage": "phase19_p1_resegmentation",
        "scene_id": scene_id,
        "generated_at": now(),
        "wall_seconds": round(wall, 2),
        "checkpoint": str(checkpoint),
        "confidence": float(confidence),
        "n_view_requests": len(views_req),
        "worker_ok": bool(result.get("ok")),
        "objects": object_reports,
        "n_objects": len(object_reports),
        "n_objects_with_nonempty_mask": sum(
            1 for r in object_reports.values() if r["n_nonempty_views"] > 0),
    }
    return report


# --------------------------------------------------------------------------
# measurement-chain mask loader
# --------------------------------------------------------------------------

def _read_mask_dir(mask_dir: Path) -> dict[str, np.ndarray]:
    out: dict[str, np.ndarray] = {}
    if not mask_dir.is_dir():
        return out
    for p in sorted(mask_dir.glob("*.npy")):
        try:
            out[p.stem] = np.load(p).astype(bool)
        except (OSError, ValueError):
            continue
    return out


def _mask_digest(masks: Mapping[str, np.ndarray]) -> str:
    h = hashlib.sha256()
    for view in sorted(masks):
        m = np.asarray(masks[view], dtype=bool)
        h.update(view.encode("utf-8"))
        h.update(str(m.shape).encode("utf-8"))
        h.update(np.ascontiguousarray(m).tobytes())
    return h.hexdigest()


def resolve_masks(object_dir: str | Path, *,
                  force_source: str | None = None) -> dict[str, Any]:
    """Measurement-chain loader: mask_regen first, per-view fallback original.

    Enabled when ``P2S_PROMPT_REGEN`` is truthy (or ``force_source`` is
    explicitly given for diagnostics).  Returns chosen masks, per-view source
    map, counts and sha256 digests (no GT reads).
    """
    object_dir = Path(object_dir)
    evidence = object_dir / "evidence"
    original = _read_mask_dir(evidence / "mask")
    enabled = prompt_regen_enabled()
    if force_source == "original":
        enabled = False
    elif force_source == "regen":
        enabled = True
    if not enabled:
        masks = original
        return {
            "masks": masks,
            "mask_source": {
                "mode": "original",
                "switch_enabled": False,
                "counts": {"original": len(masks)},
                "per_view": {v: "original" for v in sorted(masks)},
                "fallback_views": [],
                "mask_sha256": _mask_digest(masks),
                "original_dir_sha256": _mask_digest(original),
                "regen_dir_sha256": None,
                "n_nonempty_views": sum(1 for m in masks.values()
                                        if bool(m.any())),
            },
        }
    regen = _read_mask_dir(evidence / "mask_regen")
    masks: dict[str, np.ndarray] = {}
    per_view: dict[str, str] = {}
    fallback_views: list[str] = []
    counts = {"mask_regen": 0, "mask_fallback_original": 0}
    for view in sorted(set(regen) | set(original)):
        rm = regen.get(view)
        om = original.get(view)
        if rm is not None and bool(rm.any()):
            masks[view] = rm
            per_view[view] = "mask_regen"
            counts["mask_regen"] += 1
        elif om is not None:
            masks[view] = om
            per_view[view] = "mask_fallback_original"
            counts["mask_fallback_original"] += 1
            fallback_views.append(view)
        elif rm is not None:
            masks[view] = rm
            per_view[view] = "mask_regen_empty"
            counts["mask_regen"] += 1
    return {
        "masks": masks,
        "mask_source": {
            "mode": "prompt_regen",
            "switch_enabled": True,
            "counts": counts,
            "per_view": per_view,
            "fallback_views": fallback_views,
            "mask_sha256": _mask_digest(masks),
            "original_dir_sha256": _mask_digest(original),
            "regen_dir_sha256": _mask_digest(regen),
            "n_nonempty_views": sum(1 for m in masks.values()
                                    if bool(m.any())),
        },
    }


def load_evidence_masks(object_dir: str | Path) -> dict[str, np.ndarray]:
    """Convenience for chain modules: chosen masks honoring P2S_PROMPT_REGEN."""
    return resolve_masks(object_dir)["masks"]


def scan_gt_free(paths: Sequence[str | Path]) -> dict[str, Any]:
    hits: list[dict[str, str]] = []
    scanned = 0
    for raw in paths:
        path = Path(raw)
        if not path.exists() or not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        scanned += 1
        low = text.lower()
        for marker in GT_FREE_MARKERS:
            if marker.lower() in low:
                hits.append({"path": str(path), "marker": marker})
    return {"scanned_files": scanned, "hits": hits, "verified": not hits}
