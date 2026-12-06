from p2s.dsl import Program


p = Program("hinged_lid_box")
p.link("body", material="wood").box(size=(0.20, 0.15, 0.10), center=(0, 0, 0.05))
p.link("lid", material="wood").box(size=(0.21, 0.16, 0.01), center=(0, -0.08, 0))
p.joint("lid_hinge", parent="body", child="lid", type="revolute",
        axis=(1, 0, 0), origin=(0, 0.075, 0.106), limits=(-1.4, 0.0), q0=0.0)
p.build()
