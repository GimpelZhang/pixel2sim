from p2s.dsl import Program


p = Program("laptop")
W = p.param("W", 0.30)
D = p.param("D", 0.20)
base_t = p.param("base_t", 0.02)
screen_t = p.param("screen_t", 0.01)
screen_h = p.param("screen_h", 0.20)
p.link("base", material="metal").box(size=(W, D, base_t), center=(0, 0, base_t / 2))
p.link("screen", material="metal").box(size=(W, screen_t, screen_h),
                                       center=(0, 0, screen_h / 2))
p.joint("lid_hinge", parent="base", child="screen", type="revolute",
        axis=(1, 0, 0), origin=(0, D / 2, base_t + 0.004),
        limits=(-1.6, 0.0), q0=-1.2)
p.physics_override({"joints": {"lid_hinge": {
    "damping": 0.5, "frictionloss": 0.05, "stiffness": 3.0, "springref": -1.2}}})
p.build()
