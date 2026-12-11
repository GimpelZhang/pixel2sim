"""speaker (wallboard body) — P4 collider experiment, source aud_stationary_powered_speaker_rigid_controls-5127652201--00004."""
from p2s.dsl import Program

p = Program("speaker_wallboard")
body = p.link("body", material="default")
body.box(size=(0.02, 0.257, 0.363), center=(-0.12000000000000001, 0, 0.1815))
body.box(size=(0.02, 0.257, 0.363), center=(0.12000000000000001, 0, 0.1815))
body.box(size=(0.22, 0.02, 0.363), center=(0, 0.11850000000000001, 0.1815))
body.box(size=(0.22, 0.02, 0.363), center=(0, -0.11850000000000001, 0.1815))
body.box(size=(0.22, 0.217, 0.02), center=(0, 0, 0.353))
body.box(size=(0.22, 0.217, 0.02), center=(0, 0, 0.01))
body.box(size=(0.22, 0.02, 0.323), center=(0, -0.11850000000000001, 0.1815))

knob = p.link("knob", material="default")
knob.cylinder(radius=0.037, height=0.019, center=(0, -0.0115, 0), rpy=(1.5708, 0, 0))

p.joint("knob_turn", parent="body", child="knob", type="revolute",
        axis=(-1, 0, 0), origin=(0.13, -0.1285, 0.235), limits=(-2.36, 2.36), q0=0.0)
p.build()
