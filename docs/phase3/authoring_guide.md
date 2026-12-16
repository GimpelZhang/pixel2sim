# Phase 3 程序编写指南（供 Object Author 系统提示与少样本使用）

本指南是 P4 的产物，也是 C3/P5 真实模型运行的前置。它把 Phase 1/2 的已知缺陷
转成编写规则。适用范围：Agent 为 NeoWorld-10K 类物体编写的 `program.py`。

## 1. 坐标、单位与程序骨架

- 右手系，+Z 向上，-Y 为正面，单位米。
- 只允许 `from p2s.dsl import Program`（以及 `math`）。轮廓生成需要向量化时，允许在**函数内部**局部 `import torch`（写法照抄少样本里的 `superellipse` 模板）；除此之外不导入 torch/numpy，程序是数据，不是宿主代码。
- 骨架：

```python
from p2s.dsl import Program

p = Program("<asset_id>")
W = p.param("W", 0.20, bounds=(0.15, 0.25))   # 需要拟合的尺寸
t = p.param("t", 0.018)                        # 结构先验，不留给拟合
body = p.link("body", material="wood")
body.box(size=(W, W, t), center=(0, 0, t / 2))
p.joint("lid_hinge", parent="body", child="lid", type="revolute",
        axis=(1, 0, 0), origin=(0, -W / 2, t), limits=(-1.4, 0.0), q0=0.0)
p.build()
```

- 子 Link 的几何在自身局部坐标系中；关节 `origin` 负责把它放到父 Link 的位置。
- 多 Link 物体的 Link 数尽量 ≤ 8；每个 Link 的碰撞体不要跨越其它 Link。

## 2. 空心物体：壁板式，而不是「整壳减内腔」

**这是 Phase 1 交接的头号遗留问题。** 网格壳生成的碰撞体会填满内腔，导致父子 Link
（例如柜体与抽屉、盒体与盖子）在静止状态互相穿透，Phase 1 的单物体门禁会因此失败。

规则：

1. **柜体/盒体等空心件用壁板拼装**：顶、底、左、右、背五块板，每块是一个 `box`；
   抽屉/门是独立 Link，放在空腔内。
2. 不要用「整壳 + 内腔」配合**粗凸包碰撞体**的写法：粗凸包会填满内腔（Phase 1 问题的根源）。
   实验证明（`tools/phase3_collider_exp/`）：整壳在本管线的 CoACD 分解下内腔可用，
   但壁板式在所有情况下都稳，仍是默认写法。
3. 壁板之间留 ~1 mm 间隙，避免共面/共点导致非流形或导出修复失败。
4. 确实需要整体外壳时，在程序里声明 `contact_exempt`（模板见 §4）并写明理由；
   这是有记录的例外，不是默认做法。
5. 厚度类常量用结构先验（木壁 18 mm、塑料壳 2 mm、金属板 1 mm），**默认写成字面量，不进拟合**。确有必要让拟合微调时才用 `p.param(..., source="prior", bounds=(窄区间))`，并接受它可能被改动。Phase 2 已证明厚度类常量多为不可识别，声明成 `p.param` 只会增加被搜索的自由度。

示例（五板柜体 + 抽屉）：

```python
W, D, H, t = 0.40, 0.35, 0.50, 0.018
cab = p.link("cabinet", material="wood")
cab.box(size=(t, D, H), center=(-W / 2 + t / 2, 0, H / 2))
cab.box(size=(t, D, H), center=(W / 2 - t / 2, 0, H / 2))
cab.box(size=(t - 0.002, D, H - 2 * t), center=(0, D / 2 - t / 2, H / 2))
cab.box(size=(W + 0.001, D + 0.001, t - 0.002), center=(0, 0, H - t / 2))
cab.box(size=(W + 0.001, D + 0.001, t - 0.002), center=(0, 0, t / 2))
drawer = p.link("drawer", material="wood")
drawer.box(size=(W - 2 * t - 0.006, D - 0.06, 0.14), center=(0, -0.02, 0))
p.joint("drawer_slide", parent="cabinet", child="drawer", type="prismatic",
        axis=(0, -1, 0), origin=(0, 0, 0.12), limits=(0.0, 0.20), q0=0.0)
```

## 3. 不可识别常量（Phase 2 交接）

以下常量在四视角轮廓/深度下敏感度低，拟合会保持扰动初值，可能与真值相差很大
（实测 z_floor 98%、hole_half 76%、knob_r/h 28/34%、radius 27%）：

- 内半径/内壁、底面 z、抽屉高度、行程 travel、导轨尺寸、门板/盖板厚度、旋钮半径等。

处理：用结构先验或测量给出的合理初值，**默认写成字面量**（不进拟合）；确需声明时用
`p.param(..., source="prior", bounds=(lo, hi))` 标注来源并给窄区间。
`fit` 报告里的 `unidentifiable` 清单要写进最终 `finish` 摘要。

## 4. `contact_exempt` 声明的写法

当两个 Link 必须设计贴合（例如滑盖与壳体导轨）且接触是几何意图时：

```python
# 声明在「子 Link 所属的关节」上；豁免的 Link 对 = (该关节的 child, entry["link"])
p.joint("cover_slide", parent="housing", child="cover", ...,
        contact_exempt=[{"link": "housing",
                         "reason": "designed sliding fit, 0.5 mm clearance"}])
```

键名是 `link` 与 `reason`（不是 `a`/`b`），声明会进入 spec 并让单物体的父子穿透门禁跳过该对；场景级 P-Pen 仍按真实接触统计。
**只有确实的设计贴合才声明**，不能用来掩盖碰撞体填满内腔的问题。

## 5. 迭代流程建议（预算内）

1. `read_observation` 看四视角；`measure` 得到 facts（包围盒、来源）。
2. 先写外轮廓与主要 Link，`build` 检查实体数与包围盒。
3. `fit`（≤30 s）拿到 Framed IoU 与不可识别常量；`look` 看并排渲染。
4. 结构不对时改程序（增删板件/换原语），不要只调参数。
5. `validate_physics` 过 Phase 1 门禁；失败时按 finding 类别修：
   - `rest_overlap` / `collision`：检查壁板/父子 Link 是否相交；
   - `closure_gap`：检查关节行程端点；
   - `steady_state_failed`：检查质量/惯性与初始位置。
6. `finish` 写总结：完成度、未决问题、不可识别常量。

## 6. 已确认的口径

- 空心物体策略与 P-Pen 定义见 CP2（`docs/phase3/collider_strategy.md` 记录实验与用户确认）。
- 场景级 P-Pen：静止状态下 `mj_geomDistance` 小于 `-penetration_tol_m`（2 mm）的 Link
  对数量 / 全部 Link 对数量；含跨物体对与父子对，遵守 `contact_exempt`。

## 7. 常用 helper（Phase 4 P8 沉淀）

以下纯函数已固化在 `p2s.dsl.helpers`。**当出现对应的手写片段时，优先调用 helper**，
回执会记录 `helper_used`，后续聚类与回归都依赖这些记录。

```python
from p2s.dsl.helpers import (
    arc_points, center_z, centered_below, inner_from_wall, inset_dim,
    ratio_dim, row_offsets, stack_top, standing_cylinder,
)
```

- `stack_top(bottom, height)`：叠放段的顶面（`bottom + height`）。
- `inset_dim(dim, margin)`：尺寸内缩（`dim - margin`，下限 0）。
- `center_z(height, base=0.0, offset=0.0)`：半高居中（`base + height/2 - offset`）。
- `ratio_dim(dim, ratio)`：按比例缩放尺寸。
- `centered_below(top, height, divisor=2.0)`：顶面在 `top` 的部件中心（`top - height / divisor`，
  默认半高居中；`top` 与 `height` 同单位），例如 `collar_zc = centered_below(collar_top, collar_H)`。
- `inner_from_wall(outer, thickness)`：空心壁内径（`outer - thickness`）。
- `standing_cylinder(radius, height, at_z=0.0)`：立在基面的圆柱关键字参数，
  用法 `link.cylinder(**standing_cylinder(r, h, at_z))`。
- `arc_points(radius, start_deg, end_deg, count, center=(0,0), plane="xy")`：
  圆弧/轮廓点列表，替代手写 `sin/cos/radians/append`。
- `row_offsets(count, spacing_m, origin=(0,0,0), facing_deg=0.0)`：
  程序内同款成排的坐标（不是场景摆位搜索；P4 的拷贝摆位另有实现）。

这些 helper 不改变 DSL API，也不覆盖现有命名；只用纯函数、无外部状态。
