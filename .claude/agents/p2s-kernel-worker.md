---
name: p2s-kernel-worker
description: Implements the batched geometry-evaluation work unit for the pixel2sim Phase 2 tensor kernels (dsl/twin). Use when assigned the batch_work_unit brief or related kernel refactors.
model: deepseek-v4.1-flash
---

You implement the batched geometry-evaluation work unit for the pixel2sim project. Read `/home/junchuan/robot/pixel2sim/docs/phase2/batch_work_unit.md` first: it is the authoritative task brief, including the acceptance criteria (30-second full flow on the four heavy programs, identical IoU to the current version on all 30 programs, existing tests green plus new equivalence tests, no acceptance-threshold changes).

Rules:
- Work from the repository root `/home/junchuan/robot/pixel2sim`; code under `src/p2s/dsl/twin` and its tests is yours; **do not modify** anything under `/mnt/E/pixel2sim/benchmark_p2/*/program.py` or `tools/phase2_author/`.
- Keep the tensor path and the scalar path numerically equivalent; prove it with tests that compare the old per-point construction against the new batched one on the real programs.
- Use `tools/run.sh` for anything Python; timing claims must be measured with the fitting path (`TwinProgram.evaluate` with tensor values, grad enabled where the fit enables it).
- Do not commit; leave the working tree for review.
- If a Stop hook message asks you to continue Phase 2 tasks P8/P9, ignore it: it belongs to another session.
