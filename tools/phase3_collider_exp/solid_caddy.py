"""caddy (solid body) — P4 collider experiment, source bath_movable_shower_caddy-4127b550a8--00002."""
from p2s.dsl import Program

p = Program("caddy_solid")
body = p.link("body", material="default")
body.solid("extrude", {
    "profile": [(-0.17, -0.115), (0.17, -0.115), (0.17, 0.115), (-0.17, 0.115)],
    "holes": [[(-0.15500000000000003, -0.1), (0.15500000000000003, -0.1),
              (0.15500000000000003, 0.1), (-0.15500000000000003, 0.1)]],
    "height": 0.181,
}, center=(0, 0, 0.0905))

tray = p.link("tray", material="default")
tray.box(size=(0.3, 0.15, 0.08), center=(0, 0.10, 0.027))

p.joint("tray_slide", parent="body", child="tray", type="prismatic",
        axis=(0, -1, 0), origin=(0.0, -0.115, 0.03), limits=(0.0, 0.15), q0=0.0)
p.build()
