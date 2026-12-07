from p2s.dsl import Program

p = Program("bowl_revolve")
r_in = p.param("r_in", 0.020)
r_base = p.param("r_base", 0.080)
r_rim = p.param("r_rim", 0.100)
z_mid = p.param("z_mid", 0.060)
z_top = p.param("z_top", 0.100)
r_inner = p.param("r_inner", 0.090)
r_bottom = p.param("r_bottom", 0.070)
z_floor = p.param("z_floor", 0.010)
profile = [
    (r_in, 0.000), (r_base, 0.000), (r_rim, z_mid), (r_rim, z_top),
    (r_inner, z_top), (r_inner, z_mid), (r_bottom, z_floor), (r_in, z_floor),
]
p.link("body", material="ceramic").revolve(profile=profile, center=(0, 0, 0.001))
p.build()
