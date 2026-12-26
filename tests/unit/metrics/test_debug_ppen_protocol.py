"""Debug fix: P-Pen protocol states are rest + signed excursion, clamped."""

from __future__ import annotations

import pytest


def test_protocol_joint_value_is_relative_to_rest_and_clamped():
    from p2s.metrics.ppen_paper import protocol_joint_value
    slide = {"type": "slide", "low": 0.0, "high": 0.5, "rest": 0.1}
    vals = [protocol_joint_value(slide, f) for f in (-1.0, -0.5, 0.0, 0.5, 1.0)]
    assert vals == pytest.approx([0.0, 0.05, 0.1, 0.15, 0.2])
    hinge = {"type": "hinge", "low": -3.141592653589793, "high": 3.141592653589793, "rest": 0.0}
    assert protocol_joint_value(hinge, 1.0) == pytest.approx(1.5707963267948966)
    assert protocol_joint_value(hinge, -1.0) == pytest.approx(-1.5707963267948966)
    # clamp to declared range
    narrow = {"type": "slide", "low": -0.05, "high": 0.05, "rest": 0.0}
    assert protocol_joint_value(narrow, 1.0) == pytest.approx(0.05)
    assert protocol_joint_value(narrow, -1.0) == pytest.approx(-0.05)
