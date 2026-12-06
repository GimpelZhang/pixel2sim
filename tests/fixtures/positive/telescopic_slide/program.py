from p2s.dsl import Program


p = Program("telescopic_slide")
p.link("base", material="metal").box(size=(0.10, 0.35, 0.10), center=(0, 0, 0.10))
rail1 = p.link("rail1", material="metal")
rail1.box(size=(0.03, 0.28, 0.03), center=(0, 0, 0))
p.joint("slide1", parent="base", child="rail1", type="prismatic",
        axis=(0, -1, 0), origin=(0.066, 0, 0.10), limits=(0.0, 0.10), q0=0.0)
rail2 = p.link("rail2", material="metal")
rail2.box(size=(0.02, 0.22, 0.02), center=(0, 0, 0))
p.joint("slide2", parent="rail1", child="rail2", type="prismatic",
        axis=(0, -1, 0), origin=(0.0285, 0, 0), limits=(0.0, 0.10), q0=0.0)
p.build()
