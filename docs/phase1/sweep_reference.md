# T8 参考资产全行程扫描统计

参考资产：80 个。统计来自 `runs/phase1_reference/*/report.json`。

| finding | 条数 | 涉及资产 |
| :--- | ---: | ---: |
| rest_overlap | 477 | 73 |
| collision | 57468 | 76 |
| combined_collision | 0 | 0 |
| closure_gap | 34 | 6 |
| travel_leaves_parent | 6 | 3 |
| decomposition_poor | 0 | 0 |

最大穿透深度：0.138000 m。

参考资产自带碰撞体之间存在装配级重叠（见 `gate_calibration.md`），因此这些 finding 用于记录参考集的真实通过率，不作为 DSL 测试的门禁依据。

