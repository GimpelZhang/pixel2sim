from p2s.dsl import Program


p = Program("sliding_door")
W = p.param("W", 0.50)
D = p.param("D", 0.05)
H = p.param("H", 0.40)
door_t = p.param("door_t", 0.02)
p.link("frame", material="wood").box(size=(W, D, H), center=(0, 0, H / 2))
p.link("door", material="wood").box(size=(W - 0.05, door_t, H - 0.04),
                                    center=(0, 0, 0))
p.joint("door_slide", parent="frame", child="door", type="prismatic",
        axis=(1, 0, 0), origin=(0, -D / 2 - 0.011, H / 2),
        limits=(0.0, 0.30), q0=0.0)
p.build()
