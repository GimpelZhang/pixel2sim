from p2s.dsl import Program


p = Program("perforated_extrude")
half = p.param("half", 0.10)
hole_half = p.param("hole_half", 0.03)
thickness = p.param("thickness", 0.01)
outer = [[-half, -half], [half, -half], [half, half], [-half, half]]
hole = [[-hole_half, -hole_half], [hole_half, -hole_half],
        [hole_half, hole_half], [-hole_half, hole_half]]
p.link("plate", material="metal").extrude(
    profile=outer, height=thickness, holes=[hole], center=(0, 0, thickness / 2))
p.build()
