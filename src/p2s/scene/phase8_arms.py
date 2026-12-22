"""Phase 8 P3: four-arm ablation switches (F4).

Arms are derived mechanically from the same Agent artifacts; switch
locations are fixed in docs/phase8/protocol.md §4:

* ``fit_pose`` — ``SceneCoordinator._ensure_pose -> RealBackend.fit_pose ->
  RealBackend.fit -> optimizer.fit`` (before assembly; w/o fitting skips the
  optimizer and keeps the measurement initial pose/constants).
* ``watertight_repair`` — ``physics_export.export.export_asset(repair=...)``
  (w/o repair only disables export-time watertight repair, paper E.7).
* ``penetration_repair`` — our extra Phase 7 governance stage; default OFF
  for all four arms and only disclosed in the F5 construct note.

Selection: ``P2S_ARM`` = full | w_o_fitting | w_o_repair | w_o_both (default
full), or explicit ``P2S_DISABLE_FIT=1`` / ``P2S_DISABLE_WATERTIGHT_REPAIR=1``.
"""

from __future__ import annotations

import os

ARMS: dict[str, dict[str, bool]] = {
    "full": {"fit_pose": True, "watertight_repair": True},
    "w_o_fitting": {"fit_pose": False, "watertight_repair": True},
    "w_o_repair": {"fit_pose": True, "watertight_repair": False},
    "w_o_both": {"fit_pose": False, "watertight_repair": False},
}


def arm_name() -> str:
    name = str(os.environ.get("P2S_ARM") or "full").strip()
    return name if name in ARMS else "full"


def arm_settings() -> dict[str, bool]:
    settings = dict(ARMS[arm_name()])
    if os.environ.get("P2S_DISABLE_FIT") in ("1", "true", "True"):
        settings["fit_pose"] = False
    if os.environ.get("P2S_DISABLE_WATERTIGHT_REPAIR") in ("1", "true", "True"):
        settings["watertight_repair"] = False
    return settings


def fit_enabled() -> bool:
    return bool(arm_settings()["fit_pose"])


def watertight_repair_enabled() -> bool:
    return bool(arm_settings()["watertight_repair"])


def penetration_repair_enabled() -> bool:
    """Our extra penetration repair is OFF in all four arms by default."""
    return os.environ.get("P2S_ENABLE_PENETRATION_REPAIR") in ("1", "true", "True")
