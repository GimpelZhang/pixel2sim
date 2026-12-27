#!/usr/bin/env python3
"""Phase 17: assemble F1/F2a/F2b/F3 mechanism summaries from arm evaluations."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.phase17.mechanism_eval import (ABSOLUTE_FLOOR_DINOV3, RUNS_P17,
                                          TWO_STATE_BASELINE, _now, _read,
                                          _write, deltas_vs_baseline,
                                          five_metric_guardrail)


def _arm(ev: Mapping[str, Any], model_calls: int) -> dict[str, Any]:
    metrics = dict(ev.get("metrics") or {})
    return {
        "metrics": metrics,
        "model_calls": int(model_calls),
        "scenes_evaluated": len(ev.get("rows") or []),
        "arm_root": ev.get("arm_root"),
        "arm_tag": ev.get("arm_tag"),
    }


def build_mechanism_entry(*, flags: Mapping[str, bool],
                          off_eval: Mapping[str, Any],
                          on_eval: Mapping[str, Any],
                          on_model_calls: int,
                          upper_bound_obj_gain: float,
                          extra: Mapping[str, Any] | None = None
                          ) -> dict[str, Any]:
    off_metrics = dict(off_eval.get("metrics") or {})
    on_metrics = dict(on_eval.get("metrics") or {})
    guard = five_metric_guardrail(on_metrics, TWO_STATE_BASELINE)
    floor_off = (off_metrics.get("delivered_arm_dinov3") is not None
                 and float(off_metrics["delivered_arm_dinov3"])
                 >= ABSOLUTE_FLOOR_DINOV3 - 1e-12)
    floor_on = (on_metrics.get("delivered_arm_dinov3") is not None
                and float(on_metrics["delivered_arm_dinov3"])
                >= ABSOLUTE_FLOOR_DINOV3 - 1e-12)
    adopted = bool(guard["passed"] and floor_off and floor_on)
    deltas = deltas_vs_baseline(on_metrics, TWO_STATE_BASELINE)
    # Delivery-arm inclusion (plan §1): net increment >0 or strict guardrail
    # improvement; zero-increment neutral -> neutral_not_adopted.
    obj_delta = deltas.get("obj_at_25_full")
    strict_improvement = False
    for key, cfg in (guard.get("checks") or {}).items():
        cand = cfg.get("candidate")
        base = cfg.get("baseline")
        if cand is None or base is None:
            continue
        higher = bool(cfg.get("higher_is_better"))
        delta = (float(cand) - float(base)) if higher else (
            float(base) - float(cand))
        if delta > 1e-9:
            strict_improvement = True
    net_positive = bool(obj_delta is not None and float(obj_delta) > 1e-9)
    if adopted:
        inclusion = ("included_positive_net_increment" if net_positive
                     else ("included_strict_guardrail_improvement"
                           if strict_improvement else "neutral_not_adopted"))
    else:
        inclusion = "not_adopted_guardrail_rollback"
    entry: dict[str, Any] = {
        "stage": "phase17_mechanism_summary",
        "generated_at": _now(),
        "two_state_table_recorded": True,
        "two_state_arms": {
            "off": _arm(off_eval, 0),
            "on": _arm(on_eval, on_model_calls),
        },
        "guardrail": guard,
        "guardrail_passed": bool(guard["passed"]),
        "absolute_floor_dinov3": ABSOLUTE_FLOOR_DINOV3,
        "floor_passed_off_arm": bool(floor_off),
        "floor_passed_on_arm": bool(floor_on),
        "two_state_baseline": dict(TWO_STATE_BASELINE),
        "adopted": adopted,
        "delivery_arm_inclusion": inclusion,
        "neutral_not_adopted": bool(inclusion == "neutral_not_adopted"),
        "realized_not_adopted_disclosed": not adopted,
        "realized_not_adopted": (not adopted),
        "deltas_vs_baseline": deltas,
        "off_arm_deltas_vs_baseline": deltas_vs_baseline(
            off_metrics, TWO_STATE_BASELINE),
        "upper_bound_obj_gain_preregistered": float(upper_bound_obj_gain),
        "upper_bound_statement_recorded": True,
        "upper_bound_observed_obj_delta": obj_delta,
    }
    entry.update({str(k): bool(v) for k, v in flags.items()})
    if extra:
        entry.update(extra)
    return entry


def _load_eval(path: str | Path) -> dict[str, Any]:
    doc = _read(Path(path))
    if not doc:
        raise SystemExit(f"missing arm eval: {path}")
    return doc


def summarize(name: str, off_eval: str | Path, on_eval: str | Path,
              flags: Mapping[str, bool], *, upper_bound_obj_gain: float,
              on_model_calls: int = 0, extra: Mapping[str, Any] | None = None,
              out: Path | None = None) -> dict[str, Any]:
    off = _load_eval(off_eval)
    on = _load_eval(on_eval)
    entry = build_mechanism_entry(
        flags=flags, off_eval=off, on_eval=on,
        on_model_calls=on_model_calls,
        upper_bound_obj_gain=upper_bound_obj_gain, extra=extra)
    entry["stage"] = f"phase17_{name}_summary"
    out_path = out or (RUNS_P17 / f"{name}_summary.json")
    _write(out_path, entry)
    return entry


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", required=True)
    parser.add_argument("--off-eval", required=True)
    parser.add_argument("--on-eval", required=True)
    parser.add_argument("--flags-json", required=True)
    parser.add_argument("--upper-bound", type=float, required=True)
    parser.add_argument("--on-model-calls", type=int, default=0)
    parser.add_argument("--extra-json", default=None)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    entry = summarize(
        args.name, args.off_eval, args.on_eval,
        json.loads(args.flags_json),
        upper_bound_obj_gain=args.upper_bound,
        on_model_calls=args.on_model_calls,
        extra=json.loads(args.extra_json) if args.extra_json else None,
        out=Path(args.out))
    print(json.dumps({"adopted": entry["adopted"],
                      "inclusion": entry["delivery_arm_inclusion"],
                      "deltas": entry["deltas_vs_baseline"]}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
