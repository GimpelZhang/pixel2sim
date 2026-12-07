# Designer review probe: a moving link ("arm") carries a fixed follower ("pad").
# "pad" hits "post" at about 32 deg of "arm_turn" (range 0..90 deg); the arm itself never does.
import math
from p2s.dsl import Program

p = Program("arm_pad")
p.link("base", material="plastic").box(size=(0.30, 0.30, 0.02), center=(0, 0, 0.01))
p.link("arm", material="plastic").box(size=(0.12, 0.02, 0.02), center=(0.06, 0, 0.03))
p.joint("arm_turn", parent="base", child="arm", type="revolute", axis=(0, 0, 1),
        origin=(0, 0, 0.03), limits=(0.0, math.radians(90)), q0=0.0)
p.link("pad", material="plastic").box(size=(0.03, 0.03, 0.02), center=(0.1334, 0.03, 0.03))
p.joint("pad_fix", parent="arm", child="pad", type="fixed", origin=(0, 0, 0))
p.link("post", material="plastic").box(size=(0.03, 0.03, 0.10), center=(0.115, 0.105, 0.07))
p.joint("post_fix", parent="base", child="post", type="fixed", origin=(0, 0, 0))
p.build()
