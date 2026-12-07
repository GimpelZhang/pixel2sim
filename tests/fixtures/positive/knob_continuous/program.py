from p2s.dsl import Program


p = Program("knob_continuous")
W = p.param("W", 0.20)
D = p.param("D", 0.10)
H = p.param("H", 0.20)
knob_r = p.param("knob_r", 0.020)
knob_h = p.param("knob_h", 0.030)
p.link("panel", material="plastic").box(size=(W, D, H), center=(0, 0, H / 2))
knob = p.link("knob", material="metal")
knob.cylinder(radius=knob_r, height=knob_h, center=(0, -0.015, 0), rpy=(1.5707963267948966, 0, 0))
p.joint("knob_spin", parent="panel", child="knob", type="continuous",
        axis=(0, 1, 0), origin=(0, -0.050, H / 2), limits=None, q0=0.0)
p.build()
