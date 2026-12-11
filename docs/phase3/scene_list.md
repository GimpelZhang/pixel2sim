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

## 渲染后记录

_待 spike 完成后填写：每个场景的 body 数、可动关节数、物体清单与替换关系。_
