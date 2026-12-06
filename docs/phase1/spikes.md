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

**对计划的重要修正**：计划 §T8/§9 假设「父子关系默认被碰撞过滤」。实测 MuJoCo 4.1 中
**带关节的父子 body 对会正常产生接触**（4 个 contact）；被过滤的只有「焊接父子」（无关节）、
显式 `<contact><exclude>`、以及 `contype/conaffinity=0` 的情形。因此：

- T7 写 `<contact><exclude>` 时只应排除**非相邻** Link 对；相邻父子对保留碰撞是对的。
- T8 必须对「被 exclude 排除的对」以及「相邻父子对」都用 `mj_geomDistance` 直接查询，
  否则相邻父子在扫描时会被漏检（这正好符合 T8 步骤 1 的「被过滤的几何对」定义，只需把
  「父子关系过滤」改为「焊接/显式过滤」的精确说法）。
- 每条查询前都要 `mj_forward`（或用 `mj_kinematics` + `mj_comPos` 等），否则拿到的是陈旧/零值。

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
