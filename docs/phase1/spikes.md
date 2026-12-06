# T0 Spike 记录（2026-12-06）

环境：conda env `p2s`（Python 3.11），MuJoCo **4.1.0**，trimesh 5.2.2，coacd 1.0.14，
manifold3d 3.5.5，numpy 2.4.6，scipy 1.17.1。全部在宿主机（非容器）运行。

复现命令：

```bash
mamba run -n p2s python tools/spikes/s1_geomdistance.py
mamba run -n p2s python tools/spikes/s2_coacd.py
```

## S1 `mj_geomDistance`

**结论（三点都有明确「是/否」）**

| # | 问题 | 结论 | 证据 |
| :--- | :--- | :--- | :--- |
| 1 | 穿透时返回负的穿透深度？ | **是** | 4 个场景全部返回 `-0.02 m`，与设计的 2 cm 重叠一致 |
| 2 | 不受碰撞过滤影响？ | **是**（三种过滤全部绕过） | 焊接父子对：碰撞通道 0 个 contact，查询 `-0.02`；`<contact><exclude>`：0 个 contact，查询 `-0.02`；`contype=conaffinity=0`：0 个 contact，查询 `-0.02` |
| 3 | 调用前需要先 `mj_forward`？ | **是** | 全新 `mjData` 上返回 `0.0`；`mj_forward` 后返回 `-0.02` |

**对计划的重要修正（S1 补记，同日）**：上面的 q2 结论只在**父 body 焊接在世界上（静态）**时成立。
补充实验：给父 body 加上 freejoint / hinge / slide 中任意一种关节后，同一对重叠几何在
MuJoCo 的碰撞通道里变成 **0 个 contact**，而 `mj_geomDistance` 仍然返回 `-0.02`：

| 父 body 状态 | 碰撞通道 contact 数 | `mj_geomDistance` |
| :--- | ---: | ---: |
| 无关节（焊接世界） | 4 | -0.02 |
| freejoint | 0 | -0.02 |
| hinge（连世界） | 0 | -0.02 |
| slide（连世界） | 0 | -0.02 |

即 MuJoCo 的默认父子过滤在**父 body 可动**时生效，这与计划 §T8 的原始描述一致；
只有父 body 静态时父子才参与接触。因此：

- T7 写 `<contact><exclude>` 时只排除**非相邻** Link 对；相邻父子对不写 exclude，但它们
  在可动父 body 下本来也不会被 MuJoCo 碰撞通道处理。
- T8 必须对所有跨 Link 几何对使用 `mj_geomDistance` 直查（本实现已如此），否则相邻父子对
  会被漏检；每条查询前都要 `mj_forward`。用 `model.geom_rbound` 与 `data.geom_xpos`
  做球包围剪枝，避免全对查询的开销。
- 默认导出的物体根带 freejoint，因此**所有**父子对都在 MuJoCo 接触通道中被过滤；
  `--anchored` 的根 Link 焊接世界，根—子对会参与接触。两种导出在 T8 中都由直查覆盖。

## S2 CoACD

凹槽网格：两个盒子的布尔并集（L 形，28 三角形，体积 0.01248 m³，watertight）。

| threshold | max_convex_hull | max_ch_vertex | 耗时 (s) | 凸包数 | 凸包体积和 | 体积比 |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.03 | 20 | 64 | 0.575 | 2 | 0.012485 | 1.0004 |
| 0.01 | 20 | 64 | 0.871 | 3 | 0.012480 | 1.0000 |
| 0.05 | 8 | 32 | 0.614 | 2 | 0.012485 | 1.0004 |

**结论：是**——单次调用 < 1 秒，返回 2–3 个凸包，体积和与输入几乎一致；`resolution`
默认 2000 足够。T6 的起始参数（0.03 / 20 / 64）可用；体积比门限 0.85–1.10 对这类
干净网格非常宽松。API 注意：coacd 1.0.14 需要 `coacd.Mesh(vertices, faces)` 包装，
不能直接传 `trimesh.Trimesh`。

## 计划偏离记录

1. 父子关节对默认**不**被碰撞过滤（见 S1）。影响 T8 的扫描对象定义，已由 S1 的
   `mj_geomDistance` 直查方案覆盖，不需要改架构。
2. `articulation.json` 实际约 1.19 MB（抽样资产），不是计划 §3 写的 ~90 KB；首轮
   轻量下载的预估体积需上调（约 1.3 GB 而不是 120 MB）。下载时用并行 + 断点续传。
