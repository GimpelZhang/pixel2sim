# Phase 13 P0 · F4 感知天花板双臂归因判据预注册

冻结日期：2026-12-25；CP0③ 已批准（用户决定：感知双臂批准）。

## 1. 实验设定

- 场景集：合成 9（`robocasa_layout02_style01` … `robocasa_layout10_style01`）。
- 固定感知版本号：各臂运行前记录模型版本/权重哈希与运行器提交（`perception_version`
  字段写入结果 JSON）；运行期间不更换模型权重。
- **复现臂（reproduction arm）**：VGGT-Ω + MoGe-3 冻结协议（论文可比协议）；只使用
  既有冻结感知输入（相机/深度/掩码来源与 Phase 8–12 一致），输出论文可比数字。
- **工程臂（engineering arm）**：强感知（可用更强的深度/掩码/多视图融合或后处理），
  **仅分栏披露**，不得混入复现臂，不作为论文可比结论。
- GT-free：双臂运行期不读 GT；GT 仅评估侧读取。

## 2. 指标

对每臂在合成 9 上计算（冻结仪器 `semantic_v2` + Umeyama；同集+全量双列披露）：

- Obj@25%、OCD (cm)、测量残差份额（plan 公式）；
- 场景 DINOv3（清洁）、合成 ΔE、lighting 边界（如适用）。

## 3. 归因结论预注册判据（硬）

归因拆分为「方法（规划/实体/材质等管线方法）vs 感知底座（感知输入质量）」：

1. 若 `Obj@25%_engineering - Obj@25%_reproduction >= 0.05`，判定「感知底座为瓶颈」
   （工程臂增益显著，差距主要来自感知底座）；
2. 若 `Obj@25%_engineering - Obj@25%_reproduction < 0.05` 且复现臂指标低于论文锚点，
   判定「方法差距为主」（换感知底座不足以补齐差距）；
3. 份额差值：若 `share_engineering <= share_reproduction - 0.05`，记为感知底座对测量
   残差份额有实质改善；否则无实质改善；
4. 结论必须同时给出两臂分栏数字、差值、判定与置信限定（n=9 场景），不得跨臂拼数；
5. 若任一臂未完成，F4 记未达如实，不得以另一臂替代。

`obj_difference_threshold = 0.05`，`share_difference_threshold = 0.05`（与
`configs/gate_p13.yaml::F4` 一致）。
