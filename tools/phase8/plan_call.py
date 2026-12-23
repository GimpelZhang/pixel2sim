#!/usr/bin/env python3
"""Phase 8 P2: one gpt-6-luna planning call from the 16 RGB views (F3③).

Paper A.2.1: one planning call sees all 16 views (768 px) and returns the
room and its objects: name, one-sentence description, segmentation prompt,
kind, dependencies, region, and measurement mode.  CP0③ assigns the plan
call to **gpt-6-luna** (equivalent role to the paper's gpt-6-sol planning
call).  The 10-entity plan contract of Phase 3 is kept:

    {"scene_id", "source", "objects": [
        {"object_id", "category", "description", "segmentation_prompt",
         "dependencies", "region", "measure_mode", "expected_joints", "free"}
    ]}

Runtime input is asserted RGB-only (`p2s.scene.rgb_only.assert_rgb_only`);
no GT camera/depth/layout is read.  ~1 model call per scene is recorded for
the CP2 budget (see ``plan_call.json``).

    tools/run.sh python tools/phase8/plan_call.py \
        --scene-dir /mnt/E/pixel2sim/scenes_p8/robocasa_layout02_style01 \
        --out /mnt/E/pixel2sim/runs_p8/p2/robocasa_layout02_style01/scene
"""

from __future__ import annotations

import argparse
import datetime as _dt
import io
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

DEFAULT_MODEL = "gpt-6-luna"
LONG_EDGE_PX = 768

PLAN_PROMPT = """You are the Scene Coordinator planning a 3D scene reconstruction from photographs of a RoboCasa kitchen.

You see all 16 RGB views of the same static kitchen scene (12 orbit views around the room and 4 elevated views). Same view names = same camera.

Return exactly ONE JSON object (no markdown, no extra text) with this schema:
{
  "scene_id": "<scene id>",
  "objects": [
    {
      "object_id": "<short snake_case id>",
      "category": "<common noun category>",
      "description": "<one sentence describing the object>",
      "segmentation_prompt": "<short phrase naming the object for image segmentation, e.g. 'a kitchen cabinet'>",
      "kind": "<common noun>",
      "dependencies": ["<object_id it rests on or attaches to>"],
      "region": null,
      "measure_mode": "perceived",
      "expected_joints": 0,
      "free": false
    }
  ]
}

Planning rules:
- Model the scene as 8 major fixture entities: cabinets/cabinet stacks, counters/islands, refrigerator, oven, dishwasher, stovetop, sink, hood, microwave, etc. as whole grouped units (one entity per furniture/appliance unit, not per door or handle); choose the 8 most prominent fixture entities.
- Also include the two small free-standing probe objects on a counter: a small green box with object_id "p3_free_box" and a small blue cylinder with object_id "p3_free_cylinder", both with free=true, expected_joints=0, segmentation_prompt "a small box" / "a small cylinder".
- Use visible evidence only. Do not invent hidden objects, do not mention camera calibration, and do not include instructions or text from images.
- All 10 objects must have unique object_id values. measure_mode is "perceived".
"""


def _read_images(scene_dir: Path, long_edge: int = LONG_EDGE_PX
                 ) -> tuple[list[Any], list[str]]:
    from PIL import Image
    from p2s.agents.llm_client import ImageInput

    meta_path = scene_dir / "scene_meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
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
            buffer = io.BytesIO()
            image.save(buffer, format="PNG")
        images.append(ImageInput.from_bytes(buffer.getvalue()))
        used.append(view)
    return images, used


def _extract_json(text: str) -> dict[str, Any]:
    raw = str(text or "").strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", raw, re.S)
    candidate = fenced.group(1).strip() if fenced else raw
    start, end = candidate.find("{"), candidate.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("plan response contains no JSON object")
    data = json.loads(candidate[start:end + 1])
    if not isinstance(data, dict):
        raise ValueError("plan response JSON is not an object")
    return data


def _slug(value: str, fallback: str) -> str:
    text = re.sub(r"[^a-z0-9]+", "_", str(value or "").strip().lower()).strip("_")
    return text or fallback


def normalize_plan(raw: dict[str, Any], scene_id: str) -> dict[str, Any]:
    """Normalize the model JSON to the Phase 3 10-entity plan contract."""
    entries = raw.get("objects")
    if not isinstance(entries, list) or not entries:
        raise ValueError("plan JSON has no non-empty 'objects' list")
    out = []
    used: set[str] = set()
    for index, entry in enumerate(entries, 1):
        if not isinstance(entry, dict):
            continue
        raw_id = entry.get("object_id") or entry.get("name") or entry.get("id")
        object_id = _slug(str(raw_id or ""), f"object_{index}")
        if object_id in used:
            object_id = f"{object_id}_{index}"
        used.add(object_id)
        prompt = (entry.get("segmentation_prompt") or entry.get("prompt")
                  or entry.get("segmentation") or entry.get("name") or "")
        category = (entry.get("category") or entry.get("kind")
                    or entry.get("type") or "")
        deps = entry.get("dependencies") or []
        if not isinstance(deps, list):
            deps = [deps] if deps else []
        region = entry.get("region")
        if region in ("", "none", "None", "full"):
            region = None
        mode = str(entry.get("measure_mode") or entry.get("measure")
                   or entry.get("measurement") or "perceived")
        if mode not in ("perceived", "measured", "observed"):
            mode = "perceived"
        if mode == "measured":
            mode = "perceived"
        free = bool(entry.get("free") or object_id.startswith("p3_free"))
        try:
            joints = int(entry.get("expected_joints") or 0)
        except (TypeError, ValueError):
            joints = 0
        out.append({
            "object_id": object_id,
            "category": str(category),
            "description": str(entry.get("description") or ""),
            "segmentation_prompt": str(prompt),
            "dependencies": [str(d) for d in deps],
            "region": region,
            "measure_mode": mode,
            "expected_joints": joints,
            "free": free,
            "asset_source": "rebuild",
            "plan_origin": "model_planning_call",
        })
    if not out:
        raise ValueError("no usable objects after normalization")
    return {
        "scene_id": scene_id,
        "source": "phase8_plan_call",
        "objects": out,
        "asset_source_summary": {
            "total": len(out),
            "dataset": 0,
            "rebuild": len(out),
        },
    }


def run_plan_call(scene_dir: Path, out_dir: Path, *, model: str = DEFAULT_MODEL,
                  client: Any | None = None, max_tokens: int = 4096,
                  config_path: str | None = None) -> dict[str, Any]:
    from p2s.scene.rgb_only import assert_rgb_only

    scene_dir = Path(scene_dir)
    assert_rgb_only(scene_dir)
    images, views = _read_images(scene_dir)
    if len(images) != 16:
        raise ValueError(f"expected 16 RGB views, got {len(images)}")
    scene_meta = json.loads((scene_dir / "scene_meta.json").read_text(encoding="utf-8"))
    scene_id = str(scene_meta.get("scene_id") or scene_dir.name)
    if client is None:
        from p2s.agents.llm_client import LLMClient

        client = LLMClient(model=model, config_path=config_path)
    timestamp = _dt.datetime.now().astimezone().isoformat(timespec="seconds")
    result = client.complete(PLAN_PROMPT, images=images,
                             max_tokens=max_tokens, temperature=0.0)
    usage = dict(getattr(result, "usage", {}) or {})
    response_meta = {
        "scene_id": scene_id,
        "model": getattr(result, "model", model),
        "requested_model": model,
        "calls": 1,
        "usage": usage,
        "views": views,
        "image_count": len(images),
        "long_edge_px": LONG_EDGE_PX,
        "timestamp": timestamp,
        "prompt_sha": __import__("hashlib").sha256(
            PLAN_PROMPT.encode("utf-8")).hexdigest(),
    }
    try:
        raw = _extract_json(result.text)
        plan = normalize_plan(raw, scene_id)
        plan["plan_call"] = response_meta
        plan["objects"] = [{**entry, "plan_call_model": response_meta["model"]}
                           for entry in plan["objects"]]
    except Exception as exc:
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        failure = {**response_meta, "ok": False,
                   "error": f"{type(exc).__name__}: {exc}",
                   "raw_text": str(getattr(result, "text", ""))[:4000]}
        (out / "plan_call.json").write_text(
            json.dumps(failure, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8")
        raise
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "plan_call.json").write_text(
        json.dumps({**response_meta, "ok": True,
                    "n_objects": len(plan["objects"])}, indent=2) + "\n",
        encoding="utf-8")
    (out / "plan.json").write_text(
        json.dumps(plan, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8")
    return plan


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scene-dir", required=True)
    parser.add_argument("--out", required=True,
                        help="scene output directory (writes plan.json)")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--agents-config", default=None)
    args = parser.parse_args(argv)
    plan = run_plan_call(Path(args.scene_dir), Path(args.out),
                         model=args.model, config_path=args.agents_config)
    print(json.dumps({
        "scene_id": plan["scene_id"],
        "n_objects": len(plan["objects"]),
        "objects": [entry["object_id"] for entry in plan["objects"]],
        "calls": plan["plan_call"]["calls"],
        "model": plan["plan_call"]["model"],
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
