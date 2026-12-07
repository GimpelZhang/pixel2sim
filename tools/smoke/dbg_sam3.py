from collections import Counter

import torch
from PIL import Image
from sam3.model_builder import build_sam3_image_model
from sam3.model.sam3_image_processor import Sam3Processor

ckpt = "/mnt/E/pixel2sim/models/sam3/sam3.pt"
img = "/mnt/E/pixel2sim/benchmark_p2/hh_folding_laundry_hamper-ed38261b22--00005/rgb/front.png"
m = build_sam3_image_model(checkpoint_path=ckpt, load_from_HF=False, device="cuda",
                           eval_mode=True, enable_segmentation=True,
                           enable_inst_interactivity=False)
print("before", Counter(p.dtype for p in m.parameters()),
      Counter(b.dtype for b in m.buffers()))
m = m.float()
print("after", Counter(p.dtype for p in m.parameters()),
      Counter(b.dtype for b in m.buffers()))
for name, p in m.named_parameters():
    if p.dtype != torch.float32:
        print("nonfloat param", name, p.dtype)
for name, b in m.named_buffers():
    if b.dtype not in (torch.float32, torch.int64, torch.bool):
        print("nonfloat buffer", name, b.dtype)
pr = Sam3Processor(m, device="cuda", confidence_threshold=0.5)
state = pr.set_image(Image.open(img).convert("RGB"))
print("state keys", list(state))
for key, value in state.items():
    if torch.is_tensor(value):
        print(key, value.dtype, tuple(value.shape))
    elif isinstance(value, dict):
        for kk, vv in value.items():
            if torch.is_tensor(vv):
                print(key, kk, vv.dtype, tuple(vv.shape))
print("default", torch.get_default_dtype())
