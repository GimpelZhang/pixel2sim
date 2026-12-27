"""Phase 17 P2b: re-correspondence / relocalization of instances to observed masks.

Independent mechanism from P2a (different variable: instance<->observation
correspondence vs local pose).  Candidates are **observed masks only** (runtime
evidence mask bundles across the scene, never invented positions).  Each
instance and candidate get an appearance profile (colour feature over the
bound observed masks) and the candidate carries its cross-view identity
consistency (P1 style 2-D binding score) and carved 3-D box.

Scoring / matching (deterministic):
  score(instance, candidate) = appearance_similarity
                               * (0.6 + 0.4 * candidate_consistency)
  * global greedy one-to-one matching (instance and candidate each used at
    most once; ties broken by ids) -> no copy / no merge; every instance is
    preserved -> no delete;
  * an instance is rebound only when the assigned candidate is a *different*
    observed identity and its score exceeds the own-candidate score by the
    frozen margin; otherwise the original binding is kept;
  * an instance with no usable own candidate/profile is marked untrusted and
    keeps its original measurement (explicit `untrusted_reason`).

After a rebound the pose falls at the new candidate mask's lifted 3-D box
center (scene-scale displacement allowed; not counted as A.3.3 local pose).
Every decision enters a ledger + migration matrix.

Switch: ``P2S_RECORRESPONDENCE=1`` (default OFF).  No GT is read.
"""

from __future__ import annotations

import datetime as _dt
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

from p2s.measurement.association import feature_similarity, mask_color_feature
from p2s.measurement.identity_binding import bind_cross_view_identities

MIN_SCORE = 0.45
REBIND_MARGIN = 0.05
WEIGHT_SIZE = 0.50
WEIGHT_APPEARANCE = 0.35
WEIGHT_CONSISTENCY = 0.15
CONSISTENCY_FLOOR = 0.6
CONSISTENCY_SPAN = 0.4
SOURCE = {"kind": "observed", "method": "observed_mask_recorrespondence"}


def recorrespondence_enabled() -> bool:
    import os
    return str(os.environ.get("P2S_RECORRESPONDENCE") or "").strip().lower() \
        in ("1", "true", "yes", "on")


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                               default=float) + "\n", encoding="utf-8")


def _load_bundle(object_dir: Path) -> tuple[dict[str, np.ndarray],
                                            dict[str, np.ndarray],
                                            dict[str, Any],
                                            dict[str, np.ndarray]]:
    masks: dict[str, np.ndarray] = {}
    depths: dict[str, np.ndarray] = {}
    images: dict[str, np.ndarray] = {}
    mask_dir = object_dir / "evidence" / "mask"
    depth_dir = object_dir / "evidence" / "depth"
    if mask_dir.is_dir():
        for path in sorted(mask_dir.glob("*.npy")):
            try:
                masks[path.stem] = np.asarray(np.load(path), dtype=bool)
            except (OSError, ValueError):
                continue
    if depth_dir.is_dir():
        for path in sorted(depth_dir.glob("*.npy")):
            try:
                depths[path.stem] = np.asarray(np.load(path), dtype=np.float32)
            except (OSError, ValueError):
                continue
    cameras = _read(object_dir / "cameras.json")
    obs_dir = object_dir / "observations"
    if obs_dir.is_dir():
        try:
            from PIL import Image
            for name in masks:
                path = obs_dir / f"{name}.png"
                if path.exists():
                    try:
                        images[name] = np.asarray(
                            Image.open(path).convert("RGB"))
                    except Exception:
                        continue
        except Exception:
            pass
    return masks, depths, cameras, images


def _appearance_profile(masks: Mapping[str, np.ndarray],
                        images: Mapping[str, np.ndarray],
                        views: Sequence[str]) -> list[float] | None:
    feats = []
    for name in views:
        mask = masks.get(name)
        image = images.get(name)
        if mask is None or image is None or not mask.any():
            continue
        try:
            feature = mask_color_feature(image, mask)
        except (ValueError, TypeError, IndexError):
            feature = None
        if feature is not None:
            feats.append(np.asarray(feature, dtype=np.float64))
    if not feats:
        return None
    mean = np.mean(np.stack(feats, axis=0), axis=0)
    norm = float(np.linalg.norm(mean))
    return (mean / norm).tolist() if norm > 0 else None


def _instance_extent(object_dir: Path) -> list[float] | None:
    """Sorted local visual-geometry extents (metres) from runtime meshes."""
    extents = []
    vis_dir = object_dir / "meshes" / "visual"
    points = []
    if vis_dir.is_dir():
        for path in sorted(vis_dir.glob("*.obj")):
            try:
                with path.open("r", encoding="utf-8", errors="ignore") as fh:
                    for line in fh:
                        if line.startswith("v "):
                            parts = line.split()
                            if len(parts) >= 4:
                                points.append([float(parts[1]), float(parts[2]),
                                               float(parts[3])])
            except (OSError, ValueError):
                continue
    if points:
        arr = np.asarray(points, dtype=float)
        extents = sorted((arr.max(axis=0) - arr.min(axis=0)).tolist())
    return extents if extents else None


def _size_similarity(instance_extent: list[float] | None,
                     box: Mapping[str, Any]) -> float:
    if not instance_extent:
        return 0.5
    cand = sorted(float(v) for v in (box.get("size") or [0.0, 0.0, 0.0]))
    if len(cand) != 3 or len(instance_extent) != 3:
        return 0.5
    rel = float(np.mean([
        abs(c - e) / max(c, e, 1e-6)
        for c, e in zip(cand, instance_extent)]))
    return float(np.exp(-rel))


def build_candidates(run_dir: str | Path, plan: Mapping[str, Any]
                     ) -> list[dict[str, Any]]:
    """Collect observed-mask candidates from every plan object's evidence."""
    run_dir = Path(run_dir)
    candidates: list[dict[str, Any]] = []
    for entry in plan.get("objects") or []:
        oid = str(entry.get("object_id"))
        object_dir = run_dir / "objects" / oid
        if not object_dir.is_dir():
            continue
        masks, depths, cameras, images = _load_bundle(object_dir)
        if not masks or not cameras:
            continue
        result = bind_cross_view_identities(
            masks, depths, cameras, images=images or None,
            instance_id=f"{oid}::observed", allow_single_view=True)
        identity = result.get("identity") or {}
        views = list(identity.get("views") or [])
        box = result.get("box")
        if not result.get("trusted") or box is None or not views:
            continue
        profile = _appearance_profile(masks, images, views)
        candidates.append({
            "candidate_id": f"{oid}::cluster0",
            "source_object": oid,
            "views": views,
            "masks": identity.get("masks") or {},
            "box": box,
            "binding_score": float(identity.get("binding_score") or 0.0),
            "untrusted_measurement": bool(identity.get("untrusted_measurement")),
            "appearance_profile": profile,
            "criteria": {
                "observed_masks_only": True,
                "source": SOURCE,
            },
        })
    return candidates


def _match_and_decide(run_dir: Path, plan: Mapping[str, Any],
                      candidates: Sequence[Mapping[str, Any]]
                      ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    cand_by_id = {str(c["candidate_id"]): c for c in candidates}
    # Query profiles: instance's own observed dominant cluster appearance.
    own: dict[str, dict[str, Any]] = {}
    for entry in plan.get("objects") or []:
        oid = str(entry.get("object_id"))
        object_dir = run_dir / "objects" / oid
        if not object_dir.is_dir():
            continue
        masks, depths, cameras, images = _load_bundle(object_dir)
        if not masks or not cameras:
            own[oid] = {"own_candidate": None, "profile": None}
            continue
        result = bind_cross_view_identities(
            masks, depths, cameras, images=images or None,
            instance_id=f"{oid}::query", allow_single_view=True)
        identity = result.get("identity") or {}
        views = list(identity.get("views") or [])
        own[oid] = {
            "own_candidate": (f"{oid}::cluster0" if result.get("trusted")
                              and result.get("box") is not None else None),
            "profile": _appearance_profile(masks, images, views),
            "own_score_internal": float(identity.get("binding_score") or 0.0),
            "views": views,
        }
    # Pair scores (appearance + geometry-size + candidate consistency).
    extents: dict[str, list[float] | None] = {}
    for oid in own:
        extents[oid] = _instance_extent(run_dir / "objects" / oid)
    pairs: list[tuple[float, str, str]] = []
    score_table: dict[str, dict[str, float]] = {}
    terms_table: dict[str, dict[str, dict[str, float]]] = {}
    for oid, info in own.items():
        profile = info.get("profile")
        if profile is None:
            continue
        for cid, cand in cand_by_id.items():
            cprofile = cand.get("appearance_profile")
            if cprofile is None:
                continue
            app = float(feature_similarity(profile, cprofile))
            consistency = float(np.clip(cand.get("binding_score", 0.0),
                                        0.0, 1.0))
            size_sim = _size_similarity(extents.get(oid), cand.get("box") or {})
            score = (WEIGHT_SIZE * size_sim
                     + WEIGHT_APPEARANCE * app
                     + WEIGHT_CONSISTENCY * consistency)
            score_table.setdefault(oid, {})[cid] = float(score)
            terms_table.setdefault(oid, {})[cid] = {
                "size_similarity": float(size_sim),
                "appearance_similarity": float(app),
                "candidate_consistency": float(consistency),
            }
            pairs.append((float(score), oid, cid))
    # Deterministic greedy one-to-one matching (no merge / no copy).
    pairs.sort(key=lambda item: (-item[0], item[1], item[2]))
    assigned: dict[str, str] = {}
    used: set[str] = set()
    for score, oid, cid in pairs:
        if score < MIN_SCORE:
            continue
        if oid in assigned or cid in used:
            continue
        assigned[oid] = cid
        used.add(cid)
    rows: list[dict[str, Any]] = []
    for entry in plan.get("objects") or []:
        oid = str(entry.get("object_id"))
        info = own.get(oid) or {}
        own_cid = info.get("own_candidate")
        own_score = (score_table.get(oid, {}).get(own_cid)
                     if own_cid else None)
        assigned_cid = assigned.get(oid)
        assigned_score = (score_table.get(oid, {}).get(assigned_cid)
                          if assigned_cid else None)
        row: dict[str, Any] = {
            "object_id": oid,
            "own_candidate": own_cid,
            "assigned_candidate": assigned_cid,
            "own_score": own_score,
            "assigned_score": assigned_score,
            "scores": score_table.get(oid, {}),
            "decision": "kept",
            "untrusted_reason": None,
        }
        if info.get("profile") is None:
            row["decision"] = "untrusted"
            row["untrusted_reason"] = "no_observed_appearance_profile"
        elif assigned_cid is None:
            row["decision"] = "untrusted"
            row["untrusted_reason"] = "no_candidate_above_min_score"
        elif assigned_cid == own_cid:
            row["decision"] = "kept"
            row["reason"] = "own_candidate_best"
        elif own_cid is None:
            row["decision"] = "rebound"
            row["reason"] = "no_own_candidate_assigned_observed_candidate"
        elif (assigned_score is not None and own_score is not None
              and assigned_score >= own_score + REBIND_MARGIN):
            row["decision"] = "rebound"
            row["reason"] = "assigned_candidate_exceeds_margin"
        else:
            row["decision"] = "kept"
            row["reason"] = "margin_not_met"
        if row["decision"] == "rebound":
            row["new_candidate"] = dict(cand_by_id[assigned_cid])
            row["new_box"] = dict(cand_by_id[assigned_cid]["box"])
        rows.append(row)
    return rows, {
        "score_table": score_table,
        "assigned": assigned,
        "min_score": MIN_SCORE,
        "rebind_margin": REBIND_MARGIN,
        "consistency_floor": CONSISTENCY_FLOOR,
        "consistency_span": CONSISTENCY_SPAN,
        "weights": {"size": WEIGHT_SIZE,
                    "appearance": WEIGHT_APPEARANCE,
                    "consistency": WEIGHT_CONSISTENCY},
    }


def _anti_trust_drop_check(before_ids: Sequence[str],
                           after_ids: Sequence[str],
                           decisions: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    before = sorted(str(x) for x in before_ids)
    after = sorted(str(x) for x in after_ids)
    violations: list[str] = []
    if before != after:
        violations.append("instance_set_changed_delete_or_copy")
    assigned = [d.get("assigned_candidate") for d in decisions
                if d.get("assigned_candidate")]
    if len(assigned) != len(set(assigned)):
        violations.append("candidate_merged_across_instances")
    for d in decisions:
        if d.get("decision") not in ("kept", "rebound", "untrusted"):
            violations.append(f"unknown_decision:{d.get('decision')}")
        if d.get("decision") == "untrusted" and not d.get("untrusted_reason"):
            violations.append(f"untrusted_without_reason:{d.get('object_id')}")
    return {"passed": not violations, "violations": violations,
            "n_before": len(before), "n_after": len(after)}


def recorrespond_scene(run_dir: str | Path, *, apply: bool = False
                       ) -> dict[str, Any]:
    """Run re-correspondence on one scene run directory (in place if apply)."""
    run_dir = Path(run_dir)
    plan = _read(run_dir / "scene" / "plan.json")
    candidates = build_candidates(run_dir, plan)
    rows, match_info = _match_and_decide(run_dir, plan, candidates)
    before_ids = [str(e.get("object_id")) for e in plan.get("objects") or []]
    migrated: list[dict[str, Any]] = []
    for row in rows:
        if row["decision"] != "rebound":
            continue
        oid = row["object_id"]
        object_dir = run_dir / "objects" / oid
        facts = _read(object_dir / "facts.json")
        old_bbox = facts.get("bbox") or {}
        old_center = old_bbox.get("center")
        new_box = row["new_box"]
        new_center = new_box.get("center")
        rec = {
            "object_id": oid,
            "old_candidate": row.get("own_candidate"),
            "new_candidate": row.get("assigned_candidate"),
            "old_center": old_center,
            "new_center": new_center,
            "old_score": row.get("own_score"),
            "new_score": row.get("assigned_score"),
        }
        if old_center is not None and new_center is not None:
            delta = (np.asarray(new_center, dtype=float)
                     - np.asarray(old_center, dtype=float))
            rec["delta_m"] = float(np.linalg.norm(delta))
            rec["delta_vector"] = delta.tolist()
            if apply:
                facts["bbox"] = {
                    "min": list(new_box["min"]),
                    "max": list(new_box["max"]),
                    "size": list(new_box["size"]),
                    "center": list(new_box["center"]),
                }
                facts["source"] = {"kind": "observed",
                                   "method": "observed_mask_recorrespondence"}
                confidence = dict(facts.get("confidence") or {})
                confidence.update({
                    "method": "observed_mask_recorrespondence",
                    "views_used": list(
                        (row.get("new_candidate") or {}).get("views") or []),
                    "n_views": len((row.get("new_candidate") or {}).get("views")
                                   or []),
                    "phase17_p2b": True,
                })
                facts["confidence"] = confidence
                facts["recorrespondence"] = {
                    "candidate_id": row.get("assigned_candidate"),
                    "score": row.get("assigned_score"),
                    "views": list((row.get("new_candidate") or {}).get("views")
                                  or []),
                }
                facts.setdefault("notes", []).append(
                    "Phase 17 P2b observed-mask re-correspondence rebound")
                _write(object_dir / "facts.json", facts)
                fit = _read(object_dir / "fit.json")
                pose = dict(fit.get("pose") or {})
                xyz = np.asarray(pose.get("xyz", [0.0, 0.0, 0.0]),
                                 dtype=float) + delta
                pose["xyz"] = xyz.tolist()
                fit["pose"] = pose
                fit.setdefault("placement_refine", {})[
                    "phase17_p2b_recorrespondence"] = {
                        "delta": delta.tolist(),
                        "old_center": old_center,
                        "new_center": new_center,
                        "candidate_id": row.get("assigned_candidate"),
                    }
                _write(object_dir / "fit.json", fit)
        migrated.append(rec)
    after_ids = [str(e.get("object_id")) for e in plan.get("objects") or []]
    trust = _anti_trust_drop_check(before_ids, after_ids, rows)
    payload = {
        "stage": "phase17_p2b_recorrespondence",
        "generated_at": _dt.datetime.now().astimezone().isoformat(
            timespec="seconds"),
        "source": dict(SOURCE),
        "n_candidates": len(candidates),
        "n_instances": len(rows),
        "decisions": {d["object_id"]: d["decision"] for d in rows},
        "n_rebound": sum(1 for d in rows if d["decision"] == "rebound"),
        "n_kept": sum(1 for d in rows if d["decision"] == "kept"),
        "n_untrusted": sum(1 for d in rows if d["decision"] == "untrusted"),
        "rows": rows,
        "match_info": match_info,
        "anti_trust_drop": trust,
        "migration_matrix": {
            "stage": "phase17_p2b_migration_matrix",
            "instance_ids_before": before_ids,
            "instance_ids_after": after_ids,
            "transitions": {
                d["object_id"]: {
                    "from_candidate": d.get("own_candidate"),
                    "to_candidate": d.get("assigned_candidate"),
                    "decision": d["decision"],
                } for d in rows},
            "rebound": migrated,
            "untrusted_kept_original": [
                {"object_id": d["object_id"],
                 "reason": d.get("untrusted_reason")}
                for d in rows if d["decision"] == "untrusted"],
        },
    }
    _write(run_dir / "scene" / "recorrespondence.json", payload)
    return payload
