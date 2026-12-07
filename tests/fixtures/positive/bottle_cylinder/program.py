from p2s.dsl import Program

p = Program("bottle_cylinder")
R = p.param("R", 0.045, bounds=(0.035, 0.055))
H = p.param("H", 0.20, bounds=(0.15, 0.25))
neck_r = p.param("neck_r", 0.014)
neck_h = p.param("neck_h", 0.05)
body = p.link("body", material="plastic")
body.cylinder(radius=R, height=H, center=(0, 0, H / 2))
body.cylinder(radius=neck_r, height=neck_h, center=(0, 0, H + 0.026))
p.build()
