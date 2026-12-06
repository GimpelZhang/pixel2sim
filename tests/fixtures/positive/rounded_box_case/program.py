from p2s.dsl import Program

p = Program("rounded_box_case")
p.link("body", material="plastic").rounded_box(
    size=(0.20, 0.15, 0.10), radius=0.012, center=(0, 0, 0.05))
p.build()
