from p2s.dsl import Program


p = Program("toolbox")
body = p.link("body", material="metal")
body.box(size=(0.40, 0.25, 0.20), center=(0, 0, 0.10))
body.box(size=(0.02, 0.40, 0.10), center=(0.163, -0.25, 0.10))
body.box(size=(0.02, 0.40, 0.10), center=(-0.163, -0.25, 0.10))
p.link("lid", material="metal").box(size=(0.41, 0.26, 0.02), center=(0, -0.13, 0))
p.joint("lid_hinge", parent="body", child="lid", type="revolute",
        axis=(1, 0, 0), origin=(0, 0.125, 0.212), limits=(-1.4, 0.0), q0=0.0)
p.link("handle", material="metal").box(size=(0.10, 0.02, 0.02), center=(0.05, 0, 0))
p.joint("handle_hinge", parent="lid", child="handle", type="revolute",
        axis=(0, 0, 1), origin=(0, 0, 0.02), limits=(-1.5, 1.5), q0=0.0)
p.link("drawer", material="metal").box(size=(0.30, 0.20, 0.10), center=(0, -0.10, 0))
p.joint("drawer_slide", parent="body", child="drawer", type="prismatic",
        axis=(0, -1, 0), origin=(0, -0.125, 0.10), limits=(0.0, 0.10), q0=0.0)
p.physics_override({"joints": {"drawer_slide": {"damping": 0.5, "frictionloss": 1.0}}})
p.build()
