from p2s.dsl import Program


def add_shell(p, name="cabinet", W=0.40, D=0.35, H=0.50, t=0.02):
    link = p.link(name, material="wood")
    link.box(size=(t, D, H), center=(-W / 2 + t / 2, 0, H / 2))
    link.box(size=(t, D, H), center=(W / 2 - t / 2, 0, H / 2))
    # Every board is offset by ~1 mm from its neighbours so that joining the
    # solids never creates coincident vertices/faces (E.7 non-manifold).
    link.box(size=(W - 2 * t - 0.002, t - 0.002, H - 0.004),
             center=(0, D / 2 - t / 2, H / 2))
    link.box(size=(W + 0.001, D + 0.001, t - 0.002),
             center=(0, 0, H - t / 2))
    link.box(size=(W + 0.001, D + 0.001, t - 0.002),
             center=(0, 0, t / 2))
    return link

def add_drawer(p, name, index_z, W=0.40, t=0.02, depth=0.29, height=0.14, travel=0.20):
    link = p.link(name, material="wood")
    link.box(size=(W - 2 * t - 0.004, depth, height), center=(0, -0.02, 0))
    p.joint(name + "_slide", parent="cabinet", child=name, type="prismatic",
            axis=(0, -1, 0), origin=(0, 0, index_z), limits=(0.0, travel), q0=0.0)
    return link

def add_door(p, name, W=0.40, D=0.35, H=0.50, t=0.02, left=True, hinge_x=None):
    w = (W - 2 * t) / 2 - 0.003
    link = p.link(name, material="wood")
    link.box(size=(w, t, H - 2 * t - 0.004),
             center=(w / 2 if left else -w / 2, 0, 0))
    x = hinge_x if hinge_x is not None else ((-W / 2 + t - 0.001) if left
                                             else (W / 2 - t + 0.001))
    axis = (0, 0, -1) if left else (0, 0, 1)
    p.joint(name + "_hinge", parent="cabinet", child=name, type="revolute",
            axis=axis, origin=(x, -D / 2 - t / 2 - 0.001, H / 2),
            limits=(0.0, 1.5), q0=0.0)
    return link

p = Program("double_door_cabinet")
W = p.param("W", 0.40)
D = p.param("D", 0.35)
H = p.param("H", 0.50)
t = p.param("t", 0.02)
add_shell(p, W=W, D=D, H=H, t=t)
w = (W - 2 * t) / 2 - 0.003
left = p.link("door_l", material="wood")
left.box(size=(w, t, H - 2 * t - 0.004), center=(w / 2, 0, 0))
p.joint("hinge_l", parent="cabinet", child="door_l", type="revolute",
        axis=(0, 0, -1), origin=(-W / 2 + t - 0.001, -D / 2 - t / 2 - 0.001, H / 2),
        limits=(0.0, 1.5), q0=0.0)
right = p.link("door_r", material="wood")
right.box(size=(w, t, H - 2 * t - 0.004), center=(-w / 2, 0, 0))
p.joint("hinge_r", parent="cabinet", child="door_r", type="revolute",
        axis=(0, 0, 1), origin=(W / 2 - t + 0.001, -D / 2 - t / 2 - 0.001, H / 2),
        limits=(0.0, 1.5), q0=0.0,
        mimic_joint="hinge_l", mimic_multiplier=1.0)
p.build()
