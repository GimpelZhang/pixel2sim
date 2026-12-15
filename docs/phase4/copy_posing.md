# Phase 4 P4 · 同款拷贝摆位（D5）

实现：`src/p2s/scene/copy_pose.py`；计划器 `kind_row` 标注校验 `normalize_row_entry`
（`count ≥ 2`、`spacing_m ∈ (0, 2]`、`facing_deg`）。

## 方法（论文 A.2.2）

- 以一个建成拷贝为模板（模板表面点云）。
- 候选位姿 = 5° 偏航网格 × 4 cm 平移网格（±0.2 m，z 取初值）。
- 打分 = 归一化深度间隙 + (1 − 轮廓一致)：
  - 深度间隙：模板点到观测表面最近距离，截断 0.15 m 后除以 0.15；
  - 轮廓一致：模板点投影落入目标掩码的比例。
- 测试：`tests/unit/scene/test_copy_pose.py` 三个合成用例（同排 3 件、错落 3 件、部分遮挡 3 件，
  共 9 件），初值故意偏离真值 12 cm / 8 cm / −10°；断言朝向误差 ≤5°、位置误差 ≤3 cm，
  并用 `scene_scan` 检查摆位后穿透为 0。

## 结果

| 用例 | 件数 | 朝向误差上限 | 位置误差上限 | 摆位后 P-Pen |
| :--- | ---: | ---: | ---: | ---: |
| 同排（row） | 3 | ≤5° | ≤3 cm | 0% |
| 错落（staggered） | 3 | ≤5° | ≤3 cm | 0% |
| 部分遮挡（occluded） | 3 | ≤5° | ≤3 cm | 0% |

测试命令：`tools/run.sh pytest -q tests/unit/scene/test_copy_pose.py` → **5 passed**（29 s）。
