"""AssetSpec / Program tests (T3)."""

from __future__ import annotations

import math

import pytest

from p2s.dsl import AssetSpec, Program, SpecError


def drawer_program() -> AssetSpec:
    W, D, H = 0.40, 0.35, 0.60
    p = Program("drawer_cabinet")
    p.param("W", W, source="measured", note="cabinet width")
    p.material("wood", base_color=[0.6, 0.45, 0.3, 1.0])
    body = p.link("body", material="wood")
    body.box(size=(W, D, H), center=(0, 0, H / 2))
    drawer = p.link("drawer", material="wood")
    drawer.box(size=(W - 0.02, D - 0.03, 0.15), center=(0, -0.02, 0.42))
    p.joint("drawer_slide", parent="body", child="drawer", type="prismatic",
            axis=(0, -1, 0), origin=(0, 0, 0.42), limits=(0.0, 0.25), q0=0.0)
    p.scene(floor_tilt_deg=0.0)
    return p.build()


def test_serialization_roundtrip() -> None:
    spec = drawer_program()
    data = spec.to_dict()
    again = AssetSpec.from_dict(data).to_dict()
    assert again == data
    assert again["links"][1]["parent_joint"] == "drawer_slide"


def test_four_joint_types_and_q0() -> None:
    p = Program("joints")
    p.link("root").box(size=(0.1, 0.1, 0.1))
    for name, jtype in (("a", "fixed"), ("b", "revolute"), ("c", "continuous"),
                        ("d", "prismatic")):
        p.link(name).box(size=(0.05, 0.05, 0.05))
    p.joint("j_fixed", parent="root", child="a", type="fixed")
    p.joint("j_rev", parent="root", child="b", type="revolute",
            axis=(0, 0, 1), limits=(-0.5, 1.5), q0=0.3)
    p.joint("j_cont", parent="root", child="c", type="continuous",
            axis=(1, 0, 0), q0=0.0, limits=None)
    p.joint("j_pris", parent="root", child="d", type="prismatic",
            axis=(0, -1, 0), limits=(0.0, 0.2), q0=0.05)
    spec = p.build()

    types = {j.name: j.type for j in spec.joints}
    assert types == {"j_fixed": "fixed", "j_rev": "revolute",
                     "j_cont": "continuous", "j_pris": "prismatic"}
    rev = spec.joint_by_name("j_rev")
    assert rev.q0 == pytest.approx(0.3)
    assert rev.limits == (-0.5, 1.5)
    cont = spec.joint_by_name("j_cont")
    assert cont.limits is None
    assert cont.absolute_limits() == (-math.pi, math.pi)

    # q0 survives a JSON round trip.
    again = AssetSpec.from_dict(spec.to_dict())
    assert again.joint_by_name("j_rev").q0 == pytest.approx(0.3)


def test_mimic_and_contact_exempt() -> None:
    p = Program("mimic")
    p.link("body").box(size=(0.2, 0.2, 0.2))
    p.link("door_l").box(size=(0.1, 0.01, 0.2))
    p.link("door_r").box(size=(0.1, 0.01, 0.2))
    p.joint("hinge_l", parent="body", child="door_l", type="revolute",
            axis=(0, 0, 1), limits=(0.0, 1.5), origin=(-0.05, 0, 0))
    p.joint("hinge_r", parent="body", child="door_r", type="revolute",
            axis=(0, 0, 1), limits=(0.0, 1.5), origin=(0.05, 0, 0),
            mimic_joint="hinge_l", mimic_multiplier=-1.0,
            contact_exempt=[{"link": "body", "reason": "hinge knuckle overlap"}])
    spec = p.build()
    assert spec.joint_by_name("hinge_r").mimic.joint == "hinge_l"
    assert spec.joint_by_name("hinge_r").mimic.multiplier == -1.0
    data = spec.to_dict()
    assert data["joints"][1]["mimic"] == {"joint": "hinge_l",
                                          "multiplier": -1.0, "offset": 0.0}
    assert data["joints"][1]["contact_exempt"][0]["reason"].startswith("hinge")


def test_primitives_registry_validation() -> None:
    p = Program("prims")
    link = p.link("l")
    link.box(size=(0.1, 0.1, 0.1))
    link.rounded_box(size=(0.1, 0.1, 0.1), radius=0.01)
    link.cylinder(radius=0.02, height=0.1)
    link.sphere(radius=0.02)
    link.extrude(profile=[[0, 0], [0.1, 0], [0.1, 0.1], [0, 0.1]], height=0.02,
                 holes=[[[0.03, 0.03], [0.07, 0.03], [0.07, 0.07], [0.03, 0.07]]])
    link.revolve(profile=[[0.0, 0.0], [0.05, 0.0], [0.05, 0.02], [0.0, 0.02]])
    link.loft(profiles=[[[0, 0], [0.1, 0], [0.1, 0.1], [0, 0.1]],
                        [[0, 0], [0.05, 0], [0.05, 0.05], [0, 0.05]]])
    link.tube(path=[[0, 0, 0], [0, 0, 0.1], [0.1, 0, 0.1]], radius=0.005)
    link.mesh_file("parts/x.obj")
    spec = p.build()
    assert len(spec.link_by_name("l").solids) == 9


@pytest.mark.parametrize("bad", [
    {"primitive": "torus", "params": {}},
    {"primitive": "cylinder", "params": {"radius": -0.1, "height": 0.1}},
    {"primitive": "box", "params": {"size": [0.1, 0.1]}},
    {"primitive": "mesh_file", "params": {}},
])
def test_invalid_solids_raise(bad) -> None:
    p = Program("bad")
    p.link("l").solid(bad["primitive"], bad["params"])
    with pytest.raises(SpecError):
        p.build()


def test_invalid_joint_configurations() -> None:
    p = Program("bad_joints")
    p.link("a").box(size=(0.1, 0.1, 0.1))
    p.link("b").box(size=(0.1, 0.1, 0.1))
    p.joint("j", parent="a", child="b", type="revolute", axis=(0, 0, 1))
    with pytest.raises(SpecError):
        p.build()  # revolute without limits

    p2 = Program("bad_q0")
    p2.link("a").box(size=(0.1, 0.1, 0.1))
    p2.link("b").box(size=(0.1, 0.1, 0.1))
    p2.joint("j", parent="a", child="b", type="revolute", axis=(0, 0, 1),
             limits=(0.0, 1.0), q0=2.0)
    with pytest.raises(SpecError):
        p2.build()

    p3 = Program("two_parents")
    p3.link("a").box(size=(0.1, 0.1, 0.1))
    p3.link("b").box(size=(0.1, 0.1, 0.1))
    p3.link("c").box(size=(0.1, 0.1, 0.1))
    p3.joint("j1", parent="a", child="c", type="fixed")
    p3.joint("j2", parent="b", child="c", type="fixed")
    with pytest.raises(SpecError):
        p3.build()

    p4 = Program("bad_mimic")
    p4.link("a").box(size=(0.1, 0.1, 0.1))
    p4.link("b").box(size=(0.1, 0.1, 0.1))
    p4.joint("j", parent="a", child="b", type="fixed",
             mimic_joint="missing")
    with pytest.raises(SpecError):
        p4.build()


def test_duplicate_link_name_rejected() -> None:
    p = Program("dup")
    p.link("a").box(size=(0.1, 0.1, 0.1))
    with pytest.raises(ValueError):
        p.link("a")
