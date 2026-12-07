from p2s.dsl import Program


p = Program("toolbox")
W = p.param("W", 0.40)
D = p.param("D", 0.25)
H = p.param("H", 0.20)
lid_t = p.param("lid_t", 0.02)
drawer_h = p.param("drawer_h", 0.10)
travel = p.param("travel", 0.10)
body = p.link("body", material="metal")
body.box(size=(W, D, H), center=(0, 0, H / 2))
body.box(size=(0.02, 0.40, 0.10), center=(0.163, -0.25, H / 2))
body.box(size=(0.02, 0.40, 0.10), center=(-0.163, -0.25, H / 2))
p.link("lid", material="metal").box(size=(W + 0.01, D + 0.01, lid_t),
                                    center=(0, -(D / 2 + 0.005), 0))
p.joint("lid_hinge", parent="body", child="lid", type="revolute",
        axis=(1, 0, 0), origin=(0, D / 2, H + lid_t / 2 + 0.002),
        limits=(-1.4, 0.0), q0=0.0)
p.link("handle", material="metal").box(size=(0.10, 0.02, 0.02), center=(0.05, 0, 0))
p.joint("handle_hinge", parent="lid", child="handle", type="revolute",
        axis=(0, 0, 1), origin=(0, 0, 0.02), limits=(-1.5, 1.5), q0=0.0)
p.link("drawer", material="metal").box(size=(0.30, 0.20, drawer_h),
                                       center=(0, -0.10, 0))
p.joint("drawer_slide", parent="body", child="drawer", type="prismatic",
        axis=(0, -1, 0), origin=(0, -D / 2, H / 2),
        limits=(0.0, travel), q0=0.0)
p.physics_override({"joints": {"drawer_slide": {"damping": 0.5, "frictionloss": 1.0}}})
p.build()
