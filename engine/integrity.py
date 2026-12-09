"""内嵌完整性校验：解析样本迹里的 CKSUM 行，并用期望锚点复核动态正文。

两条证据来源：
1. 样本二进制自己写出的 ``CKSUM algo=.. expect=.. got=.. match=..`` 迹行
   （校验值内嵌在样本里，是本题的主权威）；
2. ``samples/expected/<id>.json`` 里的 ``integrity.expect`` 锚点，
   供合成故障束 / 旧二进制等没有 CKSUM 行的场景复核。

本模块只做纯判定，不读裁决盘、不做交付改写。
"""

from __future__ import annotations

import zlib
from typing import Any

from engine.catalog import load_expected

ALGO_CRC32 = "crc32"


def checksum(algo: str, data: str | bytes) -> str:
    if isinstance(data, str):
        data = data.encode("utf-8")
    if algo == ALGO_CRC32:
        return f"{zlib.crc32(data) & 0xFFFFFFFF:08x}"
    raise ValueError(f"unsupported checksum algo: {algo}")


def parse_cksum_line(text: str) -> dict[str, Any] | None:
    """解析 ``algo=crc32 expect=.. got=.. match=0`` 形式的 CKSUM 载荷。"""
    tokens: dict[str, str] = {}
    for tok in text.split():
        if "=" in tok:
            k, v = tok.split("=", 1)
            tokens[k] = v
    if not tokens.get("expect") and not tokens.get("got"):
        return None
    match_raw = tokens.get("match")
    match = int(match_raw) if match_raw and match_raw.lstrip("-").isdigit() else None
    return {
        "algo": tokens.get("algo", ALGO_CRC32),
        "expect": tokens.get("expect"),
        "got": tokens.get("got"),
        "match": match,
    }


def _evidence_from_bundle(bundle: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(bundle, dict):
        return None
    ck = bundle.get("cksum")
    if not isinstance(ck, dict):
        nested = bundle.get("dynamic")
        if isinstance(nested, dict):
            ck = nested.get("cksum")
    if not isinstance(ck, dict):
        return None
    # 已经是 normalize 过的判定结果
    if ck.get("checked") is True and ("ok" in ck):
        return dict(ck)
    if ck.get("expect") or ck.get("got"):
        return ck
    return None


def evaluate(
    sample_id: str,
    bundle: dict[str, Any] | None = None,
    payload: str | None = None,
) -> dict[str, Any]:
    """返回统一的完整性判定。

    字段：present/checked/ok/algo/expect/got/source/detail。
    ``checked=False`` 表示该样本没有任何内嵌校验锚点，出门纪律照旧。
    """
    empty: dict[str, Any] = {
        "present": False,
        "checked": False,
        "ok": None,
        "algo": ALGO_CRC32,
        "expect": None,
        "got": None,
        "source": None,
        "detail": "未发现内嵌完整性锚点（无 CKSUM 迹行且 expected.integrity 缺省）",
    }

    raw = _evidence_from_bundle(bundle)
    if raw is not None and raw.get("checked") is True:
        return raw

    if raw is not None and (raw.get("expect") or raw.get("got")):
        algo = raw.get("algo") or ALGO_CRC32
        expect = raw.get("expect")
        got = raw.get("got")
        if raw.get("match") is not None:
            ok = bool(raw["match"])
        elif expect and got:
            ok = str(expect).lower() == str(got).lower()
        else:
            ok = None
        return {
            "present": True,
            "checked": True,
            "ok": ok,
            "algo": algo,
            "expect": expect,
            "got": got,
            "source": "embedded-trace",
            "detail": (
                f"样本内嵌 {algo}：期望 {expect}，实算 {got}，"
                f"{'一致（校验通过）' if ok else '不一致（校验失败）'}"
            ),
        }

    expected = load_expected(sample_id) if sample_id else {}
    anchor = expected.get("integrity") or {}
    expect = anchor.get("expect")
    algo = anchor.get("algo") or ALGO_CRC32

    body = payload
    if body is None and isinstance(bundle, dict):
        cand = bundle.get("payload")
        if not isinstance(cand, str):
            # 关键点视图的 got 是列表，不是正文；只认真正的字符串正文
            cand = bundle.get("got")
        body = cand if isinstance(cand, str) else ""
    if not isinstance(body, str):
        body = ""
    body = body.strip()

    if expect and body:
        got = checksum(algo, body)
        ok = str(expect).lower() == got.lower()
        return {
            "present": True,
            "checked": True,
            "ok": ok,
            "algo": algo,
            "expect": str(expect),
            "got": got,
            "source": "expected-manifest",
            "detail": (
                f"按期望锚点复核 {algo}：期望 {expect}，动态正文实算 {got}，"
                f"{'一致（校验通过）' if ok else '不一致（校验失败）'}"
            ),
        }

    if expect and not body:
        return {
            **empty,
            "present": True,
            "algo": algo,
            "expect": str(expect),
            "source": "expected-manifest",
            "detail": f"存在 {algo} 期望锚点 {expect}，但本轮没有可复核的动态正文",
        }

    return empty
