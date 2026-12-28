# Phase 19 P4 · 交付臂组合、真实域与 D1

- 日期：2026-12-28；执行：`p2s_worker19`；设计：`p2s_design`。

## 1. 交付臂组合（统一采纳语义）

- `adopted = guardrail_all5_pass AND obj_delta > 0`（另需机制正向门/误判率）。
- 各段结论：P1 adopted=false（机制未达 + 护栏回退）；P2 adopted=false（误判率双向失败 +
  护栏 3 项失败，off=base）；P3 条件未触发。**采纳集 = ∅**。
- 交付臂 = off 臂 `runs_p17/p0/off_arm_repaired`（不复制、不修改；采纳集 ∅）。
- 中性不采纳列表：∅（无 obj_delta=0 的护栏通过段）。
- 真实域变更判定式（冻结）：
  `delivery_arm_changed = (任一段 adopted) AND (facts/scene 产物哈希 ≠ off 臂)`
  → adopted=∅ → `delivery_arm_changed=false`；`delivery_arm_product_hash ==
  off_arm_product_hash`（combined sha256 `877f49035e98…`，per-scene 9 个一致）。

## 2. 真实域不回归

- 交付臂未变更 → 真实域 v11 沿用免重跑（P16 CP2 同款）：
  YCB C5 **4/5**、lighting **5/5**（0.07600044300325771）、材料 ΔE_real
  **37.62726844777205 ≤ 37.63** → `passed=true`
  （`runs_p19/p4/real_domain_non_regression.json`）。
- F4 真实域门通过。

## 3. D1 最终

- 见 `docs/phase19/p0_d1.md` / `runs_p19/p5/d1_final` 记录：最终 D1 两次 + compare
  `regression_p19/final/comparison.json`。

## 4. 终评（两层）

- 机制层：F1 未达（P1 机制未达+护栏回退）、F2 未达（P2 机制未达+护栏回退）、
  F3 条件未触发（如实记）。
- 档线层：交付臂=base → Obj 0.3444 <0.42；DINO 0.661369 ≥0.65 → 档线未达。
- F4 归档级：archive_checklist 34/34、D1 最终 compare ok、真实域不回归、收官 v9、
  Phase 20 双建议（archive）→ 待用户批准合并。
