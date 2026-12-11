# Phase 3 空心物体碰撞体策略（P4）

## 目的

验证 Phase 1 交接的遗留问题：整壳式碰撞体会填满内腔，导致父子 Link（柜体/抽屉、
盒体/盖）在静止状态穿透门禁。对比「壁板式」与「整壳式」两版程序。

## 方法

- 程序对由设计会话提供：`tools/phase3_collider_exp/`（5 物体 × 2 版）。
- 每个程序：`p2s build` → `p2s export` → `p2s validate`（Phase 1 单物体门禁，
  容差 2 mm）。
- 记录 `rest_overlap`/`collision` finding 数、最大穿透深度、其它门禁失败类别。
- 工具：`tools/phase3_collider_compare.py --dir tools/phase3_collider_exp`；
  原始数据 `/mnt/E/pixel2sim/runs_p3/collider_compare.json`。

## 结果（2026-12-12）

| 物体 | 壁板式穿透对 | 整壳式穿透对 | 壁板式其它失败 | 整壳式其它失败 | 判定 |
| :--- | ---: | ---: | :--- | :--- | :--- |
| cabinet_bifold | 0 | 0 | 无（pass） | steady_state_failed | 无穿透差异；整壳失败与内腔无关 |
| safe | 0 | 0 | 无（pass） | 无（pass） | 两版均通过 |
| organizer | **0** | **85**（max 3.4 mm） | closure_gap/travel_leaves_parent | closure_gap/collision/travel | **支持壁板式** |
| caddy | **94**（max 10 mm） | 0 | collision/rest_overlap | closure_gap/travel_leaves_parent | 壁板程序的板件与托盘间隙不足；整壳另有行程问题 |
| speaker | 87（max 3.8 mm） | 87（max 3.8 mm） | collision/steady_state | collision/steady_state | 两版同因前面板/旋钮碰撞；无差异 |

## 结论（初步）

1. **壁板式能消除「碰撞体填满内腔」这一类穿透**：organizer 的 85 个整壳穿透对在壁板
   版本降为 0，最大深度 3.4 mm，直接支持指南 §2。
2. **壁板式是必要条件，不是充分条件**：caddy 的壁板程序有 94 个碰撞对（板件与滑动
   托盘的间隙不足），speaker 两版都有 87 个（前面板/旋钮），说明板件摆放、开孔与
   运动包络必须一起设计。
3. cabinet 与 safe 在本近似几何下没有穿透差异；cabinet 整壳版本的失败是稳态（质量/
   惯性），不是内腔穿透，不能用来支持或否定策略。
4. 计划的完成判据「5 组壁板式 P-Pen 为 0 或显著低于整壳式」目前只有 organizer 明确
   满足；caddy/speaker/cabinet 的程序对需要设计会话修订后才能给出 5/5 结论。

## 状态

- **CP2 待确认**：空心物体策略（壁板式 + 接触豁免）与场景级 P-Pen 定义口径。
- 待设计会话修订：caddy 壁板（板件-托盘间隙）、speaker（前面板/旋钮开孔）、
  cabinet 整壳（稳态而非穿透）；修订后重跑本工具，补齐 5/5 对比。
