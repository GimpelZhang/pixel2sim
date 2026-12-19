"""Phase 4 P8: accepted hybrid geometry helpers (pure functions)."""

from __future__ import annotations

import math

import pytest

from p2s.dsl.helpers import (HELPER_NAMES, arc_points, bevel_margin,
                             center_z, centered_below, centered_clearance,
                             centered_offset, double_bevel_inset,
                             inner_from_wall, inset_dim, inset_panel,
                             offset_value, place_above, ratio_dim,
                             row_offsets, row_step_half, scaled_dim,
                             stack_top, standing_cylinder)


def test_helper_names_are_the_accepted_set():
    assert set(HELPER_NAMES) == {
        "arc_points", "bevel_margin", "center_z", "centered_below",
        "centered_clearance", "centered_offset", "double_bevel_inset",
        "inner_from_wall", "inset_dim", "inset_panel", "offset_value",
        "place_above", "ratio_dim", "row_offsets", "row_step_half",
        "scaled_dim", "stack_top", "standing_cylinder"}


def test_derived_dimension_helpers():
    assert stack_top(0.3, 0.2) == pytest.approx(0.5)
    assert inset_dim(0.52, 0.04) == pytest.approx(0.48)
    assert inset_dim(0.01, 0.04) == 0.0
    assert center_z(0.4) == pytest.approx(0.2)
    assert center_z(0.4, base=1.0, offset=0.009) == pytest.approx(1.191)
    assert ratio_dim(0.5, 0.78) == pytest.approx(0.39)
    assert inner_from_wall(0.2, 0.012) == pytest.approx(0.188)
    assert centered_below(0.212, 0.048) == pytest.approx(0.188)
    assert centered_below(0.5, 0.25, divisor=4.0) == pytest.approx(0.4375)
    assert place_above(0.3, 0.2) == pytest.approx(0.5)
    assert scaled_dim(0.5, 0.78) == pytest.approx(0.39)
    assert inset_panel(0.52, 0.04) == pytest.approx(0.48)
    assert offset_value(0.3, 0.012) == pytest.approx(0.312)
    assert centered_clearance(0.4, 2.0, 0.01) == pytest.approx(0.19)


def test_structural_semantic_helpers_phase7():
    assert bevel_margin(1.2, 0.05) == pytest.approx(1.15)
    assert row_step_half(0.1, 0.4) == pytest.approx(0.3)
    assert row_step_half(0.1, 0.4, divisor=4.0) == pytest.approx(0.2)
    assert centered_offset(1.2, 2.0, 0.02) == pytest.approx(0.62)
    assert double_bevel_inset(1.0, 2.0, 0.1, 0.015) == pytest.approx(0.785)


def test_standing_cylinder_kwargs_fit_cylinder_api():
    kwargs = standing_cylinder(0.04, 0.15, at_z=0.9)
    assert kwargs == {"radius": 0.04, "height": 0.15,
                      "center": (0.0, 0.0, 0.975)}


def test_arc_points_endpoints_and_plane():
    points = arc_points(1.0, 0.0, 90.0, 3)
    assert points[0] == pytest.approx((1.0, 0.0, 0.0))
    assert points[-1] == pytest.approx((0.0, 1.0, 0.0))
    assert points[1] == pytest.approx((math.cos(math.pi / 4),
                                       math.sin(math.pi / 4), 0.0))
    xz = arc_points(2.0, 0.0, 180.0, 2, center=(1.0, 2.0, 3.0),
                    plane="xz")
    assert xz[0] == pytest.approx((3.0, 2.0, 3.0))
    assert xz[1] == pytest.approx((-1.0, 2.0, 3.0))


def test_row_offsets_facing():
    row = row_offsets(3, 0.25, origin=(1.0, 2.0, 0.5), facing_deg=90.0)
    assert row[0] == pytest.approx((1.0, 2.0, 0.5))
    assert row[1] == pytest.approx((1.25, 2.0, 0.5))
    assert row[2] == pytest.approx((1.5, 2.0, 0.5))


def test_program_helpers_detects_helper_usage(tmp_path):
    from p2s.mcp_server.tools_common import program_helpers

    object_dir = tmp_path / "obj"
    object_dir.mkdir()
    (object_dir / "program.py").write_text(
        "from p2s.dsl import Program\n"
        "from p2s.dsl.helpers import center_z, standing_cylinder\n"
        "p = Program('x')\n"
        "p.link('b').box(size=(0.1, 0.1, 0.1), center=(0, 0, center_z(0.1)))\n"
        "p.link('c').cylinder(**standing_cylinder(0.01, 0.05))\n"
        "p.build()\n", encoding="utf-8")
    assert program_helpers(object_dir) == ("center_z", "standing_cylinder")
