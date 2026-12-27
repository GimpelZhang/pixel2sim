"""Phase 17 P3b: Blender-native materialization + geometry richness guards.

* **Native materialization**: the object's DSL ``AssetSpec`` (evaluated at the
  fitted parameters) is materialized inside Blender by
  ``p2s.dsl.blender_native_impl`` (bmesh primitives) instead of transferring
  host tensor meshes; the visual OBJ is re-exported and the physics model is
  regenerated with the standard exporter.  Parity against the twin program is
  required: world bbox delta <= 5 mm and silhouette IoU >= 0.97; on failure the
  previous meshes are restored and the parity failure is recorded.
* **Geometry richness selection** (GT-free): selection uses runtime observation
  evidence only (evidence mask coverage per object) plus a deterministic
  coverage accounting; the GT missing list / GT audits are never read.
* **Anti-inflation guards**: closed visible surfaces only; no hidden inner
  shell (nested shell fully enclosed by another shell); no duplicate faces /
  zero-area / non-watertight shells; per-object surface-area increase bound;
  observed silhouette/depth consistency bound.

Switch: ``P2S_BLENDER_NATIVE=1`` (default OFF).  No GT is read.
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import math
import os
import subprocess
import uuid
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

from p2s.measurement.identity_binding import blender_native_enabled

PARITY_BBOX_MAX_M = 0.005
PARITY_IOU_MIN = 0.97
PARITY_RES = 192
DEFAULT_BLENDER_TIMEOUT_S = 180.0
MAX_AREA_RATIO = 2.0
MIN_OBSERVED_CONSISTENCY = 0.50  # reporting floor; the guard is vs reference
OBSERVED_CONSISTENCY_MARGIN = 0.02
OBSERVED_CONSISTENCY_RES = 128
HIDDEN_SHELL_CONTAIN_MARGIN_M = 0.0
HIDDEN_SHELL_AREA_FRACTION = 0.5
TARGET_OBJECTS_MIN = 12
TARGET_OBJECTS_MAX = 25
PER_OBJECT_RECEIPTS_MAX = 15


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


def _now() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------------------
# selection (GT-free)
# ---------------------------------------------------------------------------

def select_richness_objects(run_root: str | Path,
                            scenes: Sequence[str], *,
                            target_objects: int = TARGET_OBJECTS_MIN,
                            max_per_scene: int = 2) -> list[dict[str, Any]]:
    """Deterministically pick under-served objects from runtime evidence only.

    Coverage accounting per object: observed masked-pixel coverage across the
    runtime evidence masks (non-empty views + total masked pixels) combined
    with the current authored solid count (fewer solids for more observed
    evidence -> higher priority).  The GT missing list is never consulted.
    """
    from p2s.measurement.identity_binding import identity_binding_enabled  # noqa
    run_root = Path(run_root)
    rows: list[dict[str, Any]] = []
    for scene in scenes:
        run_dir = run_root / scene
        plan = _read(run_dir / "scene" / "plan.json")
        for entry in plan.get("objects") or []:
            oid = str(entry.get("object_id"))
            if entry.get("free") or oid.startswith(("p3_free", "free_")):
                continue
            object_dir = run_dir / "objects" / oid
            if not object_dir.is_dir():
                continue
            mask_dir = object_dir / "evidence" / "mask"
            observed_views = 0
            observed_pixels = 0
            if mask_dir.is_dir():
                for path in sorted(mask_dir.glob("*.npy")):
                    try:
                        mask = np.load(path)
                    except (OSError, ValueError):
                        continue
                    pixels = int(np.count_nonzero(mask))
                    if pixels > 0:
                        observed_views += 1
                        observed_pixels += pixels
            if observed_pixels <= 0:
                continue
            n_solids = 0
            program = object_dir / "program.py"
            if program.exists():
                try:
                    from p2s.dsl.twin.scene import run_program
                    spec = run_program(program, None)
                    n_solids = sum(len(link.solids) for link in spec.links)
                except Exception:
                    try:
                        n_solids = program.read_text(
                            encoding="utf-8", errors="ignore").count(".")
                    except OSError:
                        n_solids = 0
            score = float(math.log1p(observed_pixels) / (1.0 + n_solids))
            rows.append({
                "scene_id": scene, "object_id": oid,
                "observed_views": observed_views,
                "observed_pixels": observed_pixels,
                "current_solids": n_solids,
                "priority_score": score,
                "selection_inputs": "runtime_evidence_masks_and_program_only",
            })
    rows.sort(key=lambda r: (-r["priority_score"], r["scene_id"],
                             r["object_id"]))
    selected: list[dict[str, Any]] = []
    per_scene: dict[str, int] = {}
    for row in rows:
        if len(selected) >= int(target_objects):
            break
        if per_scene.get(row["scene_id"], 0) >= int(max_per_scene):
            continue
        per_scene[row["scene_id"]] = per_scene.get(row["scene_id"], 0) + 1
        item = dict(row)
        item["rank"] = len(selected) + 1
        selected.append(item)
    return selected


def scan_selection_payload_gt_free(rows: Sequence[Mapping[str, Any]]
                                   ) -> dict[str, Any]:
    markers = ("scenes_p8/_gt", "gt_objects", "gt_cameras", "gt_scene",
               "fixture_boxes", "ground_truth", "gt_unmatched_audit",
               "identity_binding_audit")
    blob = json.dumps(list(rows), ensure_ascii=False).lower()
    hits = [m for m in markers if m in blob]
    return {"verified": not hits, "hits": hits,
            "markers": list(markers)}


# ---------------------------------------------------------------------------
# native build via Blender
# ---------------------------------------------------------------------------

def _run_blender_native(spec_path: Path, out_dir: Path, *,
                        blender_bin: str | None = None,
                        timeout: float = DEFAULT_BLENDER_TIMEOUT_S
                        ) -> dict[str, Any]:
    from p2s.blender_worker.client import BlenderError, _run_process_group

    entry = Path(__file__).resolve().parents[1] / "blender_worker" / \
        "native_entry.py"
    job_dir = out_dir / ".native_job"
    job_dir.mkdir(parents=True, exist_ok=True)
    request_path = job_dir / "request.json"
    request_path.write_text(json.dumps({
        "mode": "native_materialize", "spec": str(spec_path),
        "out": str(out_dir)}, indent=2), encoding="utf-8")
    blender = blender_bin or os.environ.get("P2S_BLENDER_BIN") or "blender"
    cmd = [blender, "--background", "--python", str(entry), "--",
           "--request", str(request_path)]
    try:
        proc = _run_process_group(cmd, timeout=float(timeout))
    except subprocess.TimeoutExpired as exc:
        raise BlenderError(f"native Blender timed out after {timeout:g}s",
                           str(exc)) from exc
    except FileNotFoundError as exc:
        raise BlenderError(f"Blender binary not found: {blender}") from exc
    log = (proc.stdout or "") + (proc.stderr or "")
    result_path = out_dir / "native_result.json"
    payload = _read(result_path) if result_path.exists() else {}
    if proc.returncode != 0 or not payload.get("ok"):
        raise BlenderError(
            "Blender native materialization failed "
            f"(exit {proc.returncode}): {payload.get('error', 'no native_result.json')}",
            log[-4000:])
    return payload


def _visual_mesh_stats(object_dir: Path) -> dict[str, Any]:
    import trimesh
    vis_dir = object_dir / "meshes" / "visual"
    total_area = 0.0
    lo_list, hi_list = [], []
    files = sorted(vis_dir.glob("*.obj")) if vis_dir.is_dir() else []
    for path in files:
        mesh = trimesh.load(path, force="mesh", process=False)
        total_area += float(mesh.area)
        if len(mesh.vertices):
            lo_list.append(np.asarray(mesh.vertices).min(axis=0))
            hi_list.append(np.asarray(mesh.vertices).max(axis=0))
    if lo_list:
        lo = np.min(np.stack(lo_list), axis=0)
        hi = np.max(np.stack(hi_list), axis=0)
    else:
        lo = hi = None
    return {"files": len(files), "area_m2": float(total_area),
            "bbox_min": lo, "bbox_max": hi}


def _backup_visual_and_model(object_dir: Path) -> dict[str, Any]:
    backup: dict[str, bytes] = {}
    vis_dir = object_dir / "meshes" / "visual"
    if vis_dir.is_dir():
        for path in sorted(vis_dir.glob("*.obj")):
            backup[f"visual/{path.name}"] = path.read_bytes()
    for name in ("object.xml", "spec.json"):
        path = object_dir / name
        if path.exists():
            backup[name] = path.read_bytes()
    return backup


def _restore_backup(object_dir: Path, backup: Mapping[str, bytes]) -> None:
    vis_dir = object_dir / "meshes" / "visual"
    vis_dir.mkdir(parents=True, exist_ok=True)
    for rel, data in backup.items():
        path = object_dir / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def _shell_anti_inflation(object_dir: Path) -> dict[str, Any]:
    import trimesh
    vis_dir = object_dir / "meshes" / "visual"
    reports = []
    hidden = 0
    bad = []
    for path in sorted(vis_dir.glob("*.obj")) if vis_dir.is_dir() else []:
        mesh = trimesh.load(path, force="mesh", process=False)
        shells = mesh.split(only_watertight=False) if len(mesh.faces) else []
        areas = [float(s.area) for s in shells]
        bboxes = []
        for shell in shells:
            if len(shell.vertices) == 0:
                bboxes.append(None)
                continue
            lo = np.asarray(shell.vertices).min(axis=0)
            hi = np.asarray(shell.vertices).max(axis=0)
            bboxes.append((lo, hi))
        file_hidden = 0
        for i, (lo_i, hi_i) in enumerate(bboxes):
            if bboxes[i] is None:
                continue
            for j, (lo_j, hi_j) in enumerate(bboxes):
                if i == j or bboxes[j] is None:
                    continue
                margin = HIDDEN_SHELL_CONTAIN_MARGIN_M
                inside = bool(np.all(lo_i >= lo_j - margin)
                              and np.all(hi_i <= hi_j + margin))
                if inside and areas[i] < HIDDEN_SHELL_AREA_FRACTION * areas[j]:
                    file_hidden += 1
                    break
        hidden += file_hidden
        # integrity: watertight/winding per shell, degenerate/duplicate faces
        non_watertight = sum(1 for s in shells if not s.is_watertight)
        bad_winding = sum(1 for s in shells if not s.is_winding_consistent)
        zero_area = 0
        duplicate_faces = 0
        faces = np.asarray(mesh.faces)
        tris = np.asarray(mesh.triangles)
        if len(tris):
            areas_t = 0.5 * np.linalg.norm(
                np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]),
                axis=1)
            zero_area = int(np.count_nonzero(areas_t <= 1e-12))
        if len(faces):
            canon = np.sort(np.asarray(faces), axis=1)
            _, counts = np.unique(canon, axis=0, return_counts=True)
            duplicate_faces = int(np.count_nonzero(counts > 1))
        reports.append({
            "file": path.name, "shells": len(shells),
            "hidden_shells": file_hidden,
            "non_watertight_shells": non_watertight,
            "bad_winding_shells": bad_winding,
            "zero_area_faces": zero_area,
            "duplicate_faces": duplicate_faces,
        })
        if (file_hidden or non_watertight or bad_winding
                or zero_area or duplicate_faces):
            bad.append(path.name)
    return {"ok": not bad, "hidden_shells": hidden, "bad_files": bad,
            "linked_mesh_files": reports}


def _observed_consistency(object_dir: Path, object_xml: Path) -> float | None:
    """Mean IoU of the materialized object's rendered mask vs evidence masks."""
    from p2s.scene_loop.render import prepare_render_xml
    cameras_raw = _read(object_dir / "cameras.json")
    views = cameras_raw.get("views") or []
    if not views:
        return None
    res = OBSERVED_CONSISTENCY_RES
    original = cameras_raw.get("resolution") or [512, 512]
    sx = res / float(original[0])
    sy = res / float(original[1])
    # object.xml is in the object's local frame; compose the fitted placement
    # pose into the cameras (T_local = T_world_to_cam @ T_local_to_world).
    fit = _read(object_dir / "fit.json")
    pose = fit.get("pose") or {}
    pxyz = np.asarray(pose.get("xyz", [0.0, 0.0, 0.0]), dtype=float)
    prpy = np.asarray(pose.get("rpy", [0.0, 0.0, 0.0]), dtype=float)
    from scipy.spatial.transform import Rotation as _Rot
    t_pose = np.eye(4)
    t_pose[:3, :3] = _Rot.from_euler("xyz", prpy).as_matrix()
    t_pose[:3, 3] = pxyz
    cameras = {"resolution": [res, res], "views": []}
    for view in views:
        v = dict(view)
        k = np.asarray(v.get("K"), dtype=float).copy()
        k[0, :] *= sx
        k[1, :] *= sy
        v["K"] = k.tolist()
        t_cam = np.asarray(v["T_world_to_cam"], dtype=float)
        v["T_world_to_cam"] = (t_cam @ t_pose).tolist()
        v["image_size"] = [res, res]
        cameras["views"].append(v)
    evidence_mask_dir = object_dir / "evidence" / "mask"
    if not evidence_mask_dir.is_dir():
        return None
    wanted = []
    for view in cameras["views"]:
        name = str(view["name"])
        path = evidence_mask_dir / f"{name}.npy"
        if not path.exists():
            continue
        try:
            mask = np.load(path).astype(bool)
        except (OSError, ValueError):
            continue
        if mask.any():
            wanted.append((name, mask))
    if not wanted:
        return None
    os.environ.setdefault("MUJOCO_GL", "egl")
    import mujoco
    import tempfile

    ious = []
    with tempfile.TemporaryDirectory(prefix="p2s_p3b_obs_") as tmp:
        tmp_path = Path(tmp)
        cam_path = tmp_path / "cameras.json"
        cam_path.write_text(json.dumps(cameras), encoding="utf-8")
        render_xml = object_dir / ".p2s_p3b_obs_render.xml"
        try:
            prepare_render_xml(object_dir, cam_path, out_path=render_xml,
                               source_xml=object_xml)
            model = mujoco.MjModel.from_xml_path(str(render_xml))
            data = mujoco.MjData(model)
            mujoco.mj_forward(model, data)
            visual_ids = {gid for gid in range(int(model.ngeom))
                          if int(model.geom_group[gid]) == 2}
            if not visual_ids:
                visual_ids = {gid for gid in range(int(model.ngeom))
                              if int(model.geom_contype[gid]) == 0
                              and int(model.geom_conaffinity[gid]) == 0}
            renderer = mujoco.Renderer(model, height=res, width=res)
            try:
                for name, mask in wanted:
                    renderer.update_scene(data, camera=name)
                    renderer.enable_segmentation_rendering()
                    seg = np.asarray(renderer.render())
                    gids = seg[..., 0] if seg.ndim == 3 else seg
                    obj_mask = np.isin(gids, list(visual_ids))
                    ev = mask
                    if ev.shape != obj_mask.shape:
                        from PIL import Image
                        ev = np.asarray(Image.fromarray(
                            mask.astype(np.uint8) * 255).resize(
                                (res, res), Image.NEAREST)) > 127
                    union = int(np.logical_or(ev, obj_mask).sum())
                    if union == 0:
                        continue
                    inter = int(np.logical_and(ev, obj_mask).sum())
                    ious.append(inter / float(union))
            finally:
                renderer.close()
        except Exception:
            return None
        finally:
            try:
                render_xml.unlink()
            except OSError:
                pass
    return float(np.mean(ious)) if ious else None


def prune_stale_visual_files(object_dir: str | Path,
                             link_names: Sequence[str]) -> list[str]:
    """Remove visual OBJ files that do not belong to the current program links.

    Object Author edits can remove/replace links; stale OBJ files from the
    previous program would otherwise inflate bbox/area/shell statistics and
    diverge from the object.xml MuJoCo model.
    """
    object_dir = Path(object_dir)
    vis_dir = object_dir / "meshes" / "visual"
    keep = {f"{name}.obj" for name in link_names}
    removed = []
    if vis_dir.is_dir():
        for path in sorted(vis_dir.glob("*.obj")):
            if path.name not in keep:
                try:
                    path.unlink()
                    removed.append(path.name)
                except OSError:
                    pass
    return removed


def _integrity_defect_count(report: Mapping[str, Any]) -> int:
    return int(report.get("non_watertight_shells") or 0) + int(
        report.get("bad_winding_shells") or 0) + int(
        report.get("zero_area_faces") or 0) + int(
        report.get("duplicate_faces") or 0)


def capture_reference_stats(object_dir: str | Path) -> dict[str, Any]:
    """Snapshot base geometry stats before Object Author modifies the object."""
    object_dir = Path(object_dir)
    stats = _visual_mesh_stats(object_dir)
    observed = None
    try:
        if (object_dir / "object.xml").exists():
            observed = _observed_consistency(object_dir,
                                             object_dir / "object.xml")
    except Exception:
        observed = None
    try:
        shell = _shell_anti_inflation(object_dir)
    except Exception:
        shell = {"hidden_shells": None, "linked_mesh_files": []}
    return {
        "area_m2": float(stats.get("area_m2") or 0.0),
        "observed_consistency_iou": observed,
        "hidden_shells": shell.get("hidden_shells"),
        "mesh_files": shell.get("linked_mesh_files") or [],
    }


def materialize_native_object(object_dir: str | Path, *, apply: bool = True,
                              run_parity: bool = True,
                              reference_area_m2: float | None = None,
                              reference_observed_consistency: float | None = None,
                              reference_hidden_shells: int | None = None,
                              reference_mesh_files: Sequence[Mapping[str, Any]]
                              | None = None,
                              blender_bin: str | None = None,
                              timeout: float = DEFAULT_BLENDER_TIMEOUT_S
                              ) -> dict[str, Any]:
    """Rebuild one object's geometry natively in Blender with parity guards."""
    from p2s.blender_worker.client import BlenderError
    from p2s.physics_export.export import export_asset

    object_dir = Path(object_dir)
    ledger: dict[str, Any] = {
        "stage": "phase17_p3b_blender_native_materialization",
        "object_id": object_dir.name,
        "generated_at": _now(),
        "parity": {"checked": bool(run_parity), "passed": None},
        "applied": False,
    }
    program = object_dir / "program.py"
    fit = _read(object_dir / "fit.json")
    if not program.exists():
        ledger["skipped"] = "no_program"
        return ledger
    values = dict(fit.get("parameters") or {})
    backup = _backup_visual_and_model(object_dir)
    pre_stats = capture_reference_stats(object_dir)
    pre_shell = None
    try:
        pre_shell = _shell_anti_inflation(object_dir)
    except Exception:
        pre_shell = None
    ref_observed = (reference_observed_consistency
                    if reference_observed_consistency is not None
                    else pre_stats.get("observed_consistency_iou"))
    ref_hidden = (reference_hidden_shells
                  if reference_hidden_shells is not None
                  else pre_stats.get("hidden_shells"))
    ref_files = (list(reference_mesh_files)
                 if reference_mesh_files is not None
                 else (pre_stats.get("mesh_files") or []))
    ref_area = (float(reference_area_m2) if reference_area_m2 is not None
                else float(pre_stats.get("area_m2") or 0.0))
    ledger["reference_area_m2"] = ref_area
    spec_dir = object_dir / ".native_build"
    spec_dir.mkdir(parents=True, exist_ok=True)
    spec_path = spec_dir / "spec.json"
    try:
        from p2s.dsl.twin.scene import run_program
        spec = run_program(program, values or None)
        spec.to_json(spec_path)
    except Exception as exc:
        ledger["skipped"] = f"spec_error:{type(exc).__name__}:{exc}"
        return ledger
    prune_stale_visual_files(
        object_dir, [link.name for link in spec.links])
    try:
        result = _run_blender_native(spec_path, object_dir,
                                     blender_bin=blender_bin,
                                     timeout=timeout)
        ledger["native_build"] = {"ok": True,
                                  "links": sorted((result.get("links")
                                                   or {}).keys())}
    except BlenderError as exc:
        ledger["native_build"] = {"ok": False, "error": str(exc)}
        if apply:
            _restore_backup(object_dir, backup)
        return ledger
    # Regenerate physics model/object.xml from the native visual meshes.
    try:
        from p2s.scene.phase8_arms import watertight_repair_enabled
        export_asset(object_dir, repair=watertight_repair_enabled())
    except Exception as exc:
        ledger["export_error"] = f"{type(exc).__name__}: {exc}"
        if apply:
            _restore_backup(object_dir, backup)
        return ledger
    # Parity vs twin program.
    if run_parity:
        try:
            from p2s.scene.fitted_facts import _twin_bbox, _silhouette_iou
            twin_box = _twin_bbox(object_dir, values)
            native_stats = _visual_mesh_stats(object_dir)
            bbox_delta = None
            if twin_box is not None and native_stats.get("bbox_min") is not None:
                tw_lo = np.asarray(twin_box[0], dtype=float)
                tw_hi = np.asarray(twin_box[1], dtype=float)
                na_lo = np.asarray(native_stats["bbox_min"], dtype=float)
                na_hi = np.asarray(native_stats["bbox_max"], dtype=float)
                bbox_delta = float(max(
                    np.max(np.abs(na_lo - tw_lo)),
                    np.max(np.abs(na_hi - tw_hi))))
            iou = _silhouette_iou(object_dir, object_dir / "object.xml",
                                  values, cameras=None)
            parity_ok = bool(
                bbox_delta is not None and bbox_delta <= PARITY_BBOX_MAX_M + 1e-12
                and iou is not None and iou >= PARITY_IOU_MIN - 1e-12)
            ledger["parity"] = {
                "checked": True, "passed": parity_ok,
                "bbox_delta_m": bbox_delta,
                "bbox_max_m": PARITY_BBOX_MAX_M,
                "silhouette_iou": iou,
                "silhouette_iou_min": PARITY_IOU_MIN,
            }
        except Exception as exc:
            ledger["parity"] = {"checked": True, "passed": False,
                                "error": f"{type(exc).__name__}: {exc}"}
    # Anti-inflation audit on the materialized meshes.
    native_stats = _visual_mesh_stats(object_dir)
    area_ratio = (float(native_stats["area_m2"]) / ref_area
                  if ref_area > 0 else None)
    shell = _shell_anti_inflation(object_dir)
    observed = _observed_consistency(object_dir, object_dir / "object.xml")
    area_ok = bool(area_ratio is not None and area_ratio <= MAX_AREA_RATIO)
    observed_ok = bool(observed is not None and ref_observed is not None
                       and observed >= ref_observed - OBSERVED_CONSISTENCY_MARGIN)
    ref_hidden_int = int(ref_hidden) if ref_hidden is not None else 0
    hidden_ok = bool(int(shell.get("hidden_shells") or 0) <= ref_hidden_int)
    ref_by_name = {str(r.get("file")): r for r in ref_files}
    integrity_violations = []
    for rep in shell.get("linked_mesh_files") or []:
        name = str(rep.get("file"))
        base = ref_by_name.get(name)
        if base is None:
            if (_integrity_defect_count(rep) > 0
                    or int(rep.get("hidden_shells") or 0) > 0):
                integrity_violations.append(
                    f"new_mesh_defect:{name}")
        else:
            if _integrity_defect_count(rep) > _integrity_defect_count(base):
                integrity_violations.append(
                    f"integrity_regressed:{name}")
            if int(rep.get("hidden_shells") or 0) > int(
                    base.get("hidden_shells") or 0):
                integrity_violations.append(f"hidden_shell_added:{name}")
    integrity_ok = bool(not integrity_violations)
    anti_ok = bool(area_ok and observed_ok and hidden_ok and integrity_ok)
    ledger["anti_inflation"] = {
        "passed": anti_ok,
        "geometry_richness_no_hidden_shell": bool(hidden_ok),
        "hidden_shells": int(shell.get("hidden_shells") or 0),
        "reference_hidden_shells": ref_hidden_int,
        "mesh_integrity": shell,
        "integrity_violations": integrity_violations,
        "surface_area_ratio": area_ratio,
        "surface_area_ratio_max": MAX_AREA_RATIO,
        "observed_consistency_iou": observed,
        "reference_observed_consistency_iou": ref_observed,
        "observed_consistency_margin": OBSERVED_CONSISTENCY_MARGIN,
        "observed_consistency_guard": "native >= reference - margin",
        "observed_consistency_min_reporting_floor": MIN_OBSERVED_CONSISTENCY,
    }
    parity_ok = ledger["parity"].get("passed") is True \
        if run_parity else True
    keep = bool(parity_ok and anti_ok)
    ledger["applied"] = bool(apply and keep)
    if apply and not keep:
        _restore_backup(object_dir, backup)
        try:
            export_asset(object_dir, repair=True)
        except Exception as exc:
            ledger["restore_export_error"] = f"{type(exc).__name__}: {exc}"
        ledger["rolled_back"] = True
    ledger["kept_native"] = keep
    _write(object_dir / "blender_native.json", ledger)
    return ledger
