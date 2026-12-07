from p2s.dsl import Program

p = Program("rounded_box_case")
W = p.param("W", 0.20)
D = p.param("D", 0.15)
H = p.param("H", 0.10)
radius = p.param("radius", 0.012)
p.link("body", material="plastic").rounded_box(
    size=(W, D, H), radius=radius, center=(0, 0, H / 2))
p.build()
