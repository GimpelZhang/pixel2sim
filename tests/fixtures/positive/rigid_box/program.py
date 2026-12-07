from p2s.dsl import Program

p = Program("rigid_box")
W = p.param("W", 0.20)
D = p.param("D", 0.15)
H = p.param("H", 0.12)
p.link("body", material="wood").box(size=(W, D, H), center=(0, 0, H / 2))
p.build()
