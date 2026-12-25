# Phase 14 P0 · F4 方法臂验证判据预注册

冻结日期：2026-12-25；CP0 全部批准（用户决定）。

## 1. 实验设定

- 场景集：合成 9（`robocasa_layout02_style01` … `robocasa_layout10_style01`）。
- **同感知、同输入、同仪器**：组合臂与复现臂使用同一冻结感知输入
  （VGGT-Ω + MoGe-3 冻结协议产物 `runs_p8/p2` 的相机/深度/掩码）与同一冻结仪器
  （`semantic_v2` 分配 + Umeyama 对齐 + placement 指标）。零模型调用、确定性。
- **复现臂（reproduction arm）**：Phase 13 终值（`runs_p13/final_gate.json::F1`）：
  全量 Obj 0.3333、同集 0.5263、OCD 80.25 cm、份额 0.8269、Pair 0.0576。
- **组合臂（combination arm）**：在复现臂同一感知/测量产物上应用实体层方法组合：
  1. 实体分裂物化（`src/p2s/scene/entity_split.py`，几何级）；
  2. 合并精化（`src/p2s/scene/entity_merge.py`，containment_refine 护栏版）；
  3. 实体邻接模型（`src/p2s/scene/entity_adjacency.py`）。
  三个子机制在 F1 中分别经防取舍护栏（离线评估侧）核对后进入组合臂；护栏判据：
  全量 Obj 不降、Pair 与同集 Obj 不降、OCD 不升。

## 2. 指标

对每臂计算（全量列 = 90 GT 对象 / 134 GT 邻接对；同集冻结列 = 57 对象 / 58 对）：

- 全量列 Obj@25%（判定指标）、同集列 Obj@25%；
- Pair@10cm、OCD (cm)、测量残差份额、邻接对偏移中位、固定分母覆盖。

## 3. 预注册判据（硬）

1. **净增益**：`Obj@25%_full(combination) - Obj@25%_full(reproduction) >= +0.05`
   → 方法杠杆定量成立；否则 F4 未达如实（科学结论：组合增益 < 0.05，实体层方法
   改进幅度有限）。
2. **参照线**：Phase 13 oracle 感知上界臂相对复现臂仅 +0.0444（诊断，不进判据）；
   方法臂须超过该参照线才证明方法杠杆成立。
3. 分栏披露两臂全部指标；不得跨臂混排；oracle 不进入判据。
4. 若组合臂任一子机制被 F1 护栏回退，组合臂使用回退后的已采纳机制集合并如实披露。
