from p2s.dsl import Program


p = Program("microwave")
p.link("body", material="metal").box(size=(0.40, 0.30, 0.25), center=(0, 0, 0.125))
p.link("door", material="glass").box(size=(0.30, 0.01, 0.21), center=(0.15, 0, 0))
p.joint("door_hinge", parent="body", child="door", type="revolute",
        axis=(0, 0, -1), origin=(-0.18, -0.156, 0.125), limits=(0.0, 1.5), q0=0.0)
p.link("button", material="plastic").box(size=(0.03, 0.02, 0.03), center=(0, 0, 0))
p.joint("button_slide", parent="body", child="button", type="prismatic",
        axis=(0, -1, 0), origin=(0.16, -0.16, 0.06), limits=(0.0, 0.003), q0=0.0)
p.build()
