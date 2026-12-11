# Phase 3 空心物体碰撞体策略（P4，CP2 已确认）

## 目的

验证 Phase 1 交接的遗留问题：粗凸包碰撞体会填满内腔，导致父子 Link（柜体/抽屉、
盒体/盖）在静止状态穿透门禁。对比三种 body 写法：

- `wallboard_*`：壁板拼装成空心件（前部开口）；
- `solid_*`：一个 C 形壳体（前部开口的整壳，经 CoACD 分解）；
- `convex_*`：一个实心 box（粗凸包代理，复现数据集式「碰撞体填满内腔」的机制）。

活动 Link 与关节在三种写法中完全相同；几何为近似，只比较穿透判定，不比较 IoU。

## 方法

- 程序：`tools/phase3_collider_exp/`（5 物体 × 3 写法 = 15 个程序，设计会话产出并修订）。
- 每个程序：`p2s build` → `p2s export` → `p2s validate`（Phase 1 单物体门禁，2 mm）。
- 记录 `rest_overlap`/`collision` 穿透 finding 数；`closure_gap`/
  `travel_leaves_parent` 对腔内活动件是预期现象，不计入对比。
- 工具：`tools/phase3_collider_compare.py --dir tools/phase3_collider_exp`；
  原始数据 `/mnt/E/pixel2sim/runs_p3/collider_compare2.json`。

## 结果（2026-12-12）

| 物体 | wallboard 穿透对 | solid (C 壳) | convex（粗凸包） |
| :--- | ---: | ---: | ---: |
| organizer | **0** | 0 | **188** |
| caddy | **0** | 0 | **94** |
| safe | **0** | 0 | **3** |
| cabinet_bifold | **0** | 0 | **3** |
| speaker | **0** | 0 | 0 |

- wallboard 与 solid 的穿透对全部为 0；organizer 两版的 `closure_gap`/
  `travel_leaves_parent` 是腔内活动件的预期 finding，与策略无关。
- convex 在 organizer/caddy/safe/cabinet 上均触发穿透（与设计会话的预跑一致：
  186+2 / 93+1 / 3 / 3），speaker 的外部控制件不受内腔影响，为 0。

## 结论（三段，CP2 已确认）

1. **Phase 1 的穿透问题根源是粗凸包代理**（数据集式整壳单凸包）填满内腔；
   `convex` 一列复现了该机制，4/5 物体触发穿透。
2. **整壳写法在本管线的 CoACD 分解下内腔是可用的**：`solid`（C 形壳 + CoACD）
   与 `wallboard` 打平，全部 0 穿透。因此问题不是「整壳」本身，而是「粗凸包」。
3. **壁板式在三种情况下都稳定，是推荐默认写法**；`contact_exempt` 只用于确实的
   设计贴合（滑盖/导轨等），不用于掩盖碰撞体填满内腔。

## 对编写指南的影响

`docs/phase3/authoring_guide.md` §2 已按上述三段结论修正：
粗凸包是问题根源；整壳 + CoACD 可用；壁板式是默认；`contact_exempt` 是例外声明。

## 状态

- **CP2 已确认**（p2s_design 2026-12-12）：壁板式 + `contact_exempt` 策略；
  P-Pen 定义沿用计划口径（2 mm、含跨物体与父子对、遵守 `contact_exempt`）。
- P4 完成判据满足：5 组对比数据成文；壁板式穿透对 0，粗凸包复现 Phase 1 问题。
