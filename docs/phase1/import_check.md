# T3 导入器核对（参考资产）

核对 10 个资产的 Link 数、关节类型、轴、限位与 q0；结论：**通过**。

| 资产 | Link | 关节 | 差异 |
| :--- | ---: | ---: | :--- |
| aud_adjustable_loudspeaker-ddf8e3b3c2--00001 | 6 | 5 | — |
| aud_adjustable_loudspeaker-ddf8e3b3c2--00002 | 3 | 2 | — |
| aud_adjustable_loudspeaker-ddf8e3b3c2--00005 | 2 | 1 | — |
| aud_cd_player-eafbb3d319--00004 | 6 | 5 | — |
| aud_digital_piano-7e7ac65845--00001 | 62 | 61 | — |
| aud_digital_piano-7e7ac65845--00003 | 68 | 67 | — |
| aud_electronic_keyboard-18c307b1cc--00001 | 57 | 56 | — |
| aud_electronic_keyboard-18c307b1cc--00002 | 33 | 32 | — |
| aud_electronic_keyboard-18c307b1cc--00004 | 36 | 35 | — |
| aud_electronic_organ-2d2fc711c2--00001 | 46 | 45 | — |

URDF 中仅有、articulation.json 未标注的关节（URDF 为结构真值，不计为差异）：

- aud_adjustable_loudspeaker-ddf8e3b3c2--00001: left_retainer_turn__screw_translation, right_retainer_turn__screw_translation
