# Phase 3 场景清单（RoboCasa365）

计划 P3 要求 5 组场景，输入为 16 视角 RGB + 已知相机、无传感器深度（论文 A.2.1）。
场景来源固定为 **RoboCasa365**（论文 [24]），从 layout 02–10 一族中选取；若某个场景
加载/渲染失败，用同数据集的其他 layout 替换并在此记录。

## 选定（待 spike 渲染确认）

| # | scene_id | layout | style | 选择理由 |
| :--- | :--- | :--- | :--- | :--- |
| 1 | `robocasa_layout02_style01` | 2 | 1 | island 布局，带橱柜/抽屉 |
| 2 | `robocasa_layout04_style03` | 4 | 3 | island + dining，家具类型更杂 |
| 3 | `robocasa_layout05_style05` | 5 | 5 | no-island，逼 Agent 处理不同空间结构 |
| 4 | `robocasa_layout07_style07` | 7 | 7 | island/dining，带门与抽屉组合 |
| 5 | `robocasa_layout09_style09` | 9 | 9 | island/dining，纹理风格不同 |

- layout 分组（`scene_registry.py`）：`NO_ISLAND = [1,3,5,6,8]`，
  `ISLAND = [2,4,7,9,10]`，`DINING = [2,4,7,8,9,10]`。
- 渲染：`tools/phase3_render_scenes.py`，12 个环绕视角（elev 25°）+ 4 个俯视
  （elev 70°），512²，`mujoco.Renderer` EGL 离屏。
- 真值（body 列表、关节、编译后的 scene.xml）写入 `scenes_p3/_gt/<scene_id>/`，
  输入目录只有 `rgb/`、`cameras.json`、`scene_meta.json`。
- 替换关系：无（渲染成功后填写确认）。

## 重建协议与算账（p2s_design 2026-12-12 定稿）

**协议口径：分组实体（fixture）**，与论文「物体 = 一个程序」一致：一台冰箱是一个
程序（外壳 + 门 + 抽屉 + 旋钮的多 Link），不是几十个散件。

每个场景重建 **10 个建模实体**：

1. **8 个 fixture**：先取铰接关节 ≥2 的实体（冰箱、烤箱、带抽屉的柜等）；
   不足 8 个时按包围盒体积降序补足。
2. **2 个自由小件**：渲染时在台面上显式生成一个 box（0.08×0.08×0.12 m）与一个
   cylinder（r=0.035, h=0.15 m），各带 freejoint；进真值与重建目标，用于 C5 推拉测试。
3. 其余 fixture 与静态结构按论文 A.2.1 的测量方式压缩：水平台面（counter）、
   成排同款（`stack_N` 合并）、简单盒体，由协调器用测量事实 + 共享静态程序处理，
   不单独立项。

**模型调用算账**（N = 10 实体/场景）：

| 项 | 典型 | 最坏（3 轮修复都重试） |
| :--- | ---: | ---: |
| 单场景 | 协调器 64 + 10×24 = **304** | 64 + 4×10×24 = **1,024** |
| 5 场景合计 | ≈ **1,520** | ≈ **5,120** |

典型值依据：修复轮只对未决物体重试，正常情况下首轮即通过；最坏值按每轮都重试
全部 10 个物体计。P8 前会把这两个数报给用户确认。

P-Pen 分母是**重建出的**场景的全部 Link 对（含跨物体与父子对）；交互测试覆盖
重建出的门/抽屉开合与两个自由小件的 5 N 推力。

## 渲染后记录（2026-12-12）

5 组场景全部渲染成功，16 视角 + `cameras.json` + `_gt/` 真值齐备；无替换。
自由小件已加入并重渲染（`p3_free_box`、`p3_free_cylinder`）。

| scene_id | layout/style | body 数（不含机器人） | 渲染 |
| :--- | :--- | ---: | :--- |
| `robocasa_layout02_style01` | 2 / 1 | 244 | 16 视角 OK |
| `robocasa_layout04_style03` | 4 / 3 | 240 | 16 视角 OK |
| `robocasa_layout05_style05` | 5 / 5 | 266 | 16 视角 OK |
| `robocasa_layout07_style07` | 7 / 7 | 400 | 16 视角 OK |
| `robocasa_layout09_style09` | 9 / 9 | 339 | 16 视角 OK |

说明：

- 机器人（PandaOmron）仅用于满足 RoboCasa 的 `len(robots)==1` 断言；渲染时其 geom
  被移到 group 5（默认不渲染），不计入真值 body 列表。
- 相机放在房间footprint 内部（环绕 eye-level + 4 个高位视角），避免墙体外侧遮挡；
  部分视角会被近处橱柜/墙体遮挡，属真实多视角输入的一部分。
- 真值：`scenes_p3/_gt/<scene_id>/scene_truth.json`（body/关节/位置）与
  `scene.xml`（若 `mj_saveLastXML` 成功）。输入目录只有 `rgb/`、`cameras.json`、
  `scene_meta.json`。
- 原始渲染报告：`scenes_p3/render_report.json`。
