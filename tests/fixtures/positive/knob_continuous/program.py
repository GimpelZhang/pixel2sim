from p2s.dsl import Program


p = Program("knob_continuous")
p.link("panel", material="plastic").box(size=(0.20, 0.10, 0.20), center=(0, 0, 0.10))
knob = p.link("knob", material="metal")
knob.cylinder(radius=0.020, height=0.030, center=(0, -0.015, 0), rpy=(1.5707963267948966, 0, 0))
p.joint("knob_spin", parent="panel", child="knob", type="continuous",
        axis=(0, 1, 0), origin=(0, -0.050, 0.10), limits=None, q0=0.0)
p.build()
