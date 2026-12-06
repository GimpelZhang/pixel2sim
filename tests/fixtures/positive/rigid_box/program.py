from p2s.dsl import Program

W, D, H = 0.20, 0.15, 0.12
p = Program("rigid_box")
p.link("body", material="wood").box(size=(W, D, H), center=(0, 0, H / 2))
p.param("W", W)
p.build()
