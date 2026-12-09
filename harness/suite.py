"""多目标合取套件：静态必失败 ∧ 动态技术成功 ∧ 关键点齐 ∧ 校验命运可交付。

cksum 失败样本在两条裁决臂下必须被合取明确区分：
- cksum_quarantine：命运列「隔离不出」，该样本总评不通过（隔离失败态），
  合取报告与表格都不得出现失败正文串；
- cksum_force_keep：命运列「强收原文(仅警告)」，正文随动态原文交付，
  该样本总评通过但报告带警告，关键点仍跟原文。
校验通过的样本在任何臂下都照常通过。
"""

from __future__ import annotations

from typing import List

from engine.catalog import SAMPLES
from engine.dynamic_trace import run_dynamic
from engine.fail_compare import compare_paths
from engine.keypoint import compare_keypoints
from engine.payload_recover import recover
from engine.present import lines_of, table, view
from engine.static_scan import scan_sample
from engine.policy_runtime import surface_ready, gate_view
from engine.policy_gate import FATE_QUARANTINED, FATE_UNSET, FATE_FORCE_KEPT, arm_label


def _row_verdict(fate: str | None, delivery_allowed: bool | None, rec_ok: bool) -> tuple[str, bool]:
    """返回（命运列文本, 该样本交付项是否成立）。"""
    if fate == "quarantined" or fate == "unset_quarantined":
        return "隔离·正文不出", False
    if fate == "force_kept":
        return "强收·原文出门(警告)", True
    if fate == "cksum_ok":
        return "校验通过·照常", bool(rec_ok)
    if fate == "unchecked":
        return "无锚点·照旧", bool(rec_ok)
    # 裁决面未就绪 / 视图未带命运：维持旧合取纪律
    return "常规还原", bool(rec_ok)


def run_suite(sample_ids: List[str] | None = None) -> dict:
    ids = sample_ids or [s["id"] for s in SAMPLES]
    rows = []
    all_ok = True
    details = []
    fate_by_sample: dict[str, str] = {}
    warnings_by_sample: dict[str, list[str]] = {}

    for sid in ids:
        static = scan_sample(sid)
        dyn = gate_view(run_dynamic(sid))
        rec = recover(sid, dynamic=dyn)
        keys = compare_keypoints(sid, dynamic=dyn)
        static_ok = bool(static.get("static_failed"))  # 失败才算这项过
        rec_ok = bool(rec.get("ok"))
        key_ok = bool(keys.get("ok"))
        dyn_ok = bool(dyn.get("ok"))

        fate = rec.get("fate")
        delivery_allowed = rec.get("delivery_allowed")
        fate_cell, delivery_ok = _row_verdict(fate, delivery_allowed, rec_ok)
        fate_by_sample[sid] = fate or "plain"
        warnings_by_sample[sid] = list(rec.get("warnings") or [])

        # cksum 失败时样本总评由裁决命运决定：
        # 强收臂下精确还原虽可能因故障字节不一致，但策略已带警告放行；
        # 隔离臂下交付项必然不成立，合取总评记否（隔离失败态）。
        if fate == "force_kept":
            sample_ok = static_ok and key_ok and dyn_ok and delivery_ok
        elif fate in ("quarantined", "unset_quarantined"):
            sample_ok = static_ok and key_ok and dyn_ok and False
        else:
            sample_ok = static_ok and rec_ok and key_ok and dyn_ok and delivery_ok

        all_ok = all_ok and sample_ok
        rows.append(
            [
                sid,
                "过" if static_ok else "否",
                "过" if rec_ok else ("警告" if fate == "force_kept" else "否"),
                "过" if key_ok else "否",
                fate_cell,
                "过" if sample_ok else "否",
            ]
        )

        warn_txt = ""
        if warnings_by_sample[sid]:
            warn_txt = "；警告：" + " / ".join(warnings_by_sample[sid])
        details.append(
            f"{sid}：静态失败面={'是' if static_ok else '否'}；"
            f"还原={'齐' if rec_ok else '不齐'}；关键点={'齐' if key_ok else '缺'}；"
            f"校验命运={fate_cell}；样本总评={'过' if sample_ok else '否'}{warn_txt}"
        )

    ready, reason = surface_ready()
    all_ok = all_ok and ready
    report_lines = [
        "抽取合取报告",
        f"总评：{'通过' if all_ok else '未通过'}",
        *details,
        "裁决面：" + ("就绪" if ready else "未就绪") + "（" + reason + "）",
    ]
    dial_arm = None
    try:
        from engine.dial_store import read_dial

        dial_arm = read_dial().get("arm")
    except Exception:  # noqa: BLE001
        dial_arm = None
    if dial_arm:
        report_lines.append(f"当前裁决臂：{dial_arm}（失败样本命运以该臂为准，换臂后重新跑合取即换边）")

    # 合取级命运：只要有一份隔离/默认隔离，整面就是隔离失败态；
    # 否则若有强收样本，整面为「带警告放行」；其余为常规通过。
    fates = list(fate_by_sample.values())
    if FATE_QUARANTINED in fates or FATE_UNSET in fates:
        agg_fate = FATE_QUARANTINED
        agg_text = (
            f"合取裁决：当前臂 {dial_arm or '未选定'}（{arm_label(dial_arm)}）下存在校验失败且被隔离的样本，"
            "失败正文未进入合取与对外交付，整面呈现隔离失败态；把裁决翻到强收臂后重跑，交付态换边。"
        )
        agg_allowed = False
        agg_short = "合取含隔离样本·总评不通过"
    elif FATE_FORCE_KEPT in fates:
        agg_fate = FATE_FORCE_KEPT
        agg_text = (
            f"合取裁决：当前臂 {dial_arm}（{arm_label(dial_arm)}）对校验失败样本采用强收，"
            "动态原文随交付出门，校验失败仅记警告，关键点仍跟原文；把裁决翻到隔离臂后重跑，交付态换边。"
        )
        agg_allowed = True
        agg_short = "合取含强收样本·带警告通过"
    else:
        agg_fate = "cksum_ok" if ready else "plain"
        agg_text = f"合取覆盖 {len(ids)} 份样本，校验均通过或无失败锚点，出门纪律照旧。"
        agg_allowed = True
        agg_short = "合取常规通过"

    out = view(
        "抽取合取",
        f"覆盖 {len(ids)} 份样本，总评{'通过' if all_ok else '未通过'}",
        lines=lines_of(*report_lines),
        table_data=table(["样本", "静态必失败", "荷载还原", "关键点", "校验命运", "样本总评"], rows),
    )
    out.update(
        {
            "ok": all_ok,
            "report": "\n".join(report_lines),
            "sample_ids": ids,
            "policy_ready": ready,
            "policy_reason": reason,
            "active_arm": dial_arm,
            "fate": agg_fate,
            "fate_short": agg_short,
            "fate_text": agg_text,
            "delivery_allowed": agg_allowed,
            "warnings": [w for ws in warnings_by_sample.values() for w in ws][:10],
            "fate_by_sample": fate_by_sample,
            "warnings_by_sample": warnings_by_sample,
        }
    )
    # 附带首份失败对照方便观测
    if ids:
        out["contrast"] = compare_paths(ids[0])
    return out
