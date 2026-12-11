"""safe (solid body) — P4 collider experiment, source safety_compact_security_safe-05e3dffd1c--00001."""
from p2s.dsl import Program

p = Program("safe_solid")
body = p.link("body", material="default")
body.solid("extrude", {
    "profile": [(-0.2500, -0.2200), (-0.2300, -0.2200), (-0.2300, 0.2000), (0.2300, 0.2000), (0.2300, -0.2200), (0.2500, -0.2200), (0.2500, 0.2200), (-0.2500, 0.2200)],
    "height": 0.358,
}, center=(0, 0, 0.179))

door = p.link("door", material="default")
door.box(size=(0.45, 0.035, 0.32), center=(-0.231, -0.019500000000000003, 0))

shelf = p.link("shelf", material="default")
shelf.box(size=(0.44, 0.37, 0.03), center=(0, 0, 0))

p.joint("door_swing", parent="body", child="door", type="revolute",
        axis=(0, 0, 1), origin=(0.25, -0.22, 0.183), limits=(0.0, 1.57), q0=0.0)
p.joint("shelf_fix", parent="body", child="shelf", type="fixed",
        axis=(0, 0, 1), origin=(0.0, 0.0, 0.12))
p.build()
