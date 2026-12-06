from p2s.dsl import Program


p = Program("sliding_lid_box")
p.link("body", material="wood").box(size=(0.20, 0.15, 0.10), center=(0, 0, 0.05))
p.link("lid", material="wood").box(size=(0.21, 0.16, 0.012), center=(0, 0, 0))
p.joint("lid_slide", parent="body", child="lid", type="prismatic",
        axis=(1, 0, 0), origin=(0, 0, 0.1065), limits=(0.0, 0.08), q0=0.0)
p.build()
