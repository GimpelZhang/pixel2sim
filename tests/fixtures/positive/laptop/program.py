from p2s.dsl import Program


p = Program("laptop")
p.link("base", material="metal").box(size=(0.30, 0.20, 0.02), center=(0, 0, 0.01))
p.link("screen", material="metal").box(size=(0.30, 0.01, 0.20), center=(0, 0.0, 0.10))
p.joint("lid_hinge", parent="base", child="screen", type="revolute",
        axis=(1, 0, 0), origin=(0, 0.10, 0.024), limits=(-1.6, 0.0), q0=-1.2)
p.physics_override({"joints": {"lid_hinge": {
    "damping": 0.5, "frictionloss": 0.05, "stiffness": 3.0, "springref": -1.2}}})
p.build()
