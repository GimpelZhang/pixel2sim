from p2s.dsl import Program


p = Program("microwave")
W = p.param("W", 0.40)
D = p.param("D", 0.30)
H = p.param("H", 0.25)
door_t = p.param("door_t", 0.01)
p.link("body", material="metal").box(size=(W, D, H), center=(0, 0, H / 2))
p.link("door", material="glass").box(size=(W - 0.10, door_t, H - 0.04),
                                     center=(W / 2 - 0.05, 0, 0))
p.joint("door_hinge", parent="body", child="door", type="revolute",
        axis=(0, 0, -1), origin=(-W / 2 + 0.02, -D / 2 - 0.006, H / 2),
        limits=(0.0, 1.5), q0=0.0)
p.link("button", material="plastic").box(size=(0.03, 0.02, 0.03), center=(0, 0, 0))
p.joint("button_slide", parent="body", child="button", type="prismatic",
        axis=(0, -1, 0), origin=(0.16, -0.16, 0.06), limits=(0.0, 0.003), q0=0.0)
p.build()
