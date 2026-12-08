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

- dev_gt: 中位数 23.5195 s，最大 28.016 s

## 渲染行序（2026-12-08 修复）

张量渲染（nvdiffrast）的输出行序此前是自下而上，而 Blender RGB、基准集 GT 掩码、numpy 轮廓和深度数组都是自上而下。开发集 GT 恰好也是自下而上，因此开发集拟合未受影响；基准集的拟合在修复前是垂直镜像的（`runs/phase2` 中修复前的基准标定结果作废）。现已统一为自上而下（提交 061d152）：`rasterize` 输出翻转、开发集 GT 文件翻转、`render_dev` 恢复掩码方向。回归检查 `tools/phase2_check_orientation.py` 与单元测试 `tests/unit/p2/test_orientation.py` 保留。

## 程序编写注意事项（Phase 3）

- **loft 截面必须同向**：所有截面的环绕方向要一致（都逆时针或都顺时针）；混合方向会抛
  `loft: all sections must use the same winding direction`，因为逐截面反转会扭断截面点序
  的对应。顺时针截面会被整体反转后构建。
- **extrude 的孔**：外轮廓与孔的方向会自动归一化（外 CCW、孔 CW），无需手动统一。
- **带孔盖面三角化**：使用「桥接+耳切」（外轮廓与每个孔之间的最短有效桥接，再对合并后
  的简单多边形耳切，入口按符号面积归一化方向）。`mapbox-earcut` 1.0.1 在 numpy 2.x 下
  会静默返回退化三角形，因此不使用该库。
- **拓扑固定**：拟合搜索被限制在固定拓扑内（候选的顶点数与初始场景不一致时按不可行
  处理），与论文 A.3.3 的设定一致；不要用「常量决定几何结构元数」的写法（如用参数控制
  环数/截面数）。
- **不可识别常量**：见上一节，必须由 Agent 用结构先验或人工方式给出。
- **OBJ 导出**：物化导出用 `export_normals=False, export_uv=False`（只导几何），避免法线
  导致顶点分裂、拓扑断裂；`mi.load_mesh` 先 `process=False` 读取、按面连通分量分壳、
  再在壳内焊接。一个 Link 内的多个实体可以相接/共点，但每个实体必须各自闭合。

## P8 种子规则（2026-12-09）

P8 标定最多尝试种子 0、1、2（每个 300 秒上限）；取第一个「被准入且 Framed ≥0.80」
的拟合作 `theta_star.json`，文件记录 `seed` 与 `duration_s`。
