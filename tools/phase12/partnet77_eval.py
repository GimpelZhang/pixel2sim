#!/usr/bin/env python3
"""Phase 12 P6: PartNet-Mobility-77 official-identity benchmark (F5 ②).

Manifest: SINGAPO preprocessed PartNet-Mobility test split — 77 identities
(``data/data_split.json`` from https://github.com/3dlg-hcvc/singapo, the
paper-baseline 77 objects).  Saved under
``/mnt/E/pixel2sim/datasets/partnet_mobility/singapo77/`` with sha256 and the
request/response record (``request_response_record.json``); the official
SAPIEN gated HF dataset was queried and is manual-gated (recorded, not
obtained).

Sampling: deterministic prefix of the manifest (first N>=10 identities; default
12).  Each sampled object's preprocessed files (``object.json`` + ``objs/``)
were fetched from the SINGAPO pm.zip via HTTP Range requests (no 13 GB full
download; fetch record in ``fetch_record_first12.json``).

Measurement (E.6 caliber, unchanged): each SINGAPO object is converted to a
temporary MJCF (bodies at joint origins, part meshes in the rest frame, hinge/
slide joints with declared ranges) and evaluated with the frozen Phase 8 E.6
implementation ``p2s.metrics.ppen_paper.evaluate_scene`` (manifold3d double
precision ``d = 2V/(A*D) > 0.005``; rest + E.6 state sets, state cap 420).

Honest limitations recorded in the summary:
  * these are GT PartNet-Mobility assets (SINGAPO preprocessed), not the
    paper's reconstructed assets: internal caliber comparison only;
  * the Phase 11 pilot-500 mirror archive sha256 (``284f0fe3...``) differs
    from its README declaration (``940b218c...``) — footnote carried on every
    PartNet number.

    python3 tools/phase12/partnet77_eval.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import math
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_DATASET = Path(
    "/mnt/E/pixel2sim/datasets/partnet_mobility/singapo77")
DEFAULT_OUT = Path("/mnt/E/pixel2sim/runs_p12/p6/partnet77_summary.json")
DEFAULT_MANIFEST = DEFAULT_DATASET / "manifest_singapo77.txt"
PILOT500_NOTE = {
    "measured_sha256": "284f0fe3382328a1f5e1ded68c6b795a8367ccdfe945e0464b8f33496f494815",
    "readme_declared_sha256": "940b218cae37b62ab07ed15f7395f8b022e14e32f543e2284a91048e9e3cd31c",
    "matches_readme": False,
    "note": "Phase 11 pilot-500 mirror archive sha256 differs from its README; "
            "every PartNet number carries this footnote.",
}
LIMITATION_NOTE = (
    "PartNet-Mobility GT assets (SINGAPO preprocessed) vs the paper's "
    "reconstructed-asset E.6 evaluation are not equivalent; numbers are "
    "internal caliber-only and must carry the asset-difference and "
    "pilot-500 sha256 footnotes.")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def load_obj(path: Path) -> tuple[np.ndarray, np.ndarray]:
    verts: list[list[float]] = []
    faces: list[list[int]] = []
    try:
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64)
    for line in lines:
        if line.startswith("v "):
            parts = line.split()
            if len(parts) >= 4:
                verts.append([float(parts[1]), float(parts[2]), float(parts[3])])
        elif line.startswith("f "):
            tokens = [t.split("/")[0] for t in line.split()[1:]]
            try:
                idx = [int(t) - 1 for t in tokens]
            except ValueError:
                continue
            for k in range(1, len(idx) - 1):
                faces.append([idx[0], idx[k], idx[k + 1]])
    if not verts or not faces:
        return np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64)
    v = np.asarray(verts, dtype=float)
    f = np.asarray(faces, dtype=np.int64)
    f = np.where(f < 0, f + len(v), f)
    return v, f


def build_mjcf(object_dir: Path, out_xml: Path, work_dir: Path,
               object_id: str) -> dict[str, Any]:
    """Convert one SINGAPO preprocessed PartNet object to MJCF."""
    data = json.loads((object_dir / "object.json").read_text(encoding="utf-8"))
    nodes = data.get("diffuse_tree") or data.get("tree") or []
    by_id = {int(n["id"]): n for n in nodes}
    if not by_id:
        raise ValueError("empty diffuse_tree")

    origins: dict[int, np.ndarray] = {}

    def origin_of(nid: int, depth: int = 0) -> np.ndarray:
        if nid in origins:
            return origins[nid]
        n = by_id[nid]
        j = n.get("joint") or {}
        p = int(n.get("parent", -1))
        if j.get("type") in ("revolute", "prismatic") and isinstance(
                j.get("axis"), dict) and j["axis"].get("origin") is not None:
            org = np.asarray(j["axis"]["origin"], dtype=float)
        elif p in (-1, nid) or depth > 20:
            org = np.zeros(3)
        else:
            org = origin_of(p, depth + 1).copy()
        origins[nid] = org
        return org

    for nid in by_id:
        origin_of(nid)

    work_dir.mkdir(parents=True, exist_ok=True)
    mesh_dir = work_dir / "meshes"
    mesh_dir.mkdir(parents=True, exist_ok=True)
    mesh_paths: dict[int, str] = {}
    for nid, n in sorted(by_id.items()):
        vs, fs, off = [], [], 0
        for rel in n.get("objs") or []:
            v, f = load_obj(object_dir / rel)
            if len(v) == 0 or len(f) == 0:
                continue
            vs.append(v - origins[nid])
            fs.append(f + off)
            off += len(v)
        if not vs:
            continue
        V = np.concatenate(vs, axis=0)
        F = np.concatenate(fs, axis=0)
        rel = f"meshes/n{nid}.obj"
        path = work_dir / rel
        with path.open("w", encoding="utf-8") as fh:
            for row in V:
                fh.write(f"v {row[0]:.6f} {row[1]:.6f} {row[2]:.6f}\n")
            for row in F:
                fh.write(f"f {int(row[0]) + 1} {int(row[1]) + 1} "
                         f"{int(row[2]) + 1}\n")
        mesh_paths[nid] = rel

    root = ET.Element("mujoco", {"model": f"singapo_{object_id}"})
    ET.SubElement(root, "compiler", {"angle": "radian", "meshdir": ".",
                                     "autolimits": "true"})
    asset = ET.SubElement(root, "asset")
    for nid, rel in sorted(mesh_paths.items()):
        ET.SubElement(asset, "mesh", {"name": f"m{nid}", "file": rel})
    worldbody = ET.SubElement(root, "worldbody")
    joints_meta: list[dict[str, Any]] = []

    def add_body(parent_el: ET.Element, nid: int) -> None:
        n = by_id[nid]
        p = int(n.get("parent", -1))
        oi = origins[nid]
        op = origins[p] if p in origins else np.zeros(3)
        body = ET.SubElement(parent_el, "body", {
            "name": f"{object_id}__n{nid}_{n.get('name', 'part')}",
            "pos": " ".join(f"{x:.6f}" for x in (oi - op)),
        })
        j = n.get("joint") or {}
        jt = str(j.get("type") or "fixed")
        if p in (-1, nid):
            ET.SubElement(body, "freejoint",
                          {"name": f"{object_id}__root_free"})
        ET.SubElement(body, "inertial", {
            "pos": "0 0 0", "mass": "1", "diaginertia": "1 1 1"})
        if jt in ("revolute", "prismatic") and isinstance(j.get("axis"), dict):
            ax = j["axis"].get("direction") or [0.0, 0.0, 1.0]
            ax = np.asarray(ax, dtype=float)
            nrm = float(np.linalg.norm(ax))
            rng = j.get("range") or [0.0, 0.0]
            lo, hi = sorted([float(rng[0]), float(rng[1])])
            if jt == "revolute" and max(abs(lo), abs(hi)) > 2.0 * math.pi + 0.1:
                lo, hi = math.radians(lo), math.radians(hi)
            if nrm > 1e-9 and hi - lo > 1e-9:
                ax = ax / nrm
                ET.SubElement(body, "joint", {
                    "name": f"{object_id}__j{nid}_{n.get('name', 'j')}",
                    "type": "hinge" if jt == "revolute" else "slide",
                    "axis": " ".join(f"{x:.6f}" for x in ax),
                    "limited": "true",
                    "range": f"{lo:.6f} {hi:.6f}",
                })
                joints_meta.append({"node": nid, "name": n.get("name"),
                                    "type": jt, "range": [lo, hi],
                                    "axis": ax.tolist()})
        if nid in mesh_paths:
            ET.SubElement(body, "geom", {
                "name": f"{object_id}__g{nid}", "type": "mesh",
                "mesh": f"m{nid}", "group": "2",
                "contype": "0", "conaffinity": "0"})
        for cid, cn in by_id.items():
            if int(cn.get("parent", -1)) == nid:
                add_body(body, cid)

    roots = [nid for nid, n in by_id.items()
             if int(n.get("parent", -1)) in (-1, nid)]
    for rid in roots:
        add_body(worldbody, rid)
    out_xml.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(root).write(out_xml, encoding="utf-8", xml_declaration=False)
    return {"object_id": object_id, "n_nodes": len(by_id),
            "n_mesh_nodes": len(mesh_paths), "n_motion_joints": len(joints_meta),
            "joints": joints_meta, "roots": roots}


def evaluate_object(object_dir: Path, object_id: str, work_root: Path, *,
                    max_pairs_states: int = 420) -> dict[str, Any]:
    from p2s.metrics.ppen_paper import evaluate_scene

    work = work_root / object_id.replace("/", "_")
    xml = work / "object.xml"
    started = time.monotonic()
    meta = build_mjcf(object_dir, xml, work, object_id)
    res = evaluate_scene(xml, state_mode="all",
                         max_pairs_states=max_pairs_states)
    return {
        "object_id": object_id,
        "conversion": meta,
        "n_links": res.get("n_links"),
        "rest_ppen_percent": res.get("ppen_percent"),
        "rest_penetrating_pairs": (res.get("rest") or {}).get(
            "penetrating_link_pairs"),
        "rest_total_pairs": (res.get("rest") or {}).get("total_link_pairs"),
        "penetrating_objects_rest": res.get("penetrating_objects_rest"),
        "penetrating_objects_any": res.get("penetrating_objects_any"),
        "penetrating_pair_count_any": res.get("penetrating_pair_count_any"),
        "states": res.get("states"),
        "unmeasured_components": res.get("unmeasured_components"),
        "objects_meta": res.get("objects"),
        "wall_seconds": round(time.monotonic() - started, 2),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", default=str(DEFAULT_DATASET))
    parser.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--n", type=int, default=12)
    parser.add_argument("--max-pairs-states", type=int, default=420)
    args = parser.parse_args(argv)
    dataset = Path(args.dataset)
    manifest_path = Path(args.manifest)
    identities = [line.strip() for line in manifest_path.read_text(
        encoding="utf-8").splitlines() if line.strip()]
    sample = identities[:max(0, int(args.n))]
    record = {}
    rr_path = dataset / "request_response_record.json"
    if rr_path.exists():
        record = json.loads(rr_path.read_text(encoding="utf-8")) or {}
    manifest_json = dataset / "manifest_singapo77.json"
    manifest_meta = (json.loads(manifest_json.read_text(encoding="utf-8"))
                     if manifest_json.exists() else {})
    manifest_sha = _sha256(manifest_path)
    work_root = Path(args.out).parent / "partnet77_mjcf"
    result_dir = Path(args.out).parent / "partnet77_results"
    result_dir.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []
    for ident in sample:
        cat, mid = ident.split("/", 1)
        obj_dir = dataset / "objects" / cat / mid
        if not (obj_dir / "object.json").exists():
            rows.append({"object_id": ident,
                         "error": "missing fetched object files"})
            print(f"[p12-partnet77] {ident}: MISSING", flush=True)
            continue
        try:
            row = evaluate_object(obj_dir, f"{cat}_{mid}", work_root,
                                  max_pairs_states=args.max_pairs_states)
        except Exception as exc:
            row = {"object_id": ident,
                   "error": f"{type(exc).__name__}: {exc}"}
        row["identity"] = ident
        rows.append(row)
        (result_dir / f"{cat}_{mid}.json").write_text(
            json.dumps(row, indent=2, default=float) + "\n", encoding="utf-8")
        print(f"[p12-partnet77] {ident}: links={row.get('n_links')} "
              f"rest_ppen={row.get('rest_ppen_percent')} "
              f"any={row.get('penetrating_objects_any')} "
              f"err={row.get('error')} t={row.get('wall_seconds')}s",
              flush=True)
    ok_rows = [r for r in rows if not r.get("error")]
    rest_ppen = [float(r["rest_ppen_percent"]) for r in ok_rows
                 if r.get("rest_ppen_percent") is not None]
    rest_objs = sum(1 for r in ok_rows
                    if r.get("penetrating_objects_rest"))
    any_objs = sum(1 for r in ok_rows
                   if r.get("penetrating_objects_any"))
    summary = {
        "stage": "phase12_p6_partnet77_eval",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "manifest_file_recorded": True,
        "manifest_sha256_recorded": True,
        "manifest": {
            "path": str(manifest_path),
            "sha256": manifest_sha,
            "n_identities": len(identities),
            "source_repo": "https://github.com/3dlg-hcvc/singapo",
            "source_file": "data/data_split.json (test split)",
            "identities_sha256_recorded": manifest_meta.get(
                "sha256_manifest_txt"),
            "manifest_file_recorded": True,
            "manifest_sha256_recorded": True,
        },
        "request_response": {
            "path": str(rr_path),
            "recorded": bool(record),
            "official_sapien_gated": record.get("official_sapien_gated_attempt"),
            "singapo_manifest": record.get("singapo_manifest"),
            "singapo_sample_fetch_recorded": bool(
                record.get("singapo_sample_fetch")),
        },
        "request_response_recorded": bool(record),
        "dataset_available": bool(ok_rows),
        "sampling": {
            "rule": "deterministic prefix of manifest_singapo77.txt",
            "n_requested": len(sample),
            "n_evaluated_ok": len(ok_rows),
            "identities": sample,
        },
        "objects_sampled": len(ok_rows),
        "measurement_recorded": bool(ok_rows),
        "metric": ("E.6 caliber: manifold3d double precision d=2V/(AD)>0.005; "
                   "rest + state sets (cap 420) via frozen "
                   "p2s.metrics.ppen_paper.evaluate_scene"),
        "rest_ppen_percent_mean": (float(np.mean(rest_ppen))
                                   if rest_ppen else None),
        "rest_objects_with_penetration": int(rest_objs),
        "any_state_objects_with_penetration": int(any_objs),
        "rows": rows,
        "footnote": {
            "limitation": LIMITATION_NOTE,
            "pilot500_sha256": PILOT500_NOTE,
            "recorded": True,
        },
        "footnote_recorded": True,
        "model_calls": 0,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2, ensure_ascii=False,
                              default=float) + "\n", encoding="utf-8")
    print(f"WROTE {out}")
    print(json.dumps({k: summary[k] for k in (
        "objects_sampled", "rest_ppen_percent_mean",
        "rest_objects_with_penetration",
        "any_state_objects_with_penetration", "measurement_recorded")},
        indent=1, default=float))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
