from p2s.dsl import Program


p = Program("piston")
guide = p.link("body", material="metal")
guide.box(size=(0.02, 0.30, 0.08), center=(-0.03, 0, 0.10))
guide.box(size=(0.02, 0.30, 0.08), center=(0.03, 0, 0.10))
rod = p.link("rod", material="metal")
rod.box(size=(0.04, 0.35, 0.05), center=(0, 0, 0))
p.joint("rod_slide", parent="body", child="rod", type="prismatic",
        axis=(0, -1, 0), origin=(0, 0, 0.10), limits=(0.0, 0.10), q0=0.0)
p.build()
