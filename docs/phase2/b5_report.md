# Phase 2 · B5 逐程序结果

证据：gt；种子：[0, 1, 2, 3, 4]；程序数：20

| program | Framed (min/median/max) | IoU 全过 | 找回种子 | 未找回常量（相对误差，最差种子） | 被排除常量（相对误差，最差种子） | 排除占比 |
| :--- | :--- | :--- | ---: | :--- | :--- | ---: |
| bottle_cylinder | 0.8616 / 0.9823 / 0.9856 | yes | 4/5 | R 21% | neck_h 18%, neck_r 14% | 45% |
| bowl_revolve | 0.8625 / 0.9860 / 0.9887 | yes | 3/5 | r_base 22%, r_bottom 14%, r_inner 11%, r_rim 17% | r_bottom 10%, r_in 18%, r_inner 2%, r_rim 11%, z_floor 98%, z_mid 21% | 57% |
| clasped_lid_box | 0.9095 / 0.9410 / 0.9707 | yes | 4/5 | t 13% | t 17% | 20% |
| double_door_cabinet | 0.9713 / 0.9820 / 0.9856 | yes | 5/5 | — | t 7% | 25% |
| drawer_cabinet | 0.9752 / 0.9752 / 0.9853 | yes | 5/5 | — | drawer_h 2%, drawer_z 1%, t 7%, travel 13% | 57% |
| hinged_lid_box | 0.9417 / 0.9690 / 0.9727 | yes | 5/5 | — | t 8% | 20% |
| knob_continuous | 0.9269 / 0.9477 / 0.9894 | yes | 5/5 | — | knob_h 34%, knob_r 28% | 40% |
| laptop | 0.9443 / 0.9474 / 0.9509 | yes | 3/5 | base_t 12% | base_t 13%, screen_t 22% | 32% |
| microwave | 0.9346 / 0.9702 / 0.9750 | yes | 5/5 | — | door_t 28% | 25% |
| perforated_extrude | 0.9261 / 0.9693 / 0.9890 | yes | 5/5 | — | hole_half 76%, thickness 6% | 27% |
| piston | 0.8330 / 0.9227 / 0.9491 | yes | 3/5 | guide_l 16%, guide_w 17% | rod_h 11%, rod_w 19%, travel 15% | 27% |
| rigid_box | 0.9579 / 0.9754 / 0.9912 | yes | 5/5 | — | — | 0% |
| rounded_box_case | 0.9491 / 0.9728 / 0.9920 | yes | 5/5 | — | radius 27% | 20% |
| single_door_cabinet | 0.8693 / 0.9653 / 0.9900 | yes | 5/5 | — | t 30% | 25% |
| sliding_door | 0.9810 / 0.9876 / 0.9884 | yes | 5/5 | — | D 1%, door_t 19% | 40% |
| sliding_lid_box | 0.9478 / 0.9893 / 0.9903 | yes | 5/5 | — | lid_t 5% | 15% |
| telescopic_slide | 0.9639 / 0.9666 / 0.9693 | yes | 5/5 | — | rail1_h 3%, rail1_l 0%, rail1_w 1%, rail2_h 2%, rail2_l 0%, rail2_w 3%, travel 19% | 64% |
| thin_sheet | 0.8668 / 0.8668 / 0.8783 | yes | 5/5 | — | — | 0% |
| three_drawer_cabinet | 0.9562 / 0.9908 / 0.9941 | yes | 5/5 | — | drawer_h 1%, t 5%, travel 17% | 47% |
| toolbox | 0.9382 / 0.9754 / 0.9777 | yes | 5/5 | — | drawer_h 2%, lid_t 15%, travel 17% | 47% |

- Framed IoU 达标 20/20；参数找回达标 17/20；用时中位数 23.5195 s，最大 28.016 s
- 初始处判弱、正确参数处可识别的常量（需人工复核）：D, door_t, hole_half, r_rim, thickness
