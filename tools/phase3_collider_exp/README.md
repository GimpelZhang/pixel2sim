# P4 碰撞体策略对比实验（设计会话产出）

目的：验证「壁板式建模」相对「整壳减内腔」在父子 Link 穿透门禁上的收益，
为 `docs/phase3/collider_strategy.md`（执行会话撰写）提供数据。

## 程序对

`make_programs.py` 生成 5 个物体 × 2 种写法，共 10 个程序（本目录）：

| 物体 | 来源参考资产 | 空腔 | 活动 Link |
| :--- | :--- | :--- | :--- |
| cabinet_bifold | fur_bifold_storage_cabinet | 柜体内腔 | 两扇外开门 |
| safe | safety_compact_security_safe | 箱体内腔 | 外开门 |
| caddy | bath_movable_shower_caddy | U 形托架 | 滑出托盘 |
| organizer | fur_swivel_drawer_organizer | 框架内腔 | 两个内抽屉（旋转拉出） |
| speaker | aud_stationary_powered_speaker | 壳体内腔 | 前面板旋钮 |

- `wallboard_<name>.py`：空心件由壁板 box 拼装（前后开口按物体；speaker 带前面板）。
- `solid_<name>.py`：同一空心件写成一次 `extrude` 外轮廓 + 矩形内孔（整壳式）。
- 两版的活动 Link 与关节完全相同（生成器保证），差异只在 body 的构造。

几何为近似（尺寸取自参考资产的包围盒），本实验只比较穿透判定，不比较 IoU。

## 对比协议（执行会话执行）

1. `python tools/phase3_collider_exp/make_programs.py` 生成程序（幂等）。
2. 对每个程序：`p2s build` → `p2s export` → `p2s validate`（单物体门禁）。
3. 记录每个程序的 `rest_overlap` 与 `collision` finding 数量、最大穿透深度、
   以及 `geometry_changed`（导出修复）的发生情况。
4. 判定：wallboard 版本的穿透 finding 应为 0 或显著少于 solid 版本；
   solid 版本若因整壳碰撞体填满内腔而穿透，即证实指南 §2 的规则。
5. 结果写入 `docs/phase3/collider_strategy.md`，含逐物体表格与结论。

注意：validate 的容差为 `penetration_tol_m = 2 mm`（Phase 1 默认）。
