"""Phase 16 P2: harness-only fitted facts override for the next build (A.2.1).

Paper A.2.1: "Fitted facts go to a file that only the harness writes and that
overrides the facts in the next build, so fitting a fact never edits the
program text."

* ``fitted_facts.json`` lives next to ``program.py``; only the harness
  (``SceneCoordinator`` repair-round path / the Phase 16 arm builder) writes
  it; Object Authors only read it.
* Builds consume admitted entries as ``values`` overrides of ``p.param``
  defaults (twin and Blender share the same override source); the program
  text is never edited (sha256 asserted identical before/after build).
* A twin/Blender parity check guards materialization: world bbox delta must
  be <= 5 mm and the silhouette IoU >= 0.97 (A.3.3 parity discipline).  On
  parity failure materialization is rejected, defaults are rebuilt, and the
  ledger records the failure.

The override switch defaults OFF (``P2S_FITTED_FACTS_OVERRIDE=1`` to enable).
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any, Mapping, Sequence

FITTED_FACTS_FILE = "fitted_facts.json"
PARITY_BBOX_TOL_M = 0.005
PARITY_SILHOUETTE_IOU_MIN = 0.97
PARITY_RES = 256


def fitted_facts_override_enabled() -> bool:
    return str(os.environ.get("P2S_FITTED_FACTS_OVERRIDE") or "").strip().lower() \
        in ("1", "true", "yes", "on")


def program_sha256(object_dir: str | Path) -> str | None:
    program = Path(object_dir) / "program.py"
    if not program.exists():
        return None
    return hashlib.sha256(program.read_bytes()).hexdigest()


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                              default=float) + "\n", encoding="utf-8")
    tmp.replace(path)


def read_fitted_facts(object_dir: str | Path) -> dict[str, Any]:
    return _read(Path(object_dir) / FITTED_FACTS_FILE)


def write_fitted_facts(object_dir: str | Path, fit_result: Mapping[str, Any],
                       *, round_index: int = 0,
                       views_seen: Sequence[str] | None = None,
                       widening: Mapping[str, Any] | None = None,
                       hinge: Mapping[str, Any] | None = None,
                       previous_values: Mapping[str, float] | None = None
                       ) -> dict[str, Any]:
    """Write the harness-only fitted facts file from a fit result."""
    object_dir = Path(object_dir)
    program = object_dir / "program.py"
    previous = dict(previous_values or {})
    if not previous:
        try:
            from p2s.dsl.twin.scene import run_program
            spec = run_program(program, None)
            previous = {name: float(meta["value"])
                        for name, meta in (spec.params or {}).items()}
        except Exception:
            previous = {}
    parameters = dict(fit_result.get("parameters") or {})
    admitted = bool(fit_result.get("admitted"))
    reasons = list(fit_result.get("rejection_reasons") or [])
    camera = fit_result.get("camera_correction") or {}
    camera_views = [name for name, info in (camera.get("per_view") or {}).items()
                    if info.get("identifiable")] if camera.get("enabled") else []
    default_views = list(views_seen or camera_views or [])
    entries: dict[str, Any] = {}
    for name, value in parameters.items():
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            continue
        prev = previous.get(name)
        changed = prev is None or abs(numeric - float(prev)) > 1e-12
        entries[name] = {
            "value": numeric,
            "previous": float(prev) if prev is not None else None,
            "source": "fitted" if admitted else "assumed",
            "views_seen": default_views,
            "admitted": bool(admitted),
            "admission_reasons": [] if admitted else reasons,
            "parity_bbox_delta_m": None,
        }
    payload = {
        "stage": "phase16_p2_fitted_facts",
        "written_by": "harness",
        "object_id": str(fit_result.get("object_id") or object_dir.name),
        "round": int(round_index),
        "entries": entries,
        "program_sha256": program_sha256(object_dir),
        "widening": dict(widening or fit_result.get("search_widening") or {
            "applied": False, "constants": []}),
        "hinge_objective": dict(hinge or fit_result.get("hinge_objective") or {
            "enabled": False, "weights": {}}),
        "fit_admitted": admitted,
        "materialized": False,
        "materialization_rejected": False,
    }
    _write(object_dir / FITTED_FACTS_FILE, payload)
    return payload


def admitted_overrides(object_dir: str | Path) -> dict[str, float]:
    """Admitted fitted values that may override p.param defaults on build."""
    record = read_fitted_facts(object_dir)
    if not record or record.get("materialization_rejected") is True:
        return {}
    out: dict[str, float] = {}
    for name, entry in (record.get("entries") or {}).items():
        if entry.get("admitted") is not True:
            continue
        if entry.get("source") not in ("fitted", "measured"):
            continue
        try:
            out[str(name)] = float(entry["value"])
        except (KeyError, TypeError, ValueError):
            continue
    return out


def _twin_bbox(object_dir: Path, overrides: Mapping[str, float]) -> list[list[float]] | None:
    from p2s.dsl.twin.scene import evaluate, run_program

    try:
        spec = run_program(object_dir / "program.py", dict(overrides))
        scene = evaluate(spec, dict(overrides), base_dir=object_dir)
        chunks = []
        for link in scene.links:
            chunks.append(link.world_verts().detach().cpu().double().numpy())
        import numpy as np
        verts = np.concatenate(chunks, axis=0)
        return [verts.min(axis=0).tolist(), verts.max(axis=0).tolist()]
    except Exception:
        return None


def _xml_world_bbox(object_xml: Path) -> list[list[float]] | None:
    try:
        import mujoco
        import numpy as np

        model = mujoco.MjModel.from_xml_path(str(object_xml))
        data = mujoco.MjData(model)
        mujoco.mj_forward(model, data)
        corners_all = []
        for geom_id in range(int(model.ngeom)):
            is_visual = int(model.geom_group[geom_id]) == 2 or (
                int(model.geom_contype[geom_id]) == 0
                and int(model.geom_conaffinity[geom_id]) == 0)
            if not is_visual:
                continue
            rot = np.asarray(data.geom_xmat[geom_id], dtype=float).reshape(3, 3)
            pos = np.asarray(data.geom_xpos[geom_id], dtype=float)
            mesh_id = int(model.geom_dataid[geom_id])
            if mesh_id >= 0 and hasattr(model, "mesh_vert"):
                adr = int(model.mesh_vertadr[mesh_id])
                num = int(model.mesh_vertnum[mesh_id])
                verts = np.asarray(model.mesh_vert[adr:adr + num], dtype=float)
                if len(verts):
                    corners_all.append(verts @ rot.T + pos)
                    continue
            aabb = np.asarray(model.geom_aabb[geom_id], dtype=float)
            center, half = aabb[:3], aabb[3:]
            corners = np.asarray([[center[0] + sx * half[0],
                                   center[1] + sy * half[1],
                                   center[2] + sz * half[2]]
                                  for sx in (-1, 1) for sy in (-1, 1)
                                  for sz in (-1, 1)])
            corners_all.append(corners @ rot.T + pos)
        if not corners_all:
            return None
        allc = np.concatenate(corners_all, axis=0)
        return [allc.min(axis=0).tolist(), allc.max(axis=0).tolist()]
    except Exception:
        return None


def _scaled_cameras(object_dir: Path, res: int = PARITY_RES) -> dict[str, Any]:
    cameras = _read(object_dir / "cameras.json")
    if not cameras:
        cameras = _read(object_dir / "evidence" / "cameras.json")
    if not cameras:
        raise FileNotFoundError("cameras.json missing for parity check")
    out = copy.deepcopy(cameras)
    original = cameras.get("resolution") or [512, 512]
    sx = res / float(original[0])
    sy = res / float(original[1])
    out["resolution"] = [res, res]
    for view in out.get("views") or []:
        k = view.get("K")
        if k is not None:
            kk = [list(row) for row in k]
            kk[0][0] *= sx
            kk[0][1] *= sx
            kk[0][2] *= sx
            kk[1][0] *= sy
            kk[1][1] *= sy
            kk[1][2] *= sy
            view["K"] = kk
        view["image_size"] = [res, res]
    return out


def _silhouette_iou(object_dir: Path, object_xml: Path,
                    overrides: Mapping[str, float],
                    cameras: Mapping[str, Any] | None = None) -> float | None:
    """Twin vs Blender-build silhouette IoU on canonical object cameras.

    Phase 16 P2 parity: uses canonical cameras derived from the twin bbox
    (front/side/top_front_30/isometric) so the comparison is independent of
    the evidence camera rig; the MuJoCo mask is restricted to visual geoms
    (group 2) so collision proxies never pollute the silhouette.
    """
    import tempfile

    import numpy as np
    import torch

    from p2s.dsl.twin.render import get_context, rasterize
    from p2s.dsl.twin.scene import evaluate, run_program
    from p2s.eval_benchmark.p2.cameras import cameras_for_bbox
    from p2s.scene_loop.render import prepare_render_xml

    twin_box = _twin_bbox(object_dir, overrides)
    if twin_box is None:
        return None
    canonical = cameras_for_bbox(twin_box[0], twin_box[1],
                                 resolution=PARITY_RES)
    try:
        spec = run_program(object_dir / "program.py", dict(overrides))
        scene = evaluate(spec, dict(overrides), base_dir=object_dir)
        for link in scene.links:
            link.verts = link.verts.float()
            link.pose = link.pose.float()
        device = "cuda" if torch.cuda.is_available() else "cpu"
        get_context(device)
        with torch.no_grad():
            out = rasterize([scene], canonical["views"], PARITY_RES,
                            device=device)
        twin_masks = (out.alpha[0, :, :, :, 0].detach().cpu().numpy() > 0.5)
    except Exception:
        return None
    ious: list[float] = []
    with tempfile.TemporaryDirectory(prefix="p2s_parity_") as tmp:
        tmp_dir = Path(tmp)
        cameras_path = tmp_dir / "cameras.json"
        # the render xml must live next to object.xml so its relative
        # meshdir="meshes" resolves to the object's meshes
        xml_path = object_dir / ".p2s_parity_render.xml"
        cameras_path.write_text(json.dumps(canonical), encoding="utf-8")
        try:
            prepare_render_xml(object_dir, cameras_path, out_path=xml_path,
                               source_xml=object_xml)
            os.environ.setdefault("MUJOCO_GL", "egl")
            import mujoco

            model = mujoco.MjModel.from_xml_path(str(xml_path))
            data = mujoco.MjData(model)
            mujoco.mj_forward(model, data)
            visual_ids = {gid for gid in range(int(model.ngeom))
                          if int(model.geom_group[gid]) == 2}
            if not visual_ids:
                visual_ids = {gid for gid in range(int(model.ngeom))
                              if int(model.geom_contype[gid]) == 0
                              and int(model.geom_conaffinity[gid]) == 0}
            renderer = mujoco.Renderer(model, height=PARITY_RES,
                                       width=PARITY_RES)
            try:
                for index, view in enumerate(canonical["views"]):
                    renderer.update_scene(data, camera=str(view["name"]))
                    renderer.enable_segmentation_rendering()
                    seg = np.asarray(renderer.render())
                    gids = seg[..., 0] if seg.ndim == 3 else seg
                    xml_mask = np.isin(gids, list(visual_ids))
                    twin_mask = twin_masks[index]
                    if twin_mask.shape != xml_mask.shape:
                        continue
                    union = int(np.logical_or(twin_mask, xml_mask).sum())
                    if union == 0:
                        continue
                    inter = int(np.logical_and(twin_mask, xml_mask).sum())
                    ious.append(inter / float(union))
            finally:
                renderer.close()
        except Exception:
            return None
        finally:
            try:
                xml_path.unlink()
            except OSError:
                pass
    return float(np.mean(ious)) if ious else None


def apply_build_with_overrides(object_dir: str | Path, *,
                               enable: bool | None = None,
                               run_parity: bool = True) -> dict[str, Any]:
    """Rebuild an object honoring admitted fitted facts (parity-guarded)."""
    object_dir = Path(object_dir)
    if enable is None:
        enable = fitted_facts_override_enabled()
    ledger: dict[str, Any] = {
        "stage": "phase16_p2_build_with_overrides",
        "object_id": object_dir.name,
        "enabled": bool(enable),
        "applied": False,
    }
    record = read_fitted_facts(object_dir)
    overrides = admitted_overrides(object_dir) if enable else {}
    program = object_dir / "program.py"
    if not enable or not overrides or not program.exists():
        ledger["reason"] = ("disabled" if not enable else
                            "no_fitted_facts" if not record else
                            "no_admitted_overrides")
        return ledger
    sha_before = program_sha256(object_dir)
    from p2s.blender_worker.client import build as blender_build
    from p2s.physics_export.export import export_asset
    from p2s.scene.phase8_arms import watertight_repair_enabled

    def _rebuild(values):
        blender_build(program, object_dir, values=values)
        for stale in ("object.xml", "physics.py", "physics_report.json"):
            path = object_dir / stale
            if path.exists():
                path.unlink()
        export_asset(object_dir, repair=watertight_repair_enabled())

    try:
        _rebuild(overrides)
    except Exception as exc:
        ledger.update({"applied": False, "reason": "build_failed",
                       "error": f"{type(exc).__name__}: {exc}"})
        return ledger
    sha_after = program_sha256(object_dir)
    ledger["program_sha256_unchanged"] = bool(sha_before == sha_after)
    ledger["program_sha256"] = sha_after
    if sha_before != sha_after:
        raise RuntimeError("program.py sha256 changed during fitted-facts build")
    parity: dict[str, Any] = {"checked": bool(run_parity), "passed": None}
    if run_parity:
        twin_box = _twin_bbox(object_dir, overrides)
        xml_box = _xml_world_bbox(object_dir / "object.xml")
        bbox_delta = None
        if twin_box is not None and xml_box is not None:
            import numpy as np
            lo = np.abs(np.asarray(twin_box[0]) - np.asarray(xml_box[0]))
            hi = np.abs(np.asarray(twin_box[1]) - np.asarray(xml_box[1]))
            bbox_delta = float(max(float(lo.max()), float(hi.max())))
        iou = None
        try:
            cameras = _scaled_cameras(object_dir)
            from p2s.gpu_lock import gpu_serialized
            iou = gpu_serialized(_silhouette_iou)(object_dir,
                                                  object_dir / "object.xml",
                                                  overrides, cameras)
        except Exception:
            iou = None
        passed = (bbox_delta is not None and bbox_delta <= PARITY_BBOX_TOL_M
                  and iou is not None and iou >= PARITY_SILHOUETTE_IOU_MIN)
        parity.update({
            "passed": bool(passed),
            "bbox_delta_m": bbox_delta,
            "bbox_tolerance_m": PARITY_BBOX_TOL_M,
            "silhouette_iou": iou,
            "silhouette_min": PARITY_SILHOUETTE_IOU_MIN,
            "twin_bbox": twin_box,
            "xml_bbox": xml_box,
        })
        if not passed:
            # Reject materialization: rebuild defaults and mark the record so
            # later builds also keep the defaults.
            try:
                _rebuild(None)
            except Exception as exc:
                parity["fallback_error"] = f"{type(exc).__name__}: {exc}"
            record["materialization_rejected"] = True
            record["materialized"] = False
            record["parity"] = parity
            record["program_sha256"] = program_sha256(object_dir)
            _write(object_dir / FITTED_FACTS_FILE, record)
            ledger.update({
                "applied": False, "reason": "parity_failed",
                "parity": parity,
                "program_sha256_unchanged": True,
            })
            return ledger
        for entry in (record.get("entries") or {}).values():
            entry["parity_bbox_delta_m"] = bbox_delta
    record["materialized"] = True
    record["parity"] = parity
    record["applied_overrides"] = overrides
    record["program_sha256"] = sha_after
    _write(object_dir / FITTED_FACTS_FILE, record)
    ledger.update({
        "applied": True, "reason": "materialized",
        "parity": parity, "overrides": overrides,
        "program_sha256_unchanged": True,
    })
    return ledger
