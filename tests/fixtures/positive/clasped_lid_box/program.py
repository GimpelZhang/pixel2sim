from p2s.dsl import Program


p = Program("clasped_lid_box")
W = p.param("W", 0.20)
D = p.param("D", 0.15)
H = p.param("H", 0.10)
t = p.param("t", 0.01)
p.link("body", material="wood").box(size=(W, D, H), center=(0, 0, H / 2))
p.link("lid", material="wood").box(size=(W + 0.01, D + 0.01, t), center=(0, -0.08, 0))
p.joint("lid_hinge", parent="body", child="lid", type="revolute",
        axis=(1, 0, 0), origin=(0, D / 2, H + t / 2 + 0.001), limits=(-1.4, 0.0), q0=0.0)
p.link("clasp", material="metal").box(size=(0.04, 0.02, 0.03), center=(0, 0, 0))
p.joint("clasp_slide", parent="lid", child="clasp", type="prismatic",
        axis=(0, -1, 0), origin=(0, -0.17, -0.02), limits=(0.0, 0.004), q0=0.0)
p.build()
