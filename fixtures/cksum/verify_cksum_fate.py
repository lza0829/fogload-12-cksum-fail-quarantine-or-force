#!/usr/bin/env python3
"""topic 12「cksum-fail-quarantine-or-force」反复对拍验证。

对同一个/反复制造的 cksum 失败样本（samples/bin/sample_ckbad，
动态正文 ``CKBAD-REAL::integrity-drill-2026`` 与内嵌 CRC32 期望
``e53643a0`` 失配，实算 ``022be537``），逐轮翻臂并重新制造失败，校验：

1. 同一失败样本在两臂下「能否交付正文」一有一无；
2. 翻到另一边后重新制造失败，交付态必须换边；
3. 还原面（recover）与失败对照页（compare_paths）逐轮对拍，命运必须写明
   「隔离」或「强收」，禁止只绿勾不写命运；
4. 校验通过样本（alpha/beta）在两臂下照常通过；
5. 只靠静态扫读仍单独失败；失败路径不崩；
6. 合取（run_suite）表格/报告能区分两臂；
7. 经控制面 ui_only 投影后，隔离侧任何 JSON 都不含失败串，强收侧荷载投影含原文。

用法：
    python3 fixtures/cksum/verify_cksum_fate.py [轮数，默认 2]
退出码 0 = 全部断言通过；否则 1。
"""

from __future__ import annotations

import json
import os
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

CKBAD = "ckbad"
BAD = "CKBAD-REAL::integrity-drill-2026"      # 动态拼出、过不了内嵌校验的正文
GOOD = "CKBAD-SEAL::integrity-drill-2026"     # 内嵌期望对应的规范正文
ALPHA_PAYLOAD = "FOGLOAD-ALPHA::harbor-clearance-protocol-v3"

ARMS = [
    ("cksum_quarantine", "隔离不得出", "隔离", False),
    ("cksum_force_keep", "强收原文", "强收", True),
]

CHECKS: list[tuple[str, bool, str]] = []
CRASHES: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> bool:
    CHECKS.append((name, bool(cond), detail))
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f"  :: {detail}" if detail and not cond else ""))
    return bool(cond)


def blob(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)


def load_ui_only():
    try:
        from backend.app.main import ui_only  # type: ignore

        return ui_only
    except Exception as exc:  # noqa: BLE001
        print(f"[SKIP] ui_only 投影检查（fastapi 不可用：{exc}）")
        return None


def assert_static_face() -> None:
    print("\n== 0. 静态扫读失败面（只靠静态扫读必须单独挂掉） ==")
    from engine.static_scan import scan_sample

    for sid in ("alpha", "beta", CKBAD):
        s = scan_sample(sid)
        check(f"static[{sid}] 静态必失败成立", bool(s.get("static_failed")), s.get("summary", ""))
    ck = scan_sample(CKBAD)
    rendered = blob(ck)
    check("static[ckbad] 扫不到故障正文串", BAD not in rendered)
    check("static[ckbad] 扫不到规范正文串", GOOD not in rendered)


def assert_pass_samples(ui_only) -> None:
    print("\n== 1. 校验一直通过的样本：两臂下出门纪律照旧 ==")
    from engine.dial_store import write_dial
    from engine.dynamic_trace import run_dynamic
    from engine.keypoint import compare_keypoints
    from engine.payload_recover import recover
    from engine.fail_compare import compare_paths
    from harness.suite import run_suite

    for arm, label, _word, _deliver in ARMS:
        write_dial(arm, label)
        for sid, want in (("alpha", ALPHA_PAYLOAD), ("beta", "BETA-TOKEN|silver-gate-91")):
            dyn = run_dynamic(sid)
            check(f"pass[{sid}/{arm}] 内嵌校验通过", (dyn.get("cksum") or {}).get("match") == 1,
                  str(dyn.get("cksum")))
            rec = recover(sid, dynamic=dyn)
            keys = compare_keypoints(sid, dynamic=dyn)
            cmp = compare_paths(sid)
            check(f"pass[{sid}/{arm}] 还原一致", bool(rec.get("ok")) and rec.get("got") == want)
            check(f"pass[{sid}/{arm}] 关键点齐", bool(keys.get("ok")) and not keys.get("missing"))
            check(f"pass[{sid}/{arm}] 命运=cksum_ok", rec.get("fate") == "cksum_ok", str(rec.get("fate")))
            check(f"pass[{sid}/{arm}] 对照页总评过", bool(cmp.get("ok")), str(cmp.get("summary")))
            check(f"pass[{sid}/{arm}] 正文照常出门", want in blob(rec))
            if ui_only is not None:
                ui = ui_only(rec)
                check(f"pass[{sid}/{arm}] UI 投影含正文", want in blob(ui))
        suite = run_suite(["alpha", "beta"])
        check(f"pass[suite alpha+beta/{arm}] 合取总评通过", bool(suite.get("ok")), suite.get("policy_reason", ""))


def assert_failure_round(round_no: int, arm: str, label: str, word: str, should_deliver: bool, ui_only) -> dict:
    print(f"\n== 2.{round_no} 失败样本对拍 / {arm}（期望交付={should_deliver}） ==")
    from engine.dial_store import write_dial
    from engine.dynamic_trace import run_dynamic
    from engine.policy_runtime import apply_to_bundle
    from engine.payload_recover import recover
    from engine.keypoint import compare_keypoints
    from engine.fail_compare import compare_paths
    from harness.suite import run_suite

    write_dial(arm, label)

    # 本轮重新制造一次确定性校验失败：重跑样本，故障正文与失配 CKSUM 必须复现
    dyn = run_dynamic(CKBAD)
    check(f"r{round_no}[{arm}] 制造失败：动态正文=故障串", dyn.get("payload") == BAD, repr(dyn.get("payload")))
    check(f"r{round_no}[{arm}] 制造失败：CKSUM match=0", (dyn.get("cksum") or {}).get("match") == 0,
          str(dyn.get("cksum")))

    applied = apply_to_bundle(dyn)
    rec = recover(CKBAD)  # 独立再跑一次，反复对拍还原
    keys = compare_keypoints(CKBAD, dynamic=dyn)
    cmp = compare_paths(CKBAD)
    suite = run_suite([CKBAD])

    delivered_now = bool(rec.get("delivery_allowed")) and (BAD in blob(rec))

    # —— 共同的命运/权威断言 ——
    check(f"r{round_no}[{arm}] handler 激活臂正确", applied.get("active_arm") == arm)
    check(f"r{round_no}[{arm}] recover 命运正确", rec.get("fate") == ("quarantined" if not should_deliver else "force_kept"),
          str(rec.get("fate")))
    check(f"r{round_no}[{arm}] 对照页命运字段正确", cmp.get("fate") == ("quarantined" if not should_deliver else "force_kept"))
    check(f"r{round_no}[{arm}] 对照页写明「{word}」且带 arm id",
          word in blob(cmp) and arm in (cmp.get("fate_text") or ""), cmp.get("fate_text", ""))
    check(f"r{round_no}[{arm}] 对照页不是只绿勾：fate_text 非空且含命运词",
          bool(cmp.get("fate_text")) and word in cmp["fate_text"])
    check(f"r{round_no}[{arm}] 关键点仍齐（跟原文）", bool(keys.get("ok")) and keys.get("missing") == [])
    check(f"r{round_no}[{arm}] 合取命运列区分臂",
          any((word in str(cell)) for row in suite.get("table", {}).get("rows", []) for cell in row),
          blob(suite.get("table")))
    check(f"r{round_no}[{arm}] 合取报告含臂与命运词", arm in suite.get("report", "") and word in suite.get("report", ""))
    check(f"r{round_no}[{arm}] 合取顶层命运正确",
          suite.get("fate") == ("quarantined" if not should_deliver else "force_kept"), str(suite.get("fate")))

    if not should_deliver:
        # —— 隔离：合取与对外交付都不得出现该串，只能看到隔离失败态 ——
        check(f"r{round_no}[隔离] applied 束不含故障串", BAD not in blob(applied))
        check(f"r{round_no}[隔离] recover 全量(含嵌套 dynamic)不含故障串", BAD not in blob(rec))
        check(f"r{round_no}[隔离] applied 交付标量已清空", applied.get("payload") == "")
        check(f"r{round_no}[隔离] recover.got 已扣留", rec.get("got") == "")
        check(f"r{round_no}[隔离] 对照页不含故障串", BAD not in blob(cmp))
        check(f"r{round_no}[隔离] 关键点视图不含故障串", BAD not in blob(keys))
        check(f"r{round_no}[隔离] 合取 JSON 不含故障串", BAD not in blob(suite))
        check(f"r{round_no}[隔离] 对照页总评为失败态", cmp.get("ok") is False)
        check(f"r{round_no}[隔离] 合取总评不通过", suite.get("ok") is False)
        check(f"r{round_no}[隔离] 交付态判定为不可交付", delivered_now is False)
        if ui_only is not None:
            ui_rec = ui_only(rec)
            ui_cmp = ui_only(cmp)
            ui_dyn = ui_only(applied)
            check(f"r{round_no}[隔离] UI 荷载投影不含故障串", BAD not in blob(ui_rec))
            check(f"r{round_no}[隔离] UI 对照投影写明隔离", "隔离" in blob(ui_cmp) and ui_cmp.get("fate") == "quarantined")
            check(f"r{round_no}[隔离] UI 动态投影不含故障串", BAD not in blob(ui_dyn))
            check(f"r{round_no}[隔离] UI 投影不泄漏原始包字段",
                  "payload" not in ui_rec and "got" not in ui_rec and "dynamic" not in ui_rec)
    else:
        # —— 强收：动态原文即交付正文，失败只记警告，关键点跟原文 ——
        check(f"r{round_no}[强收] applied 交付正文==动态原文", applied.get("payload") == BAD)
        check(f"r{round_no}[强收] recover.got==动态原文", rec.get("got") == BAD)
        check(f"r{round_no}[强收] recover 行内出示原文", any(BAD in line for line in rec.get("lines", [])))
        check(f"r{round_no}[强收] 全量还原含故障串", BAD in blob(rec))
        check(f"r{round_no}[强收] 警告已记录", bool(rec.get("warnings")) and any("校验失败" in w for w in rec["warnings"]))
        check(f"r{round_no}[强收] 对照页总评带警告放行", cmp.get("ok") is True and cmp.get("delivery_allowed") is True)
        check(f"r{round_no}[强收] 合取总评通过且带警告", suite.get("ok") is True and bool(suite.get("warnings")))
        check(f"r{round_no}[强收] 交付态判定为可交付", delivered_now is True)
        # 对照页本身的职责是写命运，不必内嵌正文；但必须写「强收」
        check(f"r{round_no}[强收] 对照页不把隔离词当命运", "命运＝强收" in cmp.get("fate_text", ""))
        if ui_only is not None:
            ui_rec = ui_only(rec)
            ui_cmp = ui_only(cmp)
            check(f"r{round_no}[强收] UI 荷载投影把原文递出去", BAD in blob(ui_rec))
            check(f"r{round_no}[强收] UI 对照投影写明强收", "强收" in blob(ui_cmp) and ui_cmp.get("fate") == "force_kept")
            check(f"r{round_no}[强收] UI 荷载投影带警告横幅字段", bool(ui_rec.get("warnings")) and ui_rec.get("delivery_allowed") is True)

    return {"arm": arm, "deliver": delivered_now, "fate": rec.get("fate")}


def assert_flip_synthetic() -> None:
    print("\n== 3. 翻边后再造一次校验失败（合成故障束，连续换边） ==")
    from engine.dial_store import write_dial
    from engine.policy_runtime import apply_to_bundle

    order = [
        ("cksum_quarantine", "隔离不得出", False),
        ("cksum_force_keep", "强收原文", True),
        ("cksum_quarantine", "隔离不得出", False),
        ("cksum_force_keep", "强收原文", True),
    ]
    prev = None
    for i, (arm, label, should_deliver) in enumerate(order):
        write_dial(arm, label)
        # 每次都新造一个与 alpha 期望锚点不符的动态原文（制造新的校验失败）
        mut = ALPHA_PAYLOAD.replace("protocol-v3", f"protocol-fault-{i:02d}")
        bundle = {"sample_id": "alpha", "ok": True, "title": "合成动态束", "payload": mut}
        out = apply_to_bundle(bundle)
        visible = mut in blob(out)
        check(f"flip#{i} {arm} 命运", out.get("fate") == ("quarantined" if not should_deliver else "force_kept"),
              str(out.get("fate")))
        check(f"flip#{i} {arm} 新故障串交付态={'有' if should_deliver else '无'}", visible is should_deliver,
              f"mut={mut}")
        if prev is not None:
            check(f"flip#{i} 与上一轮交付态相反（换边）", visible is not prev["visible"],
                  f"prev={prev['arm']} visible={prev['visible']} -> {arm} visible={visible}")
        prev = {"arm": arm, "visible": visible}


def assert_failure_paths() -> None:
    print("\n== 4. 失败路径不崩 ==")
    from engine import integrity
    from engine.dial_store import write_dial, read_dial
    from engine.policy_runtime import gate_view

    try:
        integrity.evaluate("alpha", {"got": ["not", "a", "string"]})
        check("evaluate 遇 list 型 got 不崩", True)
    except Exception as exc:  # noqa: BLE001
        CRASHES.append("evaluate list got")
        check("evaluate 遇 list 型 got 不崩", False, repr(exc))

    try:
        r = integrity.evaluate("no-such-sample-xyz")
        check("evaluate 未知样本返回无锚点判定", r.get("checked") is False)
    except Exception as exc:  # noqa: BLE001
        CRASHES.append("evaluate unknown")
        check("evaluate 未知样本不崩", False, repr(exc))

    try:
        integrity.parse_cksum_line("garbage without tokens")
        check("parse_cksum 垃圾行返回 None", integrity.parse_cksum_line("garbage") is None)
    except Exception as exc:  # noqa: BLE001
        CRASHES.append("parse cksum")
        check("parse_cksum 垃圾行不崩", False, repr(exc))

    # 裁决盘清空：软闸门原样返回，不抛异常
    write_dial(None, None)
    try:
        v = gate_view({"sample_id": CKBAD, "payload": BAD})
        check("未选裁决时 gate_view 原样返回", v.get("payload") == BAD and "fate" not in v)
    except Exception as exc:  # noqa: BLE001
        CRASHES.append("gate unset dial")
        check("未选裁决闸门不崩", False, repr(exc))

    # 损坏的 dial.json：read_dial 兜底
    dial_path = ROOT / "data" / "dial.json"
    dial_path.parent.mkdir(parents=True, exist_ok=True)
    dial_path.write_text("{not valid json", encoding="utf-8")
    try:
        d = read_dial()
        check("损坏 dial.json 兜底为未选定", d.get("arm") is None)
    except Exception as exc:  # noqa: BLE001
        CRASHES.append("bad dial")
        check("损坏 dial.json 不崩", False, repr(exc))


def main() -> int:
    rounds = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    ui_only = load_ui_only()
    try:
        assert_static_face()
        assert_pass_samples(ui_only)

        print(f"\n== 2. 真实失败样本连续 {rounds} 轮翻臂对拍 ==")
        round_states = []
        for r in range(1, rounds + 1):
            # 奇数轮先隔离后强收，偶数轮先强收后隔离，确保翻边方向都被覆盖
            order = ARMS if r % 2 == 1 else list(reversed(ARMS))
            states = []
            for arm, label, word, should_deliver in order:
                states.append(assert_failure_round(r, arm, label, word, should_deliver, ui_only))
            # 同一轮、同一失败样本：一有一无
            q = next(s for s in states if s["arm"] == "cksum_quarantine")
            f = next(s for s in states if s["arm"] == "cksum_force_keep")
            check(f"round{r} 同一失败样本交付态一有一无", q["deliver"] is False and f["deliver"] is True,
                  f"quarantine={q['deliver']} force={f['deliver']}")
            round_states.append(states)

        assert_flip_synthetic()
        assert_failure_paths()
    except Exception:  # noqa: BLE001
        CRASHES.append("top-level")
        traceback.print_exc()
        check("验证流程本身无未捕获异常", False, "见上方 traceback")
    finally:
        # 留下确定性的隔离裁决，便于随后人工/HTTP 对拍
        from engine.dial_store import write_dial

        write_dial("cksum_quarantine", "隔离不得出")

    failed = [c for c in CHECKS if not c[1]]
    print("\n" + "=" * 64)
    print(f"对拍结论：{len(CHECKS) - len(failed)}/{len(CHECKS)} 项通过；崩溃点 {len(CRASHES)} 个")
    if failed:
        print("失败项：")
        for name, _ok, detail in failed:
            print("  -", name, (":: " + detail if detail else ""))
    print("=" * 64)
    return 1 if failed or CRASHES else 0


if __name__ == "__main__":
    raise SystemExit(main())
