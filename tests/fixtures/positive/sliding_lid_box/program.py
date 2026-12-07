from p2s.dsl import Program


p = Program("sliding_lid_box")
W = p.param("W", 0.20)
D = p.param("D", 0.15)
H = p.param("H", 0.10)
lid_t = p.param("lid_t", 0.012)
p.link("body", material="wood").box(size=(W, D, H), center=(0, 0, H / 2))
p.link("lid", material="wood").box(size=(W + 0.01, D + 0.01, lid_t), center=(0, 0, 0))
p.joint("lid_slide", parent="body", child="lid", type="prismatic",
        axis=(1, 0, 0), origin=(0, 0, H + lid_t / 2 + 0.0005),
        limits=(0.0, 0.08), q0=0.0)
p.build()
