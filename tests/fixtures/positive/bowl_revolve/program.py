from p2s.dsl import Program

profile = [
    (0.020, 0.000), (0.080, 0.000), (0.100, 0.060), (0.100, 0.100),
    (0.090, 0.100), (0.090, 0.060), (0.070, 0.010), (0.020, 0.010),
]
p = Program("bowl_revolve")
p.link("body", material="ceramic").revolve(profile=profile, center=(0, 0, 0.001))
p.build()
