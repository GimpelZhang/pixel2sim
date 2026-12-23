"""Phase 8 P1: paper E.3.3 MLLM scene judge (Complete/Layout/Function).

Protocol (E.3.3 verbatim):

* one shared prompt (configs/judge.yaml, also reproduced in docs/phase8) is
  supplied as the system instruction;
* all 16 paired views (32 images) are supplied, each labeled by view ID and
  GT or prediction;
* images are resized to a maximum long edge of 640 pixels preserving aspect
  ratio;
* one response returns three integer scores in 1..7 plus visual evidence;
* repeated judgments are averaged per scene, then equally across valid scenes.

CP0 (2026-12-20): judge model = ``gpt-6-luna`` (same family as the scene
coordinator; self-judge bias is disclosed).
"""

from __future__ import annotations

import base64
import io
import json
import re
from pathlib import Path
from typing import Any, Mapping, Sequence

import yaml

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_JUDGE_CONFIG = ROOT / "configs" / "judge.yaml"
DIMENSIONS = ("complete", "layout", "function")


def load_judge_config(path: str | Path | None = None) -> dict[str, Any]:
    path = Path(path) if path else DEFAULT_JUDGE_CONFIG
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError(f"invalid judge config: {path}")
    return data


def judge_prompt(config: Mapping[str, Any] | None = None) -> str:
    cfg = config if config is not None else load_judge_config()
    prompt = str(cfg.get("prompt") or "").strip()
    if not prompt:
        raise ValueError("judge config has no prompt")
    return prompt


def _resize_png_bytes(path: str | Path, max_long_edge: int = 640) -> bytes:
    from PIL import Image

    with Image.open(path) as image:
        image = image.convert("RGB")
        width, height = image.size
        longest = max(width, height)
        if longest > max_long_edge:
            scale = float(max_long_edge) / float(longest)
            new_size = (max(1, int(round(width * scale))),
                        max(1, int(round(height * scale))))
            image = image.resize(new_size, Image.LANCZOS)
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()


def _image_block(path: str | Path, max_long_edge: int = 640) -> dict[str, Any]:
    data = base64.b64encode(_resize_png_bytes(path, max_long_edge)).decode("ascii")
    return {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                        "data": data}}


def _view_list(views: Sequence[str] | None, cameras: Mapping[str, Any] | None
               ) -> list[str]:
    if views is not None:
        return [str(v) for v in views]
    if cameras:
        names = [str(view.get("name")) for view in cameras.get("views") or []
                 if view.get("name") is not None]
        if names:
            return names
    from p2s.metrics.scene_dinov3 import FIXED_VIEWS_16

    return list(FIXED_VIEWS_16)


def build_judge_content(scene_input_dir: str | Path,
                        prediction_rgb: str | Path | Mapping[str, Any],
                        *, views: Sequence[str] | None = None,
                        max_long_edge: int = 640) -> dict[str, Any]:
    """Build the labeled 32-image content blocks for one scene.

    Returns ``{"content": [...], "views": [...], "n_images": 32,
    "missing": [...]}``.  Each view contributes a text label + GT image +
    text label + prediction image, paired by fixed view ID.
    """
    scene_input = Path(scene_input_dir)
    cameras = None
    cameras_path = scene_input / "cameras.json"
    if cameras_path.exists():
        try:
            cameras = json.loads(cameras_path.read_text(encoding="utf-8"))
        except ValueError:
            cameras = None
    wanted = _view_list(views, cameras)
    content: list[dict[str, Any]] = []
    missing: list[str] = []
    for view in wanted:
        gt_path = scene_input / "rgb" / f"{view}.png"
        if isinstance(prediction_rgb, Mapping):
            pred_value = prediction_rgb.get(view)
            pred_path = Path(str(pred_value)) if pred_value is not None else None
        else:
            candidate = Path(str(prediction_rgb)) / f"{view}.png"
            pred_path = candidate if candidate.exists() else None
        if pred_path is None or not pred_path.exists() or not gt_path.exists():
            missing.append(view)
            continue
        content.append({"type": "text",
                        "text": f"view={view} | source=GT"})
        content.append(_image_block(gt_path, max_long_edge))
        content.append({"type": "text",
                        "text": f"view={view} | source=prediction"})
        content.append(_image_block(pred_path, max_long_edge))
    return {"content": content, "views": wanted,
            "n_images": sum(1 for block in content if block["type"] == "image"),
            "missing": missing}


def parse_judge_response(text: str) -> dict[str, Any]:
    """Parse one judge response into validated 1..7 integer scores."""
    raw = str(text or "").strip()
    if not raw:
        raise ValueError("empty judge response")
    fenced = re.search(r"```(?:json)?\s*(.*?)```", raw, re.S)
    candidate = fenced.group(1).strip() if fenced else raw
    if not candidate.startswith("{"):
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("judge response contains no JSON object")
        candidate = candidate[start:end + 1]
    data = json.loads(candidate)
    if not isinstance(data, dict):
        raise ValueError("judge response JSON is not an object")
    result: dict[str, Any] = {}
    for dim in DIMENSIONS:
        value = data.get(dim)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"judge score {dim!r} is not a number: {value!r}")
        score = float(value)
        if not score.is_integer() or not (1 <= int(score) <= 7):
            raise ValueError(f"judge score {dim!r} out of 1..7: {value!r}")
        result[dim] = int(score)
    reasoning = data.get("reasoning") or {}
    if not isinstance(reasoning, Mapping):
        reasoning = {}
    result["reasoning"] = {dim: str(reasoning.get(dim, ""))
                           for dim in DIMENSIONS}
    return result


def _client_for(config: Mapping[str, Any], *, model: str | None = None,
                config_path: str | Path | None = None):
    from p2s.agents.llm_client import LLMClient

    judge = config.get("judge") or {}
    chosen = model or str(judge.get("model") or "gpt-6-luna")
    return LLMClient(model=chosen, config_path=config_path)


def judge_scene(scene_input_dir: str | Path,
                prediction_rgb: str | Path | Mapping[str, Any],
                *, client: Any | None = None,
                model: str | None = None,
                judge_config_path: str | Path | None = None,
                views: Sequence[str] | None = None,
                repeats: int = 1,
                max_tokens: int = 1200,
                out_dir: str | Path | None = None) -> dict[str, Any]:
    """Query the MLLM judge for one scene; repeated responses are averaged."""
    config = load_judge_config(judge_config_path)
    prompt = judge_prompt(config)
    judge = config.get("judge") or {}
    long_edge = int(judge.get("resolution_long_edge_px", 640))
    built = build_judge_content(scene_input_dir, prediction_rgb,
                                views=views, max_long_edge=long_edge)
    result: dict[str, Any] = {
        "views": built["views"],
        "n_images": built["n_images"],
        "missing": built["missing"],
        "model": model or str(judge.get("model") or "gpt-6-luna"),
        "repeats": int(repeats),
        "judgments": [],
        "errors": [],
    }
    if built["missing"] or built["n_images"] != 2 * len(built["views"]) \
            or not built["views"]:
        result["errors"].append("missing prediction/GT view images")
        result["complete"] = result["layout"] = result["function"] = None
        return result
    client = client or _client_for(config, model=model,
                                   config_path=judge_config_path)
    messages = [{"role": "user", "content": built["content"]}]
    parsed: list[dict[str, Any]] = []
    for attempt in range(max(1, int(repeats))):
        try:
            turn = client.run_turn(messages, system=prompt,
                                   max_tokens=max_tokens, temperature=0.0)
            scores = parse_judge_response(turn.text)
            scores["model"] = getattr(turn, "model", result["model"])
            scores["usage"] = getattr(turn, "usage", {})
            parsed.append(scores)
            result["judgments"].append(scores)
        except Exception as exc:
            result["errors"].append(f"attempt {attempt + 1}: "
                                    f"{type(exc).__name__}: {exc}")
    for dim in DIMENSIONS:
        values = [item[dim] for item in parsed]
        result[dim] = float(sum(values) / len(values)) if values else None
    if out_dir is not None:
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "mllm_judge.json").write_text(
            json.dumps(result, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8")
    return result


def aggregate_mllm(scene_results: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    from p2s.metrics.aggregation import valid_equal_mean

    out: dict[str, Any] = {}
    for dim in DIMENSIONS:
        values = {name: item.get(dim) for name, item in scene_results.items()}
        summary = valid_equal_mean(list(values.values()))
        summary["per_scene"] = values
        out[dim] = summary
    return out
