from p2s.dsl import Program


p = Program("n5_explode")
p.link("body", material="wood").box(size=(0.20, 0.15, 0.12), center=(0, 0, 0.06))
p.physics_override({"links": {"body": {
    "mass": 2.0, "com": [0, 0, 0.06],
    "inertia": {"ixx": 0.0, "iyy": 0.01, "izz": 0.01,
                "ixy": 0.0, "ixz": 0.0, "iyz": 0.0}}}})
p.build()
