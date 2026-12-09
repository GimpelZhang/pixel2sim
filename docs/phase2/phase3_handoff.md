# Phase 2 → Phase 3 交接

## `p2s fit` 接口

```bash
p2s fit <run_dir> --evidence <dir> --out fit.json [--max-seconds 30] [--seed 0] [--config configs/optimizer.yaml]
```

输出字段：`parameters`、`pose`、`identifiable`、`framed_iou`、`mean_iou`、`iou_per_view`、`losses`、`duration_s`、`admitted`、`rejection_reasons`。

## 证据包

`gt/` 或 `evidence/`：`mask/<view>.npy|png`、`mask_parts/<link>/<view>.npy|png`、`depth/<view>.npy`（米，相机 z），`cameras.json` 为 OpenCV K/T。

## 不可识别常量

`identifiable=false` 的常量（10% 扰动对平均 IoU 或深度损失的影响都 <0.01）保持的是扰动后的初值，不是正确值；它们不计入参数找回率的分母，但拟合结果在这些常量上可能与正确值相差很大（B5 实测 z_floor 98%、hole_half 76%、knob_r/h 28/34%、radius 27%）。它们同样无法从图像中确定，Phase 3 需要由 Agent 用其他方式给出（结构先验、人工指定或交互确认），不要当作可恢复的几何自由度。

## 实测耗时

- dev_gt: 中位数 21.0305 s，最大 24.953 s
- test_gt: 中位数 27.5345 s，最大 29.19 s

## 收敛迭代计划（B5/B6 主体缺口）

诊断（`runs/phase2/cp2_diagnostic.json`）：B6 未找回的 91 个种子里 82 个是未收敛
（拟合 IoU 明显低于 theta*）、6 个是平坦谷、3 个混合。阈值维持不动，改进方向是收敛：

- 参照 conv2 实验（`configs/optimizer.conv2.yaml`：CEM 32/2/8、Adam 350 步、
  line_search true + top-k 6）：15 个拟合 23.6–27.8 s，framed 0.786–0.992。
  未采纳的原因是对多数程序无净收益；Phase 3 可按程序类型选择配置。
- 可试方向：按 loss 曲率/敏感度自适应步长、多起点 CEM（在平坦谷内撒点）、
  Adam 后接短 CEM 精修、对未收敛程序放宽 deadline 而非全局放宽。
- 重型程序截断已修（批量内核），不再是瓶颈；全部拟合 ≤30 s。

## B8 复现性残余（tie-break 后仍未全绿）

修法：CEM `note_best` 在 |loss − best| ≤ 1e-6 的平局内按（unit, pose）字典序
取最小，已实现并重跑 5×2；结果仍 passed=False：speaker 00004 参数差 0.048、
IoU 差 0.008（最接近）；两只 loudspeaker 0.71–0.76；receiver 0.29。说明差异不是
同损失平局，而是选中候选本身不同。残余来源按优先级排查：
① 多线程归约顺序（光栅化/autograd 的 atomic 累加）；
② CEM 种群采样（torch CPU RNG 是否跨进程一致）；
③ Adam 在平坦方向的初值敏感（初值差异经 300 步放大）。
每项都应先用等输入探针排除，再判定。

## SAM-HQ 可选路线（B4 掩码 22/30）

- 未达标集中在细长/薄件（梳子、镊子、刮刀等），SAM 3 把细长结构近似成盒状。
- SAM-HQ 的 high-quality token 对细长目标通常更好；需下载权重并接入
  `src/p2s/perception/`，重跑 `tools/phase2_b4_eval.py`。
- 深度已 30/30，无需改动 MoGe 路线。

## 已知限制

- **参考集不能验证行序门禁**：开发集 GT 与渲染恰好同向，B5 对全局垂直翻转不变，
  所以开发集无法暴露行序问题（B6 标定曾因此整体作废，见验收报告「偏离与说明」）。
  Phase 3 若新增参考数据，应显式放一条上下不对称的用例做行序门禁。
- 不可识别常量保持扰动初值（见上文），不计入找回率，但也不是真值。
- B9 感知证据 4/30，感知前端精度是 B5/B6 之上的一层额外损耗。
