from p2s.dsl import Program


p = Program("piston")
guide_w = p.param("guide_w", 0.02)
guide_l = p.param("guide_l", 0.30)
guide_h = p.param("guide_h", 0.08)
guide_x = p.param("guide_x", 0.03)
z0 = p.param("z0", 0.10)
rod_w = p.param("rod_w", 0.04)
rod_l = p.param("rod_l", 0.35)
rod_h = p.param("rod_h", 0.05)
travel = p.param("travel", 0.10)
guide = p.link("body", material="metal")
guide.box(size=(guide_w, guide_l, guide_h), center=(-guide_x, 0, z0))
guide.box(size=(guide_w, guide_l, guide_h), center=(guide_x, 0, z0))
rod = p.link("rod", material="metal")
rod.box(size=(rod_w, rod_l, rod_h), center=(0, 0, 0))
p.joint("rod_slide", parent="body", child="rod", type="prismatic",
        axis=(0, -1, 0), origin=(0, 0, z0), limits=(0.0, travel), q0=0.0)
p.build()
