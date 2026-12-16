"""Phase 5 P4: AOR per paper E.3.2 (sibling-part box IoU)."""

from __future__ import annotations

import numpy as np

from p2s.metrics.articulation import (aor_from_state_boxes,
                                      average_overlap_ratio, box_iou,
                                      sibling_pairs)


def test_sibling_pairs_groups_children_per_parent():
    parent_of = {"root": None, "door_a": "root", "door_b": "root",
                 "drawer": "root", "handle": "door_a"}
    pairs = sibling_pairs(parent_of)
    assert ("door_a", "door_b") in pairs
    assert ("door_a", "drawer") in pairs
    assert ("door_b", "drawer") in pairs
    # handle is the only child of door_a: no sibling pair with door_a.
    assert ("handle", "door_a") not in pairs
    assert len(pairs) == 3


def test_box_iou_known_overlap():
    box_a = [[0, 0, 0], [1, 1, 1]]
    box_b = [[0.5, 0, 0], [1.5, 1, 1]]
    # Intersection 0.5*1*1 = 0.5, union = 1 + 1 - 0.5 = 1.5
    assert abs(box_iou(box_a, box_b) - 0.5 / 1.5) < 1e-12
    disjoint = [[2, 2, 2], [3, 3, 3]]
    assert box_iou(box_a, disjoint) == 0.0
    assert box_iou(box_a, box_a) == 1.0


def test_aor_averages_sibling_pairs_over_states():
    parent_of = {"root": None, "a": "root", "b": "root", "c": "root"}
    # Pairs: (a,b), (a,c), (b,c). State 0: a/b overlap 1.0, a/c 0, b/c 0.
    # State 1: a/b 0, a/c 1.0, b/c 0. Mean over 3 pairs x 2 states = 2/6.
    state0 = {
        "a": [[0, 0, 0], [1, 1, 1]],
        "b": [[0, 0, 0], [1, 1, 1]],
        "c": [[5, 5, 5], [6, 6, 6]],
    }
    state1 = {
        "a": [[0, 0, 0], [1, 1, 1]],
        "b": [[5, 5, 5], [6, 6, 6]],
        "c": [[0, 0, 0], [1, 1, 1]],
    }
    result = average_overlap_ratio([state0, state1], parent_of)
    assert abs(result["aor"] - 2.0 / 6.0) < 1e-12
    assert result["pairs"] == [["a", "b"], ["a", "c"], ["b", "c"]]


def test_aor_no_sibling_pair_is_zero():
    parent_of = {"root": None, "body": "root", "door": "body"}
    state = {"root": [[0, 0, 0], [1, 1, 1]],
             "body": [[0, 0, 0], [1, 1, 1]],
             "door": [[0, 0, 0], [1, 1, 1]]}
    result = average_overlap_ratio([state], parent_of)
    assert result["aor"] == 0.0
    assert result["pairs"] == []
    assert aor_from_state_boxes([state], parent_of) == 0.0


def test_aor_is_four_decimal_box_overlap_not_rotation():
    parent_of = {"root": None, "left": "root", "right": "root"}
    state = {"left": np.array([[0, 0, 0], [1, 1, 1]]),
             "right": np.array([[0, 0, 0], [1, 1, 1]])}
    value = aor_from_state_boxes([state], parent_of)
    assert value == 1.0
    assert 0.0 <= value <= 1.0
