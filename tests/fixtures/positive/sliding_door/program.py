from p2s.dsl import Program


p = Program("sliding_door")
p.link("frame", material="wood").box(size=(0.50, 0.05, 0.40), center=(0, 0, 0.20))
p.link("door", material="wood").box(size=(0.45, 0.02, 0.36), center=(0, 0, 0))
p.joint("door_slide", parent="frame", child="door", type="prismatic",
        axis=(1, 0, 0), origin=(0, -0.036, 0.20), limits=(0.0, 0.30), q0=0.0)
p.build()
