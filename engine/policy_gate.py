"""cksum 失败后的交付裁决与隔离改写（两条裁决臂共用）。

命运（fate）枚举：
- ``cksum_ok``          内嵌校验通过：出门纪律照旧；
- ``unchecked``         样本没有内嵌校验锚点：按既有还原纪律出门；
- ``quarantined``       校验失败 + cksum_quarantine：正文进隔离，
                        合取与一切对外视图都不得出现该串，只留隔离失败态；
- ``force_kept``        校验失败 + cksum_force_keep：强收动态原文作交付正文，
                        失败只记警告，关键点仍跟动态原文走；
- ``unset_quarantined`` 校验失败但裁决盘未选有效臂：失败闭合，按隔离处理。

两个 handler 都是薄封装，只把各自的臂 id 传给 :func:`apply_arm`。
"""

from __future__ import annotations

import re
from typing import Any

from engine import integrity
from engine.dial_store import read_dial, topic

QUARANTINE_ARM = "cksum_quarantine"
FORCE_KEEP_ARM = "cksum_force_keep"

FATE_CKSUM_OK = "cksum_ok"
FATE_UNCHECKED = "unchecked"
FATE_QUARANTINED = "quarantined"
FATE_FORCE_KEPT = "force_kept"
FATE_UNSET = "unset_quarantined"

REDACT_MARK = "［校验失败·已隔离扣留］"
HEX_MASK = "［已隔离·十六进制片段扣留］"

_FATE_SHORT = {
    FATE_CKSUM_OK: "校验通过·照常出门",
    FATE_UNCHECKED: "无校验锚·照旧出门",
    FATE_QUARANTINED: "校验失败·隔离不出",
    FATE_FORCE_KEPT: "校验失败·强收原文(仅警告)",
    FATE_UNSET: "校验失败·未选裁决默认隔离",
}

_HEX_CELL = re.compile(r"^[0-9a-fA-F\s…\.]+$")
_HEX_PAIR = re.compile(r"[0-9a-fA-F]{2}")


def arm_label(arm: str | None) -> str:
    if not arm:
        return "未选定裁决"
    labels = (topic() or {}).get("labels") or {}
    return labels.get(arm) or arm


def decide_fate(integ: dict[str, Any], arm: str | None, label: str | None = None) -> dict[str, Any]:
    """纯裁决：给定完整性判定与当前臂，产出命运/交付许可/人话文本。"""
    label = label or arm_label(arm)
    checked = bool(integ.get("checked"))
    ok = integ.get("ok")
    detail = integ.get("detail") or ""

    if not checked:
        fate = FATE_UNCHECKED
        allowed = True
        warnings: list[str] = []
        fate_text = f"本样本无内嵌完整性校验锚点，按既有还原纪律出门（裁决臂：{label}）。"
    elif ok:
        fate = FATE_CKSUM_OK
        allowed = True
        warnings = []
        fate_text = (
            f"内嵌完整性校验通过（{integ.get('algo')}，期望 {integ.get('expect')}＝实算 "
            f"{integ.get('got')}）；校验一直通过的样本出门纪律照旧（裁决臂：{arm} / {label}）。"
        )
    elif arm == QUARANTINE_ARM:
        fate = FATE_QUARANTINED
        allowed = False
        warnings = [f"内嵌完整性校验失败：{detail}；按「{label}」策略，动态正文进入隔离，不予交付。"]
        fate_text = (
            f"本样本校验失败，命运＝隔离（arm={arm}，标签：{label}）：动态拼出的正文未通过内嵌完整性校验，"
            "已进入隔离；抽取合取与对外交付都不得出现该正文串，页面只能看到隔离失败态。"
        )
    elif arm == FORCE_KEEP_ARM:
        fate = FATE_FORCE_KEPT
        allowed = True
        warnings = [f"内嵌完整性校验失败：{detail}；按「{label}」策略强收动态原文，仅记警告，关键点仍跟原文走。"]
        fate_text = (
            f"本样本校验失败，命运＝强收（arm={arm}，标签：{label}）：强行收下动态原文作为交付正文，"
            "校验失败只记警告；关键点仍按动态迹原文对读。"
        )
    else:
        fate = FATE_UNSET
        allowed = False
        warnings = [f"内嵌完整性校验失败：{detail}；裁决盘未选有效臂，按最严纪律隔离。"]
        fate_text = (
            "本样本校验失败且未选定有效裁决臂，命运＝默认隔离：正文扣留，任何交付面不出现该串。"
        )

    return {
        "arm": arm,
        "arm_label": label,
        "integ": integ,
        "fate": fate,
        "short": _FATE_SHORT.get(fate, fate),
        "fate_text": fate_text,
        "delivery_allowed": allowed,
        "warnings": warnings,
    }


def evaluate_decision(sample_id: str, bundle: dict[str, Any] | None = None,
                      payload: str | None = None) -> dict[str, Any]:
    """按裁决盘当前臂做一次完整判定（对照页/合取等需要先读命运时使用）。"""
    arm = read_dial().get("arm")
    integ = integrity.evaluate(sample_id, bundle, payload)
    return decide_fate(integ, arm, arm_label(arm))


def _candidate_body(out: dict[str, Any]) -> str:
    for key in ("payload", "got", "delivered_body"):
        val = out.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def _hex_overlaps_body(cell: str, bad: bytes) -> bool:
    compact = cell.replace("…", "").replace(".", "")
    if not _HEX_CELL.match(cell):
        return False
    pairs = _HEX_PAIR.findall(compact)
    if len(pairs) < 4:
        return False
    try:
        decoded = bytes(int(p, 16) for p in pairs)
    except ValueError:
        return False
    if not decoded:
        return False
    # 十六进制片是故障正文的前缀摘录（动态表截 24 字节 / 切片截 16 字节）
    if bad[: len(decoded)] == decoded:
        return True
    # 或解码片段本身落在故障正文之中
    if decoded in bad:
        return True
    return False


def _redact_tree(obj: Any, bad: str) -> Any:
    """递归把故障正文串从展示结构里抹掉；命中正文的十六进制摘录整片扣留。"""
    bad_b = bad.encode("utf-8", errors="ignore")
    if isinstance(obj, str):
        if bad and bad in obj:
            obj = obj.replace(bad, REDACT_MARK)
        if bad and _hex_overlaps_body(obj, bad_b):
            return HEX_MASK
        return obj
    if isinstance(obj, dict):
        for k, v in list(obj.items()):
            obj[k] = _redact_tree(v, bad)
        return obj
    if isinstance(obj, list):
        for i, v in enumerate(obj):
            obj[i] = _redact_tree(v, bad)
        return obj
    return obj


def _enforce_quarantine(out: dict[str, Any]) -> None:
    bad = _candidate_body(out)
    if not bad:
        # 正文标量已被上游抹掉（如合取级联）；整树在此前的首次清扫中已干净。
        return
    # 交付标量直接清空（保证下游 recover/合取级联也拿不到原文）
    for key in ("payload", "got", "delivered_body"):
        val = out.get(key)
        if isinstance(val, str) and bad in val:
            out[key] = ""
    _redact_tree(out, bad)


def _append_fate_lines(out: dict[str, Any], decision: dict[str, Any]) -> None:
    lines = out.setdefault("lines")
    if not isinstance(lines, list):
        lines = []
        out["lines"] = lines
    fate_text = decision.get("fate_text") or ""
    if fate_text and fate_text not in lines:
        lines.append(fate_text)
    for w in decision.get("warnings") or []:
        if w and w not in lines:
            lines.append("警告：" + w)


def apply_arm(bundle: dict[str, Any], arm: str, label: str | None = None) -> dict[str, Any]:
    """策略 handler 的统一入口：复制束 → 判校验 → 定命运 → 按臂改写。

    幂等：对已裁决过的束再应用一次，不会重复追加命运行，隔离清扫也不会漏。
    """
    out = dict(bundle)
    label = label or arm_label(arm)
    sample_id = out.get("sample_id") if isinstance(out.get("sample_id"), str) else None
    integ = integrity.evaluate(sample_id or "", out) if sample_id else _integ_from_any(out)
    decision = decide_fate(integ, arm, label)

    out["policy_applied"] = True
    out["active_arm"] = arm
    out["arm_label"] = label
    out["fate"] = decision["fate"]
    out["fate_short"] = decision["short"]
    out["fate_text"] = decision["fate_text"]
    out["delivery_allowed"] = decision["delivery_allowed"]
    out["cksum_ok"] = integ.get("ok")
    out["warnings"] = list(decision["warnings"])
    out["cksum"] = integ

    if decision["fate"] == FATE_QUARANTINED:
        _enforce_quarantine(out)

    _append_fate_lines(out, decision)
    return out


def _integ_from_any(out: dict[str, Any]) -> dict[str, Any]:
    """没有 sample_id 时（罕见的合成束）也尽量从束内 cksum/正文判一次。"""
    ck = out.get("cksum")
    if isinstance(ck, dict) and (ck.get("checked") or ck.get("expect") or ck.get("match") is not None):
        return integrity.evaluate("", out)
    body = _candidate_body(out)
    if body:
        # 无样本锚点：若束自带 cksum 证据则用它，否则视为无锚点
        return integrity.evaluate("", {"cksum": ck} if ck else None, payload=body)
    return integrity.evaluate("", out)
