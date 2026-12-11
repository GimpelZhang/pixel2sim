# P4 碰撞体策略对比实验（设计会话产出）

目的：厘清「空心物体的碰撞体」问题的真实机制，为 `docs/phase3/collider_strategy.md`
（执行会话撰写）与编写指南 §2 提供数据。

## 程序

`make_programs.py` 生成 5 个物体 × 3 种写法，共 15 个程序（本目录）：

| 物体 | 来源参考资产 | 空腔 | 活动/内部件 |
| :--- | :--- | :--- | :--- |
| cabinet_bifold | fur_bifold_storage_cabinet | 柜体内腔 | 两扇外开门 + 内部抽屉（固定） |
| safe | safety_compact_security_safe | 箱体内腔 | 外开门 + 内部隔板（固定） |
| caddy | bath_movable_shower_caddy | U 形托架 | 滑出托盘（腔内，紧间隙） |
| organizer | fur_swivel_drawer_organizer | 框架内腔 | 两个内抽屉（滑出，紧间隙） |
| speaker | aud_stationary_powered_speaker | 壳体内腔 | 侧面旋钮（外部控制件） |

三种 body 写法（活动件与关节在三版中完全相同）：

- `wallboard_<name>.py`：空心件由壁板 box 拼装，前部开口（speaker 带前面板）。
- `solid_<name>.py`：同一空心件写成**一个 C 形壳体**（`extrude` 带前部开口的截面），
  代表「整壳」写法，经管线的 CoACD 碰撞体分解。
- `convex_<name>.py`：body 写成一个实心 box，代表**粗凸包代理**（数据集碰撞体的
  处理方式：整壳一个凸包，内腔被填满）。这是 Phase 1 穿透问题的机制复现。

几何为近似（尺寸取自参考资产的包围盒），本实验只比较穿透判定，不比较 IoU。

## 对比协议（执行会话执行）

1. `python tools/phase3_collider_exp/make_programs.py` 生成程序（幂等）。
2. 对每个程序：`p2s build` → `p2s export --anchored` → `p2s validate`。
   用 `--anchored` 排除自由落体的稳态噪声，聚焦穿透问题。
3. 记录每个程序的 `rest_overlap` 与 `collision` finding 数量、最大穿透深度。
   `closure_gap` 与 `travel_leaves_parent` 对腔内活动件是预期现象（Phase 1 的门禁
   按把手/贴合件设计），**不计入对比**，单独列出。
4. 预期结果（设计会话已预跑，供核对）：

   | 物体 | wallboard | solid（CoACD） | convex（粗凸包） |
   | :--- | :--- | :--- | :--- |
   | organizer | 0 穿透（仅行程/间隙类） | 0 穿透 | 186 collision + 2 rest_overlap |
   | caddy | 0 穿透 | 0 穿透 | 93 collision + 1 rest_overlap |
   | safe | 0 | 0 | 0（内部隔板间隙大，预期不触发） |
   | cabinet_bifold | 0 | 0 | 0（同上） |
   | speaker | 0 | 0 | 0（外部控制件，不进空腔） |

5. 结论写入 `docs/phase3/collider_strategy.md`：
   - 粗凸包代理（数据集式）必然填满内腔，腔内活动件静止与运动都会穿透——
     Phase 1 看到的问题其实在这一层；
   - 整壳写法在本管线的 CoACD 分解下内腔可用（紧间隙 5 mm 的活动件也干净）；
   - 壁板式在三种情况下都稳，仍是推荐默认写法；`contact_exempt` 只用于设计贴合。

注意：validate 容差 `penetration_tol_m = 2 mm`（Phase 1 默认）。
