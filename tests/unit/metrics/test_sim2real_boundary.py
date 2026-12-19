"""Phase 7 P6: sim-to-real boundary gate logic and negative rejection."""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _load_tool():
    path = ROOT / "tools" / "phase7" / "sim2real_boundary_eval.py"
    spec = importlib.util.spec_from_file_location("boundary_eval", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _scene(scale=0.02, rel_diff=0.10, hist=0.8, delta_e=5.0,
           dino=0.5, siglip=0.5, genuine=True):
    return {
        "scene_id": "s",
        "errors": [] if genuine else ["replay geometry"],
        "genuine_delivery": {"genuine": genuine},
        "scale": {"value": scale},
        "lighting": {"value": rel_diff, "hist_intersection": hist},
        "material": {"delta_e_median": delta_e, "dino_similarity": dino},
        "domain": {"dinov3_cosine_distance": dino,
                   "siglip2_cosine_distance": siglip},
    }


def test_gate_passes_healthy_scene():
    tool = _load_tool()
    dims = tool.evaluate_dimensions([_scene()], sim_reference_similarity=0.5)
    assert all(item["passed"] for item in dims.values())
    assert dims["scale"]["threshold"] == 0.05


def test_gate_rejects_degraded_inputs_negative_test():
    tool = _load_tool()
    degraded = _scene(scale=0.20, rel_diff=0.90, hist=0.1, delta_e=30.0,
                      dino=0.95, siglip=0.95)
    dims = tool.evaluate_dimensions([degraded], sim_reference_similarity=0.5)
    assert all(item["passed"] is False for item in dims.values())
    assert all(item["computable"] for item in dims.values())


def test_replay_geometry_is_not_computable_and_never_passed():
    tool = _load_tool()
    dims = tool.evaluate_dimensions([_scene(genuine=False)],
                                    sim_reference_similarity=0.5)
    for name in ("scale", "lighting", "material", "domain"):
        assert dims[name]["passed"] is False
        assert dims[name]["computable"] is False


def test_delivery_genuine_check(tmp_path: Path):
    tool = _load_tool()
    run = tmp_path / "run"
    (run / "objects" / "box_0").mkdir(parents=True)
    (run / "objects" / "box_0" / "object.xml").write_text("<mujoco/>",
                                                         encoding="utf-8")
    assert tool._delivery_is_genuine(run)["genuine"] is False
    (run / "objects" / "box_0" / "program.py").write_text("x = 1\n",
                                                         encoding="utf-8")
    assert tool._delivery_is_genuine(run)["genuine"] is True
