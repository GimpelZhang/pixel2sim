"""cabinet_bifold (wallboard body) — P4 collider experiment, source fur_bifold_storage_cabinet-bc38310f49--00002."""
from p2s.dsl import Program

p = Program("cabinet_bifold_wallboard")
body = p.link("body", material="default")
body.box(size=(0.02, 0.54, 0.86), center=(-0.69, 0, 0.43))
body.box(size=(0.02, 0.54, 0.86), center=(0.69, 0, 0.43))
body.box(size=(1.3599999999999999, 0.02, 0.86), center=(0, 0.26, 0.43))
body.box(size=(1.3599999999999999, 0.5, 0.02), center=(0, 0, 0.85))
body.box(size=(1.3599999999999999, 0.5, 0.02), center=(0, 0, 0.01))

door_left = p.link("door_left", material="default")
door_left.box(size=(0.65, 0.035, 0.66), center=(0.331, -0.019500000000000003, 0))

door_right = p.link("door_right", material="default")
door_right.box(size=(0.65, 0.035, 0.66), center=(-0.331, -0.019500000000000003, 0))

inner_drawer = p.link("inner_drawer", material="default")
inner_drawer.box(size=(0.62, 0.46, 0.15), center=(0, 0, 0))

p.joint("door_left_swing", parent="body", child="door_left", type="revolute",
        axis=(0, 0, 1), origin=(-0.7, -0.27, 0.43), limits=(-1.66, 0.0), q0=0.0)
p.joint("door_right_swing", parent="body", child="door_right", type="revolute",
        axis=(0, 0, 1), origin=(0.7, -0.27, 0.43), limits=(0.0, 1.66), q0=0.0)
p.joint("inner_drawer_fix", parent="body", child="inner_drawer", type="fixed",
        axis=(0, 0, 1), origin=(0.0, 0.02, 0.25))
p.build()
