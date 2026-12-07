import torch
from p2s.dsl.twin.render import rasterize
from p2s.dsl.twin.scene import TwinProgram
from p2s.optimizer.loss import silhouette_loss

BOX = """
from p2s.dsl import Program
p = Program("box")
W = p.param("W", 0.20)
p.link("body").box(size=(W, 0.20, 0.10))
p.build()
"""

VIEW = {"name": "o", "K": [[1000.0, 0, 256], [0, 1000.0, 256], [0, 0, 1]],
        "T_world_to_cam": [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 1],
                           [0, 0, 0, 1]],
        "projection": "orthographic", "image_size": [512, 512]}
prog = TwinProgram(BOX)
for label, rpy in (("axis", (0, 0, 0)), ("rot", (0, 0, 0.2))):
    w = torch.tensor(0.20, dtype=torch.float32, device="cuda", requires_grad=True)
    scene = prog.evaluate({"W": w}, object_rpy=rpy)
    out = rasterize(scene, [VIEW], 256)
    print(label, "alpha grad_fn", out.alpha.grad_fn is not None,
          "coverage", float((out.alpha > 0.5).sum()))
    (out.alpha.sum()).backward(retain_graph=True)
    print(label, "d(sum alpha)/dW", None if w.grad is None else float(w.grad))
    w.grad = None
    target = torch.zeros_like(out.alpha[..., 0])
    target[:, :, 40:216, 40:216] = 1.0
    loss = silhouette_loss(out.alpha, target)
    loss.backward()
    print(label, "d(loss)/dW", None if w.grad is None else float(w.grad))
