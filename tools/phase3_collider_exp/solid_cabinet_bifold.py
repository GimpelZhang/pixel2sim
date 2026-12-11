"""cabinet_bifold (solid body) — P4 collider experiment, source fur_bifold_storage_cabinet-bc38310f49--00002."""
from p2s.dsl import Program

p = Program("cabinet_bifold_solid")
body = p.link("body", material="default")
body.solid("extrude", {
    "profile": [(-0.7, -0.27), (0.7, -0.27), (0.7, 0.27), (-0.7, 0.27)],
    "holes": [[(-0.6799999999999999, -0.25), (0.6799999999999999, -0.25),
              (0.6799999999999999, 0.25), (-0.6799999999999999, 0.25)]],
    "height": 0.86,
}, center=(0, 0, 0.43))

door_left = p.link("door_left", material="default")
door_left.box(size=(0.65, 0.035, 0.66), center=(0.331, -0.019500000000000003, 0))

door_right = p.link("door_right", material="default")
door_right.box(size=(0.65, 0.035, 0.66), center=(-0.331, -0.019500000000000003, 0))

p.joint("door_left_swing", parent="body", child="door_left", type="revolute",
        axis=(0, 0, 1), origin=(-0.7, -0.27, 0.43), limits=(0.0, 1.66), q0=0.0)
p.joint("door_right_swing", parent="body", child="door_right", type="revolute",
        axis=(0, 0, -1), origin=(0.7, -0.27, 0.43), limits=(0.0, 1.66), q0=0.0)
p.build()
