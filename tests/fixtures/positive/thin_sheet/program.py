from p2s.dsl import Program


p = Program("thin_sheet")
W = p.param("W", 0.20)
H = p.param("H", 0.20)
T = p.param("T", 0.02)
link = p.link("body", material="metal")
link.box(size=(W, H, T), center=(0, 0, T / 2))
link.mesh_file("sheet.obj", center=(0, 0, T + 0.001))
p.build()
