from p2s.dsl import Program


p = Program("n4_open_mesh")
link = p.link("body", material="metal")
link.box(size=(0.20, 0.20, 0.02), center=(0, 0, 0.01))
link.mesh_file("sheet.obj", center=(0, 0, 0.021))
p.build()
