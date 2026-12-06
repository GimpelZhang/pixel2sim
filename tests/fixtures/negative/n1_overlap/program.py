from p2s.dsl import Program


p = Program("n1_overlap")
p.link("frame", material="wood").box(size=(0.50, 0.06, 0.50), center=(0, 0, 0.25))
p.link("door", material="wood").box(size=(0.40, 0.02, 0.40), center=(0.2, 0, 0))
p.joint("hinge", parent="frame", child="door", type="revolute",
        axis=(0, 0, 1), origin=(-0.2, 0.03, 0.25), limits=(0.0, 1.5), q0=0.0)
p.build()
