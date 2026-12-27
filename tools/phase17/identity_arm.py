#!/usr/bin/env python3
"""Phase 17 P1 ON arm: cross-view 2-D identity binding rebuild.

Deterministic, zero model calls.  For every object in ``runs_p16/base_arm``
the stored runtime evidence masks/depths/cameras (+ runtime observation RGB
for appearance features) are re-bound with
``p2s.measurement.identity_binding.bind_cross_view_identities`` (2-D identity
binding before lifting/carving, no reference-view prior).  The resulting box
replaces the measured facts box and the delivered pose is translated by the
measured-box center delta (fitted orientation/constants retained); scene.xml
object bodies are updated from ``fit.json`` while the appearance/structure
layer of the base arm is preserved.  ``identity_binding.json`` is written per
object and aggregated per scene with explicit untrusted reasons.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from tools.phase17.mechanism_eval import (OFF_ARM, RUNS_P17, SCENES, _now,
                                          _read, _write)
from tools.phase17.symlink_guard import (assert_no_symlinks, tree_digest)

GT_FREE_MARKERS = ("scenes_p8/_gt", "gt_objects", "gt_cameras", "gt_scene",
                   "fixture_boxes", "ground_truth")


def scan_gt_free(paths: Sequence[Path]) -> dict[str, Any]:
    """Payload scan (fail-closed): GT markers must not appear in runtime files."""
    hits: list[dict[str, str]] = []
    scanned = 0
    for path in paths:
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
    return {"scanned_files": scanned, "hits": hits,
            "verified": not hits}


def _load_masks_depths(object_dir: Path) -> tuple[dict[str, np.ndarray],
                                                  dict[str, np.ndarray]]:
    mask_dir = object_dir / "evidence" / "mask"
    depth_dir = object_dir / "evidence" / "depth"
    masks: dict[str, np.ndarray] = {}
    depths: dict[str, np.ndarray] = {}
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
    return masks, depths


def _load_images(object_dir: Path, view_names: Sequence[str]
                 ) -> dict[str, np.ndarray]:
    images: dict[str, np.ndarray] = {}
    obs_dir = object_dir / "observations"
    if not obs_dir.is_dir():
        return images
    try:
        from PIL import Image
    except Exception:
        return images
    for name in view_names:
        path = obs_dir / f"{name}.png"
        if not path.exists():
            continue
        try:
            images[name] = np.asarray(Image.open(path).convert("RGB"))
        except Exception:
            continue
    return images


def _load_cameras(object_dir: Path, scene: str) -> Mapping[str, Any]:
    cameras = _read(object_dir / "cameras.json")
    if cameras:
        return cameras
    from tools.phase17.mechanism_eval import P2_ROOT
    return _read(P2_ROOT / scene / "runtime_input" / "cameras.json")


def _update_facts_bbox(object_dir: Path, new_bbox: Mapping[str, Any],
                       identity: Mapping[str, Any],
                       old_bbox: Mapping[str, Any]) -> None:
    facts_path = object_dir / "facts.json"
    facts = _read(facts_path)
    facts["bbox"] = {
        "min": list(new_bbox["min"]),
        "max": list(new_bbox["max"]),
        "size": list(new_bbox["size"]),
        "center": list(new_bbox["center"]),
    }
    facts["source"] = {
        "kind": (facts.get("source") or {}).get("kind", "inferred"),
        "method": "cross_view_2d_identity_binding",
    }
    facts["views"] = list(identity.get("views") or facts.get("views") or [])
    confidence = dict(facts.get("confidence") or {})
    confidence.update({
        "kind": ("untrusted" if (identity.get("untrusted_measurement")
                                 or identity.get("untrusted_binding"))
                 else confidence.get("kind", "high")),
        "method": "cross_view_2d_identity_binding",
        "views_used": list(identity.get("views") or []),
        "n_views": len(identity.get("views") or []),
        "untrusted_binding": bool(identity.get("untrusted_binding")),
        "untrusted_measurement": bool(identity.get("untrusted_measurement")),
        "binding_score": float(identity.get("binding_score") or 0.0),
        "untrusted_reason": identity.get("untrusted_reason"),
        "phase17_p1": True,
    })
    facts["confidence"] = confidence
    facts["identity_binding"] = {
        k: identity.get(k) for k in (
            "views", "masks", "binding_score", "untrusted_reason",
            "untrusted_binding", "untrusted_measurement",
            "measurement_loss_fraction")}
    facts.setdefault("notes", []).append(
        "Phase 17 P1 cross-view 2D identity binding rebuild")
    _write(facts_path, facts)


def _shift_pose(object_dir: Path, delta: np.ndarray,
                identity: Mapping[str, Any], old_center: Any,
                new_center: Any) -> None:
    fit_path = object_dir / "fit.json"
    fit = _read(fit_path)
    pose = dict(fit.get("pose") or {})
    xyz = np.asarray(pose.get("xyz", [0.0, 0.0, 0.0]), dtype=float) + delta
    pose["xyz"] = xyz.tolist()
    fit["pose"] = pose
    fit.setdefault("placement_refine", {})["phase17_p1_identity_binding"] = {
        "delta": delta.tolist(),
        "old_center": old_center,
        "new_center": new_center,
        "views": list(identity.get("views") or []),
        "binding_score": float(identity.get("binding_score") or 0.0),
    }
    _write(fit_path, fit)


def _features(masks: Mapping[str, np.ndarray],
              images: Mapping[str, np.ndarray]) -> dict[str, np.ndarray]:
    from p2s.measurement.association import mask_color_feature
    out: dict[str, np.ndarray] = {}
    for name, mask in masks.items():
        if name not in images:
            continue
        try:
            feature = mask_color_feature(images[name], mask)
        except (ValueError, TypeError, IndexError):
            feature = None
        if feature is not None:
            out[name] = feature
    return out


def _evidence_signature(object_dir: Path) -> str:
    """Content digest of the evidence masks/depths (detect shared bundles)."""
    import hashlib
    h = hashlib.sha256()
    for sub in ("mask", "depth"):
        d = object_dir / "evidence" / sub
        if not d.is_dir():
            continue
        for path in sorted(d.glob("*.npy")):
            h.update(sub.encode())
            h.update(path.stem.encode())
            h.update(path.read_bytes())
    return h.hexdigest()


def _shifted_bbox(old_bbox: Mapping[str, Any], delta: np.ndarray
                  ) -> dict[str, Any]:
    size = np.asarray(old_bbox.get("size") or [0.0, 0.0, 0.0], dtype=float)
    center = np.asarray(old_bbox.get("center") or [0.0, 0.0, 0.0],
                        dtype=float) + delta
    lo = center - size / 2.0
    hi = center + size / 2.0
    return {"min": lo.tolist(), "max": hi.tolist(),
            "size": size.tolist(), "center": center.tolist()}


def build_p1_arm(src_root: Path | None = None, dst_root: Path | None = None,
                 *, scenes: Sequence[str] | None = None,
                 max_seconds: float = 30.0,
                 max_objects_per_scene: int | None = None,
                 apply: bool = True) -> dict[str, Any]:
    from p2s.measurement.identity_binding import (bind_cross_view_identities,
                                                  scene_identity_record)
    from p2s.scene.placement_refine import copy_run_hardlink
    from tools.phase16.arm_scene import update_scene_object_poses

    src_root = Path(src_root or OFF_ARM)
    dst_root = Path(dst_root or (RUNS_P17 / "p1" / "arms" / "p1_identity_binding"))
    scenes = list(scenes or SCENES)
    summary: dict[str, Any] = {
        "stage": "phase17_p1_identity_binding_arm_build",
        "src_root": str(src_root), "dst_root": str(dst_root),
        "mechanism": "p1_identity_binding",
        "max_seconds": float(max_seconds),  # kept for CLI symmetry (unused)
        "arm_builder_version": "v2_delta_transplant",
        "generated_at": _now(), "scenes": {}, "model_calls": 0,
    }
    for scene in scenes:
        print(f"[p1-build] {scene}: start", flush=True)
        arm_scene = dst_root / scene
        src_before = tree_digest(src_root / scene)
        copy_run_hardlink(src_root / scene, arm_scene)
        assert_no_symlinks(arm_scene, label=f"p1 arm {scene}")
        assert_no_symlinks(dst_root, label="p1 arm root")
        plan = _read(arm_scene / "scene" / "plan.json")
        object_ids = [str(e.get("object_id"))
                      for e in plan.get("objects") or []]
        if max_objects_per_scene:
            object_ids = object_ids[:int(max_objects_per_scene)]
        ledger: dict[str, Any] = {}
        identities: dict[str, Any] = {}
        n_trusted = 0
        n_untrusted_binding = 0
        n_untrusted_measurement = 0
        n_moved = 0
        n_kept_unchanged_views = 0
        n_kept_untrusted_measurement = 0
        n_shared_evidence = 0
        claimed_signatures: dict[str, str] = {}
        # Phase 17 CP1a fix v2: P1 must only change the view-mask binding and
        # must preserve the base-arm downstream measurement refinement.  The
        # binding effect is applied as a center-delta transplant on the refined
        # base facts; identical bound view sets mean zero change.
        from p2s.measurement.association import associate_measure
        for oid in object_ids:
            object_dir = arm_scene / "objects" / oid
            if not object_dir.is_dir():
                continue
            masks, depths = _load_masks_depths(object_dir)
            cameras = _load_cameras(object_dir, scene)
            images = _load_images(object_dir, sorted(masks))
            features = _features(masks, images)
            result = bind_cross_view_identities(
                masks, depths, cameras, features=features or None,
                instance_id=oid, allow_single_view=True)
            identity = dict(result.get("identity") or {})
            baseline = associate_measure(
                masks, depths, cameras, features=features or None,
                allow_single_view=True)
            old_views = sorted(str(v) for v in
                               (baseline.get("trusted_views") or []))
            new_views = sorted(str(v) for v in identity.get("views") or [])
            sig = _evidence_signature(object_dir)
            duplicate_of = claimed_signatures.get(sig)
            if sig and duplicate_of is None:
                claimed_signatures[sig] = oid
            decision: dict[str, Any] = {
                "trusted": bool(result.get("trusted")),
                "mode": result.get("mode"),
                "binding_score": identity.get("binding_score"),
                "views": new_views,
                "baseline_assoc_views": old_views,
                "baseline_assoc_trusted": bool(baseline.get("trusted")),
                "untrusted_reason": identity.get("untrusted_reason"),
                "untrusted_binding": identity.get("untrusted_binding"),
                "untrusted_measurement": identity.get("untrusted_measurement"),
                "measurement_loss_fraction":
                    identity.get("measurement_loss_fraction"),
                "binding_view_set_unchanged": bool(
                    old_views == new_views and baseline.get("trusted")),
                "shared_evidence_with": duplicate_of,
                "action": "kept_original",
                "changed": False,
            }
            facts = _read(object_dir / "facts.json")
            old_bbox = facts.get("bbox") or {}
            old_center = old_bbox.get("center")
            if duplicate_of is not None:
                # Shared evidence bundle (e.g. a split child reusing its
                # parent's evidence): only the first deterministic claimant
                # may bind it; others stay untrusted with original measurement.
                identity.update({
                    "views": [], "masks": {}, "binding_score": 0.0,
                    "untrusted_binding": True,
                    "untrusted_reason": f"shared_evidence_with:{duplicate_of}",
                    "audit": {**(identity.get("audit") or {}),
                              "shared_evidence_with": duplicate_of}})
                n_untrusted_binding += 1
                n_shared_evidence += 1
                decision.update({
                    "untrusted_binding": True,
                    "untrusted_reason": identity["untrusted_reason"],
                    "views": [], "action": "kept_original_untrusted_shared_evidence",
                })
            elif not result.get("trusted") or result.get("box") is None:
                n_untrusted_binding += 1
                decision["action"] = "kept_original_untrusted_binding"
            elif identity.get("untrusted_measurement"):
                n_trusted += 1
                n_untrusted_measurement += 1
                n_kept_untrusted_measurement += 1
                decision["action"] = "kept_original_untrusted_measurement"
            elif decision["binding_view_set_unchanged"]:
                n_trusted += 1
                n_kept_unchanged_views += 1
                decision["action"] = "kept_original_identical_bound_views"
            elif (baseline.get("trusted")
                  and baseline.get("box") is not None
                  and baseline["box"].get("center") is not None
                  and result["box"].get("center") is not None):
                n_trusted += 1
                new_raw_center = np.asarray(
                    result["box"].get("center"), dtype=float)
                old_raw_center = np.asarray(
                    baseline["box"].get("center"), dtype=float)
                raw_delta = new_raw_center - old_raw_center
                delta_norm = float(np.linalg.norm(raw_delta))
                decision.update({
                    "old_raw_assoc_center": old_raw_center.tolist(),
                    "new_raw_binding_center": new_raw_center.tolist(),
                    "raw_center_delta_m": raw_delta.tolist(),
                    "delta_m": delta_norm,
                })
                if old_center is not None and delta_norm > 1e-4:
                    new_bbox = _shifted_bbox(old_bbox, raw_delta)
                    decision.update({
                        "old_center": old_center,
                        "new_center": new_bbox["center"],
                        "action": "delta_transplant_on_refined_base",
                        "changed": True,
                    })
                    if apply:
                        identity_for_facts = dict(identity)
                        _update_facts_bbox(object_dir, new_bbox,
                                           identity_for_facts, old_bbox)
                        _shift_pose(object_dir, raw_delta, identity_for_facts,
                                    old_center, new_bbox["center"])
                        n_moved += 1
                else:
                    decision["action"] = "kept_original_zero_delta"
            else:
                n_untrusted_binding += 1
                decision.update({
                    "untrusted_binding": True,
                    "untrusted_reason": "no_baseline_association",
                    "action": "kept_original_no_baseline_association",
                })
                identity.update({
                    "untrusted_binding": True,
                    "untrusted_reason": "no_baseline_association"})
            identity["arm_builder_decision"] = {
                k: decision.get(k) for k in (
                    "action", "binding_view_set_unchanged",
                    "baseline_assoc_views", "views", "delta_m",
                    "shared_evidence_with", "changed")}
            identities[oid] = identity
            _write(object_dir / "identity_binding.json",
                   {"stage": "phase17_identity_binding",
                    "instances": {oid: identity}})
            ledger[oid] = decision
        scene_identity_path = arm_scene / "scene" / "identity_binding.json"
        _write(scene_identity_path, scene_identity_record(identities))
        pose_update = None
        if apply:
            pose_update = update_scene_object_poses(arm_scene)
        assert_no_symlinks(arm_scene, label=f"p1 arm {scene} post-build")
        source_unchanged = (tree_digest(src_root / scene) == src_before)
        # GT-free scan over produced runtime artifacts.
        produced = [arm_scene / "scene" / "identity_binding.json"]
        produced += [arm_scene / "objects" / oid / "identity_binding.json"
                     for oid in object_ids]
        scan = scan_gt_free(produced)
        summary["scenes"][scene] = {
            "n_objects": len(ledger),
            "n_trusted": n_trusted,
            "n_untrusted_binding": n_untrusted_binding,
            "n_untrusted_measurement": n_untrusted_measurement,
            "n_moved": n_moved,
            "n_kept_unchanged_views": n_kept_unchanged_views,
            "n_kept_untrusted_measurement": n_kept_untrusted_measurement,
            "n_shared_evidence_untrusted": n_shared_evidence,
            "arm_builder_version": "v2_delta_transplant",
            "scene_objects_updated": (pose_update or {}).get("updated_bodies"),
            "gt_free_scan": scan,
            "source_unchanged": bool(source_unchanged),
            "arm_symlink_free": True,
            "objects": ledger,
        }
        print(f"[p1-build] {scene}: objects={len(ledger)} trusted={n_trusted} "
              f"untrusted_binding={n_untrusted_binding} moved={n_moved} "
              f"gt_free={scan['verified']}", flush=True)
    summary["arm_build_symlink_guard"] = {
        "all_arm_trees_symlink_free": True,
        "all_sources_unchanged": bool(all(
            (info or {}).get("source_unchanged")
            for info in summary["scenes"].values())),
        "passed": bool(all((info or {}).get("source_unchanged")
                           for info in summary["scenes"].values())),
    }
    _write(RUNS_P17 / "p1" / "identity_binding_arm_build.json", summary)
    return summary
