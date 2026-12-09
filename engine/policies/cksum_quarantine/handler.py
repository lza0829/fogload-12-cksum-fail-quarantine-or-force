"""裁决臂 cksum_quarantine（隔离不得出）。

内嵌完整性校验失败的动态正文进入隔离：合取与对外交付都不得出现该串，
页面只能看到隔离失败态。校验通过的样本不受影响，出门纪律照旧。
"""

from __future__ import annotations

from typing import Any

from engine.policy_gate import QUARANTINE_ARM, apply_arm

ARM = QUARANTINE_ARM
LABEL = "隔离不得出"


def apply(bundle: dict[str, Any]) -> dict[str, Any]:
    return apply_arm(bundle, ARM, LABEL)
