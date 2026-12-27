#!/usr/bin/env python3
"""Phase 19 P0-4: prompt disambiguation audit over bleed pairs.

Definition frozen by p2s_design (2026-12-27, docs/phase19/specs.md §2.2):

  * denominator = bleed pairs (same-class adjacent, 2 cm voxel IoU > 0.25)
    from runs_p19/p0/bleed_pairs.json;
  * a prompt pair (A,B) is disambiguated iff BOTH prompts contain a relative
    anchor phrase = (neighbor category word | neighbor id word |
    unique anchor noun) + direction phrase in
    {left of, right of, above, below, on top of, under, in front of,
     behind, next to, adjacent to};
  * standalone direction/size/colour words (upper, lower, left, right, red,
    dark, light, ...) do not count;
  * missing/empty segmentation_prompt -> no_prompt (not disambiguated);
  * undisambiguated_ratio >= 0.5 -> branch A prompt condition.

Zero model calls.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
for p in (str(ROOT / "src"), str(ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from tools.phase19.common import (  # noqa: E402
    OFF_ARM, P0_OUT, plan_map, now, read_json, write_json,
)

THRESHOLD = 0.5
TOKEN_RE = re.compile(r"[a-z0-9]+")
STOPWORDS = {
    "a", "an", "the", "of", "and", "with", "for", "to", "on", "in", "at",
    "by", "or", "is", "are", "this", "that", "its",
}
# Multi-word and single-word relative direction phrases.  Single words
# above/below/under/behind still require an anchor token in the window, so
# standalone adjectives ("upper cabinets") never match.
DIRECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("left of", re.compile(r"\bleft\s+of\b")),
    ("right of", re.compile(r"\bright\s+of\b")),
    ("on top of", re.compile(r"\bon\s+top\s+of\b")),
    ("in front of", re.compile(r"\bin\s+front\s+of\b")),
    ("next to", re.compile(r"\bnext\s+to\b")),
    ("adjacent to", re.compile(r"\badjacent\s+to\b")),
    ("above", re.compile(r"\babove\b")),
    ("below", re.compile(r"\bbelow\b")),
    ("under", re.compile(r"\bunder\b")),
    ("behind", re.compile(r"\bbehind\b")),
]
WINDOW_TOKENS = 4


def _tokens(text: str) -> list[str]:
    return [t for t in TOKEN_RE.findall(str(text or "").lower())
            if t not in STOPWORDS]


def _anchor_vocab(entry: dict[str, Any], oid: str) -> set[str]:
    words = set()
    cat = str((entry or {}).get("category") or "")
    words.update(_tokens(cat))
    words.update(t for t in TOKEN_RE.findall(str(oid or "").lower())
                 if t not in STOPWORDS)
    return words


def _relative_anchor_hit(prompt: str | None, anchor_vocab: set[str]
                         ) -> dict[str, Any]:
    """Whether prompt contains (anchor word + direction phrase) in a window."""
    if prompt is None or not str(prompt).strip():
        return {"prompt_missing": True, "matched": False,
                "direction": None, "anchor": None}
    text = str(prompt).lower()
    toks = TOKEN_RE.findall(text)
    toks_pos = [(t, i) for i, t in enumerate(toks) if t not in STOPWORDS]
    anchor_positions = {t: i for t, i in toks_pos if t in anchor_vocab}
    for label, pat in DIRECTION_PATTERNS:
        for m in pat.finditer(text):
            prefix_tokens = TOKEN_RE.findall(text[:m.start()])
            d_first = len(prefix_tokens)
            d_last = len(prefix_tokens) + len(TOKEN_RE.findall(m.group(0))) - 1
            for anchor, pos in anchor_positions.items():
                if (d_first - WINDOW_TOKENS <= pos <= d_last + WINDOW_TOKENS
                        and not (d_first <= pos <= d_last)):
                    # anchor must be in the same phrase, adjacent to the
                    # direction phrase (not a distant unrelated occurrence)
                    return {"prompt_missing": False, "matched": True,
                            "direction": label, "anchor": anchor,
                            "phrase": m.group(0), "anchor_token_index": pos,
                            "direction_token_span": [d_first, d_last]}
    return {"prompt_missing": False, "matched": False,
            "direction": None, "anchor": None}


def compute(out_path: Path | None = None,
            bleed_path: Path | None = None) -> dict[str, Any]:
    bleed_doc = read_json(bleed_path or (P0_OUT / "bleed_pairs.json"))
    if not bleed_doc:
        raise SystemExit("bleed_pairs.json missing; run bleed_pairs.py first")
    bleed_rows = [r for r in bleed_doc.get("rows") or [] if r.get("bleed_pair")]
    plans = {}
    rows: list[dict[str, Any]] = []
    for pair in bleed_rows:
        scene = pair["scene_id"]
        if scene not in plans:
            plans[scene] = plan_map(scene)
        pmap = plans[scene]
        a, b = pair["object_a"], pair["object_b"]
        prompt_a = (pmap.get(a) or {}).get("segmentation_prompt")
        prompt_b = (pmap.get(b) or {}).get("segmentation_prompt")
        vocab_a = _anchor_vocab(pmap.get(a) or {}, a)
        vocab_b = _anchor_vocab(pmap.get(b) or {}, b)
        # prompt A must disambiguate itself against B (anchor = B's words)
        hit_a = _relative_anchor_hit(prompt_a, vocab_b)
        hit_b = _relative_anchor_hit(prompt_b, vocab_a)
        disambiguated = bool(hit_a.get("matched") and hit_b.get("matched")
                             and not hit_a.get("prompt_missing")
                             and not hit_b.get("prompt_missing"))
        rows.append({
            "scene_id": scene, "object_a": a, "object_b": b,
            "voxel_iou": pair.get("voxel_iou"),
            "prompt_a": prompt_a, "prompt_b": prompt_b,
            "anchor_vocab_a": sorted(vocab_a),
            "anchor_vocab_b": sorted(vocab_b),
            "prompt_a_relative_hit": hit_a,
            "prompt_b_relative_hit": hit_b,
            "prompt_a_missing": bool(hit_a.get("prompt_missing")),
            "prompt_b_missing": bool(hit_b.get("prompt_missing")),
            "no_prompt": bool(hit_a.get("prompt_missing")
                              or hit_b.get("prompt_missing")),
            "disambiguated": disambiguated,
            "undisambiguated": not disambiguated,
        })
    n = len(rows)
    n_dis = sum(1 for r in rows if r["disambiguated"])
    n_undis = n - n_dis
    n_no_prompt = sum(1 for r in rows if r["no_prompt"])
    ratio = (n_undis / n) if n else None
    prompt_condition = bool(ratio is not None and ratio >= THRESHOLD)
    payload = {
        "stage": "phase19_p0_prompt_audit",
        "generated_at": now(),
        "inputs": {"bleed_pairs": str(bleed_path or (P0_OUT / "bleed_pairs.json")),
                   "plan_root": str(OFF_ARM)},
        "definitions": {
            "denominator": "bleed pairs with same-class adjacency and 2cm voxel IoU > 0.25",
            "disambiguated": (
                "BOTH prompts contain a relative anchor phrase: an anchor "
                "word from the neighbor's category or object_id vocabulary "
                "within a 4-token window of a direction phrase"),
            "direction_phrases": [label for label, _ in DIRECTION_PATTERNS],
            "standalone_words_not_counted": [
                "upper", "lower", "left", "right", "red", "dark", "light",
                "side", "base", "wall"],
            "no_prompt": "missing/empty segmentation_prompt counts as not disambiguated",
            "threshold": THRESHOLD,
            "window_tokens": WINDOW_TOKENS,
        },
        "summary": {
            "n_bleed_pairs": n,
            "n_disambiguated": n_dis,
            "n_undisambiguated": n_undis,
            "n_no_prompt_pairs": n_no_prompt,
            "undisambiguated_ratio": ratio,
            "threshold": THRESHOLD,
            "branch_A_prompt_condition": prompt_condition,
            "branch_A_rule": "undisambiguated_ratio >= 0.5 (no relative disambiguation)",
        },
        "rows": rows,
    }
    if out_path:
        write_json(out_path, payload)
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(P0_OUT / "prompt_audit.json"))
    parser.add_argument("--bleed-pairs",
                        default=str(P0_OUT / "bleed_pairs.json"))
    args = parser.parse_args(argv)
    payload = compute(Path(args.out), Path(args.bleed_pairs))
    print(f"WROTE {args.out}")
    s = payload["summary"]
    print(f"bleed_pairs={s['n_bleed_pairs']} disambiguated={s['n_disambiguated']} "
          f"undisambiguated={s['n_undisambiguated']} ratio={s['undisambiguated_ratio']} "
          f"branch_A_prompt_condition={s['branch_A_prompt_condition']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
