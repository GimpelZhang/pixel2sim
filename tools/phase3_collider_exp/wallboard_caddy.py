"""caddy (wallboard body) — P4 collider experiment, source bath_movable_shower_caddy-4127b550a8--00002."""
from p2s.dsl import Program

p = Program("caddy_wallboard")
body = p.link("body", material="default")
body.box(size=(0.015, 0.23, 0.181), center=(-0.1625, 0, 0.0905))
body.box(size=(0.015, 0.23, 0.181), center=(0.1625, 0, 0.0905))
body.box(size=(0.31000000000000005, 0.015, 0.181), center=(0, 0.10750000000000001, 0.0905))
body.box(size=(0.31000000000000005, 0.015, 0.181), center=(0, -0.10750000000000001, 0.0905))
body.box(size=(0.31000000000000005, 0.2, 0.015), center=(0, 0, 0.1735))
body.box(size=(0.31000000000000005, 0.2, 0.015), center=(0, 0, 0.0075))

tray = p.link("tray", material="default")
tray.box(size=(0.31, 0.17, 0.088), center=(0.135, 0, 0))

p.joint("tray_slide", parent="body", child="tray", type="prismatic",
        axis=(0, -1, 0), origin=(0.0, -0.23, 0.027), limits=(0.0, 0.15), q0=0.0)
p.build()
