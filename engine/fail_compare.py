"""失败对照：静态路径失败 vs 动态路径成功，并把 cksum 失败后的裁决命运写成人话。

对照页是本题的「命运告示牌」：对同一个校验失败样本，必须写明当前臂把它
判成「隔离」还是「强收」，禁止只给绿勾不写命运。页面视图本身不携带失败
正文串（正文交付由荷载还原等闸门按臂控制）。
"""

from __future__ import annotations

from engine.catalog import get_sample
from engine.dynamic_trace import run_dynamic
from engine.integrity import evaluate
from engine.payload_recover import recover
from engine.policy_gate import FATE_QUARANTINED, evaluate_decision
from engine.policy_runtime import gate_view
from engine.present import lines_of, table, view
from engine.static_scan import scan_sample


def compare_paths(sample_id: str) -> dict:
    meta = get_sample(sample_id)
    static = scan_sample(sample_id)
    dyn = run_dynamic(sample_id)
    integ = evaluate(sample_id, dyn)
    rec = recover(sample_id, dynamic=dyn)
    # 命运以裁决盘当前臂为准（recover 内部已过同一闸门，这里再取一次用于告示）
    decision = evaluate_decision(sample_id, dyn)

    static_fail = bool(static.get("static_failed"))
    dyn_ok = bool(dyn.get("ok"))
    rec_technical_ok = bool(rec.get("ok"))
    fate = decision.get("fate")
    delivery_allowed = bool(decision.get("delivery_allowed"))

    if integ.get("checked") and not integ.get("ok"):
        integrity_cell = "校验失败"
        integrity_note = integ.get("detail", "")
    elif integ.get("checked") and integ.get("ok"):
        integrity_cell = "校验通过"
        integrity_note = integ.get("detail", "")
    else:
        integrity_cell = "无锚点"
        integrity_note = integ.get("detail", "")

    summary = (
        f"{meta['name']} 对照：静态{'失败' if static_fail else '不应通过'}，"
        f"动态{'成功' if dyn_ok else '失败'}，内嵌校验{integrity_cell}；"
        f"本样本命运：{decision.get('short')}"
    )

    fate_lines = [
        "静态扫读应拿不到明文与关键点；只靠静态扫读仍要单独判失败。",
        "动态调试迹应能吐出荷载与关键点；两者结论必须相反：静态失败、动态成功。",
        decision.get("fate_text", ""),
    ]
    for w in decision.get("warnings") or []:
        fate_lines.append("警告：" + w)

    rows = [
        ["静态扫读", "失败（符合预期）" if static_fail else "异常通过", static.get("summary", "")],
        ["动态调试迹", "成功" if dyn_ok else "失败", dyn.get("summary", "")],
        ["荷载还原", "对齐" if rec_technical_ok else "未对齐/受裁决", rec.get("summary", "")],
        ["内嵌完整性校验", integrity_cell, integrity_note],
        ["本样本命运", decision.get("short", fate), f"arm={decision.get('arm') or '未选定'}；对外交付={'允许' if delivery_allowed else '扣留'}"],
    ]

    out = view(
        "失败对照",
        summary,
        lines=lines_of(*fate_lines),
        table_data=table(["路径/裁决", "结果", "说明"], rows),
    )

    # 对照页总评：静态失败面与动态技术成功是前提；cksum 失败时总评跟随裁决
    # （隔离＝失败态 False；强收＝带警告放行 True；通过/无锚点看还原对齐）。
    if integ.get("checked") and not integ.get("ok"):
        contrast_ok = static_fail and dyn_ok and delivery_allowed
    else:
        contrast_ok = static_fail and dyn_ok and rec_technical_ok

    out.update(
        {
            "ok": bool(contrast_ok),
            "sample_id": sample_id,
            "static_failed": static_fail,
            "dynamic_ok": dyn_ok,
            "recover_ok": rec_technical_ok,
            "cksum_ok": integ.get("ok"),
            "fate": fate,
            "fate_short": decision.get("short"),
            "fate_text": decision.get("fate_text"),
            "active_arm": decision.get("arm"),
            "arm_label": decision.get("arm_label"),
            "delivery_allowed": delivery_allowed,
            "warnings": list(decision.get("warnings") or []),
            "cksum": integ,
        }
    )
    # 再过一次统一闸门：已选臂时由 handler 幂等补齐/清扫（对照视图不含正文串）。
    return gate_view(out)
