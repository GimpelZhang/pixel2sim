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

## 渲染后记录（2026-12-12）

5 组场景全部渲染成功，16 视角 + `cameras.json` + `_gt/` 真值齐备；无替换。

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
