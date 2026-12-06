from p2s.dsl import Program


p = Program("perforated_extrude")
outer = [[-0.10, -0.10], [0.10, -0.10], [0.10, 0.10], [-0.10, 0.10]]
hole = [[-0.03, -0.03], [0.03, -0.03], [0.03, 0.03], [-0.03, 0.03]]
p.link("plate", material="metal").extrude(
    profile=outer, height=0.01, holes=[hole], center=(0, 0, 0.005))
p.build()
