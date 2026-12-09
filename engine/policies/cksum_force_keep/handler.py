"""裁决臂 cksum_force_keep（强收原文）。

内嵌完整性校验失败时，强行收下动态拼出的原文作为交付正文，校验失败只记
警告；关键点仍跟动态原文对读。校验通过的样本不受影响，出门纪律照旧。
"""

from __future__ import annotations

from typing import Any

from engine.policy_gate import FORCE_KEEP_ARM, apply_arm

ARM = FORCE_KEEP_ARM
LABEL = "强收原文"


def apply(bundle: dict[str, Any]) -> dict[str, Any]:
    return apply_arm(bundle, ARM, LABEL)
