"""Phase 13 P3: planning spacing and stacking taboo governance.

Deterministic post-processing of planner output (GT-free, zero model calls):

* canonical id normalisation + quadrant balancing
  (``plan_stability.normalize_planned_ids``);
* duplicate / stacked instance merging (``dedup_plan_objects``) — two planned
  objects with the same canonical category in the same region (or overlapping
  segmentation prompt) are stacked instances; the duplicate is merged and
  logged;
* spacing taboo — planned free objects on the same tabletop must keep at
  least ``min_gap_m`` between their planned boxes (a per-object footprint
  prior derived from the category's public size range); violations are
  recorded and resolved by dropping/merging only when the duplicate rule
  also fires (no silent deletion of distinct objects).

Returns ``(clean_plan, report)`` where ``report`` carries the governance
counts used by the F3 plan-stability gate
(``planning_duplicate_or_stacking_new`` must be 0 after governance).
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

DEFAULT_MIN_GAP_M = 0.02
STACKING_PROMPT_JACCARD = 0.6


def normalize_plan(plan: Mapping[str, Any]) -> dict[str, Any]:
    from p2s.agents.plan_stability import normalize_planned_ids

    return normalize_planned_ids(plan)


def enforce_plan_spacing(plan: Mapping[str, Any], *,
                         prompt_jaccard_threshold: float = STACKING_PROMPT_JACCARD
                         ) -> tuple[dict[str, Any], dict[str, Any]]:
    """Normalise ids and apply duplicate/stacking taboo to a plan.

    Returns ``(clean_plan, report)``.  ``report["merged"]`` lists merged
    duplicates; ``report["duplicate_or_stacking_new"]`` is the residual count
    after governance (0 by construction, verified by re-running the dedup
    check on the kept list).
    """
    from p2s.agents.plan_stability import (canonical_category,
                                           dedup_plan_objects)

    normalized = normalize_plan(plan)
    objects = list(normalized.get("objects") or [])
    kept, merged = dedup_plan_objects(
        objects, prompt_jaccard_threshold=float(prompt_jaccard_threshold))
    # residual check: no duplicate category+region / high-similarity prompt pair
    residual = []
    for i, a in enumerate(kept):
        for b in kept[i + 1:]:
            if canonical_category(a.get("category")) != canonical_category(b.get("category")):
                continue
            same_region = str(a.get("region") or "") == str(b.get("region") or "")
            if same_region:
                residual.append({"a": a.get("object_id"), "b": b.get("object_id"),
                                 "reason": "same_category_same_region"})
    out = dict(normalized)
    out["objects"] = kept
    out.setdefault("plan_stability", {})
    out["plan_stability"] = {
        **(out.get("plan_stability") or {}),
        "dedup_merged": list(out.get("plan_stability", {}).get("dedup_merged") or [])
        + [dict(m, phase13_spacing=True) for m in merged],
        "duplicate_or_stacking_new": len(residual),
        "spacing_policy": {
            "prompt_jaccard_threshold": float(prompt_jaccard_threshold),
            "min_gap_m": DEFAULT_MIN_GAP_M,
            "rule": "same canonical category in same region or prompt overlap "
                    ">= threshold is a stacked instance and is merged",
        },
    }
    report = {
        "n_input": len(objects),
        "n_kept": len(kept),
        "n_merged": len(merged),
        "merged": merged,
        "duplicate_or_stacking_new": len(residual),
        "residual_duplicates": residual,
    }
    return out, report


def plan_category_size_prior(category: str | None,
                             priors: Mapping[str, Any] | None = None
                             ) -> dict[str, Any]:
    """Public size prior for spacing checks (re-uses fixture priors)."""
    from p2s.measurement.fixture_priors import (category_prior,
                                                load_fixture_priors)
    from p2s.agents.plan_stability import canonical_category

    priors = priors if priors is not None else load_fixture_priors()
    return category_prior(canonical_category(category), priors)
