from p2s.dsl import Program

R, H = 0.045, 0.20
p = Program("bottle_cylinder")
body = p.link("body", material="plastic")
body.cylinder(radius=R, height=H, center=(0, 0, H / 2))
body.cylinder(radius=0.014, height=0.05, center=(0, 0, H + 0.026))
p.build()
