#!/usr/bin/env python3
"""Phase 9 P2: intra-object self-intersection pilot decomposition (pre-CP1).

Runs the E.6 state-union penetration evaluation on a run root and decomposes
every intra-object link self-intersection (same object, two links) by
repairability:

  * ``program_layout_repairable_joint_origin`` -- parent/child hinge pair whose
    AABB overlap can be removed by a small joint-origin offset
    (<= 0.08 m, program parameter adjustment);
  * ``program_layout_unrepairable`` -- no parent/child joint, non-hinge, or
    needed offset above the bound;
  * ``declared_fit_overlap`` -- the object program/joint or scene XML declares
    a designed contact/fit (contact_exempt / contact exclude) for the pair;
  * ``asset_inherent`` -- single-link/asset overlap without an authored
    program (fallback geometry).

Writes the per-scene/per-pair decomposition and the repairable vs unrepairable
calibration lists; anything unrepairable is listed for the CP1 report and is
NOT silently fixed.

    tools/run.sh python tools/phase9/intra_object_pilot.py \
        --root /mnt/E/pixel2sim/runs_p9/p1 \
        --out /mnt/E/pixel2sim/runs_p9/p2/intra_object_pilot.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

SCENES = [
    "robocasa_layout02_style01",
    "robocasa_layout03_style01",
    "robocasa_layout04_style03",
    "robocasa_layout05_style05",
    "robocasa_layout06_style01",
    "robocasa_layout07_style07",
    "robocasa_layout08_style01",
    "robocasa_layout09_style09",
    "robocasa_layout10_style01",
]
MAX_JOINT_OFFSET_M = 0.08


def _read_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _joint_calls(program_text: str) -> list[str]:
    calls = []
    for match in re.finditer(r"p\.joint\(", program_text):
        start = program_text.index("(", match.start())
        depth = 0
        quote = None
        for index in range(start, len(program_text)):
            ch = program_text[index]
            if quote:
                if ch == quote and program_text[index - 1] != "\\":
                    quote = None
                continue
            if ch in ("'", '"'):
                quote = ch
            elif ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    calls.append(program_text[start:index + 1])
                    break
    return calls


def _declared_pairs(program_text: str, excluded: set[tuple[str, str]]) -> set[tuple[str, str]]:
    """Parent-child pairs that explicitly declare a designed contact fit."""
    pairs = set(excluded)
    for call in _joint_calls(program_text):
        if "contact_exempt" not in call:
            continue
        pm = re.search(r"parent\s*=\s*[\"']([^\"']+)[\"']", call)
        cm = re.search(r"child\s*=\s*[\"']([^\"']+)[\"']", call)
        if pm and cm:
            pairs.add(tuple(sorted((pm.group(1), cm.group(1)))))
    return pairs


def _joint_parent_map(object_xml: Path) -> tuple[dict[str, str], set[str]]:
    """Return (child -> parent_joint_name, declared excluded body pairs)."""
    if not object_xml.exists():
        return {}, set()
    try:
        root = ET.parse(object_xml).getroot()
    except ET.ParseError:
        return {}, set()
    world = root.find("worldbody")
    child_map: dict[str, str] = {}
    if world is not None:
        def walk(body: ET.Element, parent: str | None) -> None:
            name = body.get("name") or ""
            joint = body.find("joint")
            if joint is not None and parent is not None:
                child_map[name] = parent
            for child in body.findall("body"):
                walk(child, name)
        for body in world.findall("body"):
            walk(body, None)
    excluded = set()
    for excl in root.iter("exclude"):
        a, b = excl.get("body1"), excl.get("body2")
        if a and b:
            excluded.add(tuple(sorted((a, b))))
    return child_map, excluded


def _body_aabb(run_dir: Path, object_id: str, link_name: str) -> dict[str, Any] | None:
    from p2s.scene.joint_repair import _link_aabb_world

    return _link_aabb_world(run_dir / "scene" / "scene.xml", object_id, link_name)


def _strip_object_prefix(link: str, object_id: str) -> str:
    prefix = f"{object_id}__"
    return link[len(prefix):] if link.startswith(prefix) else link


def classify_pair(run_dir: Path, object_id: str, link_a: str, link_b: str,
                  *, object_cache: dict[str, Any], state: str = "rest") -> dict[str, Any]:
    la = _strip_object_prefix(link_a, object_id)
    lb = _strip_object_prefix(link_b, object_id)
    obj_dir = run_dir / "objects" / object_id
    if object_id not in object_cache:
        child_map, excluded = _joint_parent_map(obj_dir / "object.xml")
        program_path = obj_dir / "program.py"
        program_text = (program_path.read_text(encoding="utf-8")
                        if program_path.exists() else "")
        object_cache[object_id] = (child_map, excluded, program_path, program_text,
                                   _declared_pairs(program_text, excluded))
    child_map, excluded, program_path, program_text, declared_pairs = object_cache[object_id]
    declared = tuple(sorted((la, lb))) in declared_pairs
    child, parent = None, None
    if la in child_map and child_map[la] == lb:
        child, parent = la, lb
    elif lb in child_map and child_map[lb] == la:
        child, parent = lb, la
    needed = None
    axis = None
    if child is not None:
        box_a = _body_aabb(run_dir, object_id, la)
        box_b = _body_aabb(run_dir, object_id, lb)
        if box_a and box_b:
            overlap = (np.minimum(box_a["max"], box_b["max"])
                       - np.maximum(box_a["min"], box_b["min"]))
            if np.any(overlap > 0):
                axis = int(np.argmin(overlap))
                needed = float(overlap[axis]) + 0.004
    if declared:
        cls = "declared_fit_overlap"
    elif state != "rest":
        # Collision appears only in a sampled joint state (sweep/protocol):
        # the rest-state AABB does not give a valid origin offset; repair
        # needs joint-range / hinge-geometry parameter work (P2 sweep repair).
        cls = "joint_sweep_collision"
    elif child is not None and needed is not None and 0.0 < needed <= MAX_JOINT_OFFSET_M:
        cls = "program_layout_repairable_joint_origin"
    elif not program_path.exists():
        cls = "asset_inherent"
    else:
        cls = "program_layout_unrepairable"
    return {
        "object_id": object_id,
        "links": [la, lb],
        "classification": cls,
        "child_link": child,
        "parent_link": parent,
        "axis": ("x", "y", "z")[axis] if axis is not None else None,
        "needed_offset_m": needed,
        "declared_contact_exempt": bool(declared),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default="/mnt/E/pixel2sim/runs_p9/p1")
    parser.add_argument("--out", default="/mnt/E/pixel2sim/runs_p9/p2/intra_object_pilot.json")
    parser.add_argument("--scenes", default=None)
    parser.add_argument("--state-mode", default="all", choices=["all", "rest"])
    args = parser.parse_args(argv)

    from p2s.metrics.ppen_paper import evaluate_scene

    scenes = args.scenes.split(",") if args.scenes else list(SCENES)
    root = Path(args.root)
    rows = []
    totals: dict[str, int] = {}
    for scene in scenes:
        xml = root / scene / "scene" / "scene.xml"
        if not xml.exists():
            rows.append({"scene_id": scene, "error": "missing scene.xml"})
            continue
        started = time.monotonic()
        result = evaluate_scene(xml, state_mode=args.state_mode)
        pairs = result.get("penetrating_pairs_any") or []
        cache: dict[str, Any] = {}
        intra = {}
        for entry in pairs:
            la = str(entry.get("link_a", ""))
            lb = str(entry.get("link_b", ""))
            oa = la.split("::", 1)[0]
            ob = lb.split("::", 1)[0]
            if not oa or oa != ob:
                continue
            key = (oa, la.split("::", 1)[-1], lb.split("::", 1)[-1])
            if key in intra:
                continue
            classified = classify_pair(root / scene, oa, key[1], key[2],
                                      object_cache=cache,
                                      state=str(entry.get("state") or "rest"))
            classified["d"] = entry.get("d")
            classified["state"] = entry.get("state")
            intra[key] = classified
        intra_list = list(intra.values())
        for item in intra_list:
            cls = item["classification"]
            totals[cls] = totals.get(cls, 0) + 1
        object_counts: dict[str, int] = {}
        for item in intra_list:
            object_counts[item["object_id"]] = object_counts.get(item["object_id"], 0) + 1
        rows.append({
            "scene_id": scene,
            "objects_with_intra_object_self_intersection": sorted(object_counts),
            "n_intra_object_pairs": len(intra_list),
            "intra_pairs": intra_list,
            "wall_seconds": round(time.monotonic() - started, 2),
        })
        print(f"[pilot] {scene}: intra pairs={len(intra_list)} objects={sorted(object_counts)} "
              f"classes={ {c: sum(1 for i in intra_list if i['classification']==c) for c in set(i['classification'] for i in intra_list)} }",
              flush=True)
    repairable = [item for row in rows for item in row.get("intra_pairs", [])
                  if item["classification"] in ("program_layout_repairable_joint_origin",
                                                "joint_sweep_collision")]
    unrepairable = [item for row in rows for item in row.get("intra_pairs", [])
                    if item["classification"] in ("program_layout_unrepairable",
                                                  "asset_inherent")]
    payload = {
        "tool": "tools/phase9/intra_object_pilot.py",
        "root": str(root),
        "state_mode": args.state_mode,
        "scenes": rows,
        "classification_totals": totals,
        "repairable": repairable,
        "unrepairable": unrepairable,
        "declared_fit_overlap": [item for row in rows for item in row.get("intra_pairs", [])
                                 if item["classification"] == "declared_fit_overlap"],
        "note": ("Unrepairable intra-object pairs are listed for CP1; F3③ scope "
                 "must not be changed after the fact."),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=float) + "\n",
                   encoding="utf-8")
    print(f"[pilot] totals={totals} repairable={len(repairable)} "
          f"unrepairable={len(unrepairable)} -> {out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
