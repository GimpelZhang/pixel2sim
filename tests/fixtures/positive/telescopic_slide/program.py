from p2s.dsl import Program


p = Program("telescopic_slide")
base_w = p.param("base_w", 0.10)
base_l = p.param("base_l", 0.35)
base_h = p.param("base_h", 0.10)
rail1_w = p.param("rail1_w", 0.03)
rail1_l = p.param("rail1_l", 0.28)
rail1_h = p.param("rail1_h", 0.03)
rail2_w = p.param("rail2_w", 0.02)
rail2_l = p.param("rail2_l", 0.22)
rail2_h = p.param("rail2_h", 0.02)
travel = p.param("travel", 0.10)
p.link("base", material="metal").box(size=(base_w, base_l, base_h),
                                     center=(0, 0, base_h / 2 + 0.05))
rail1 = p.link("rail1", material="metal")
rail1.box(size=(rail1_w, rail1_l, rail1_h), center=(0, 0, 0))
p.joint("slide1", parent="base", child="rail1", type="prismatic",
        axis=(0, -1, 0), origin=(base_w / 2 + rail1_w / 2 + 0.001, 0,
                                 base_h / 2 + 0.05),
        limits=(0.0, travel), q0=0.0)
rail2 = p.link("rail2", material="metal")
rail2.box(size=(rail2_w, rail2_l, rail2_h), center=(0, 0, 0))
p.joint("slide2", parent="rail1", child="rail2", type="prismatic",
        axis=(0, -1, 0), origin=(rail1_w / 2 + rail2_w / 2 + 0.0035, 0, 0),
        limits=(0.0, travel), q0=0.0)
p.build()
