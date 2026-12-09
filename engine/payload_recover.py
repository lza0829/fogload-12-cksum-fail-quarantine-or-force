"""荷载还原：从动态迹拼出正文，并与期望对读。

裁决盘选定后，还原视图会过当前臂的完整性闸门：
- cksum 通过 / 无锚点：正常给出还原正文；
- cksum 失败 + 隔离臂：正文串从视图与嵌套束中抹除，只留隔离失败态；
- cksum 失败 + 强收臂：保留动态原文作为交付正文，附带警告与命运说明。
"""

from __future__ import annotations

from engine.catalog import get_sample, load_expected
from engine.dynamic_trace import run_dynamic
from engine.policy_runtime import gate_view
from engine.present import lines_of, table, view


def recover(sample_id: str, dynamic: dict | None = None) -> dict:
    meta = get_sample(sample_id)
    expected = load_expected(sample_id)
    dyn = dynamic if dynamic is not None else run_dynamic(sample_id)
    got = (dyn.get("payload") or "").strip()
    want = (expected.get("payload_text") or "").strip()
    match = bool(got) and got == want

    summary = (
        f"{meta['name']} 荷载还原{'一致' if match else '不一致'}；"
        f"得到长度 {len(got)}，期望长度 {len(want)}"
    )
    out = view(
        "荷载还原",
        summary,
        lines=lines_of(
            f"还原正文：{got or '（空）'}",
            f"期望正文：{want or '（空）'}",
            "来源：动态调试迹中的 PAYLOAD 行",
        ),
        table_data=table(
            ["项", "内容"],
            [
                ["样本", meta["name"]],
                ["是否一致", "是" if match else "否"],
                ["动态阶段数", str(len(dyn.get("events") or []))],
            ],
        ),
    )
    out.update({"ok": match, "sample_id": sample_id, "got": got, "want": want, "dynamic": dyn, "policy_applied": False, "active_arm": None})
    return gate_view(out)
