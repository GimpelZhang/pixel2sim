"""organizer (wallboard body) — P4 collider experiment, source fur_swivel_drawer_organizer-82a2c987bc--00001."""
from p2s.dsl import Program

p = Program("organizer_wallboard")
body = p.link("body", material="default")
body.box(size=(0.015, 0.226, 0.319), center=(-0.1905, 0, 0.1595))
body.box(size=(0.015, 0.226, 0.319), center=(0.1905, 0, 0.1595))
body.box(size=(0.366, 0.015, 0.319), center=(0, 0.10550000000000001, 0.1595))
body.box(size=(0.366, 0.015, 0.319), center=(0, -0.10550000000000001, 0.1595))
body.box(size=(0.366, 0.196, 0.015), center=(0, 0, 0.3115))
body.box(size=(0.366, 0.196, 0.015), center=(0, 0, 0.0075))

drawer_low = p.link("drawer_low", material="default")
drawer_low.box(size=(0.28, 0.15, 0.062), center=(0.14500000000000002, 0, 0))

drawer_mid = p.link("drawer_mid", material="default")
drawer_mid.box(size=(0.28, 0.15, 0.062), center=(0.14500000000000002, 0, 0))

p.joint("drawer_low_swivel", parent="body", child="drawer_low", type="revolute",
        axis=(0, 0, -1), origin=(-0.157, -0.043, 0.076), limits=(0.0, 2.6), q0=0.0)
p.joint("drawer_mid_swivel", parent="body", child="drawer_mid", type="revolute",
        axis=(0, 0, -1), origin=(-0.157, -0.043, 0.16), limits=(0.0, 2.6), q0=0.0)
p.build()
