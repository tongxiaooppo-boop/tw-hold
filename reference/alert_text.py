"""把 `freshness.run()` 的結果翻成白話警報（給「功能說明」分頁的「目前警報」區塊用）。

純函式、不 import streamlit。`result["checks"]` 順序固定：[0] 清單（bundle）、[1] 0050、[2] 006201。
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from reference import freshness

NOTE = f"休市日已排除；颱風假這類臨時休市當天可能誤報。容忍落後 {freshness.SLACK_TRADING_DAYS} 個交易日。"

_TPE = ZoneInfo("Asia/Taipei")


def _to_taipei(rebuilt_at: str | None) -> datetime | None:
    if not rebuilt_at:
        return None
    try:
        dt = datetime.fromisoformat(str(rebuilt_at).replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ZoneInfo("UTC"))
    return dt.astimezone(_TPE)


def interpret(result: dict, rebuilt_at: str | None, macro_stale: dict | None = None) -> list[dict]:
    """freshness.run() 的結果 → 白話警報清單；沒事回 []。
    每筆 {"title": str, "meaning": str, "action": str}。
    rebuilt_at＝_meta.json 的 rebuilt_at（ISO、UTC），換成台北日期後跟 result["today"] 比。"""
    out: list[dict] = []
    checks = result.get("checks") or []
    today = date.fromisoformat(result["today"])

    if checks and not checks[0].get("ok"):
        c = checks[0]
        last = c.get("last_date")
        if last is None:
            out.append({"title": "清單資料讀不到",
                        "meaning": "找不到清單的資料檔，三張清單與個股查詢可能是空的。",
                        "action": "到 tw-hold 的 Actions 看 rebuild 最近一班是不是紅的。"})
        else:
            title = f"清單資料停在 {last}，應該到 {c.get('expected')}"
            rb = _to_taipei(rebuilt_at)
            if rb is not None and rb.date() >= today - timedelta(days=1):
                out.append({"title": title,
                            "meaning": "重算昨天或今天有跑，但拿到的資料包本身是舊的，問題在上游：資料包沒有發新版。",
                            "action": "看 tw-swing 的 publish_bundle 與 daily 最近一班。"})
            else:
                when = rb.strftime("%Y-%m-%d %H:%M") if rb is not None else "未知"
                out.append({"title": title,
                            "meaning": f"重算最近沒有產出新結果（上次是 {when}）。可能是接力沒送到，或重算自己失敗。",
                            "action": "看 tw-hold 的 rebuild 最近幾班有沒有跑、是不是紅的。"})

    for idx, name, card in ((1, "0050", "上市"), (2, "006201", "上櫃")):
        if len(checks) > idx and not checks[idx].get("ok"):
            out.append({"title": f"總經導航{card}卡的 {name} 停在 {checks[idx].get('last_date') or '無資料'}",
                        "meaning": "這支大盤代理自己沒更新：抓取失敗，或新資料沒通過檢查所以保留舊的。只影響總經導航這張卡，清單不受影響。",
                        "action": "看 rebuild 裡『市場代理快照』那兩步的紀錄。"})

    if macro_stale:
        items = list(macro_stale.items())
        shown = "、".join(f"{s}（落後 {v.get('lag_days')} 天）" for s, v in items[:5])
        if len(items) > 5:
            shown += " 等"
        out.append({"title": f"國際市場有 {len(items)} 個指標比其他的舊",
                    "meaning": f"{shown}。卡片上已個別標示。",
                    "action": "通常隔天會自己補上；連續多天才需要看 global_macro 那班。"})
    return out


def load_rebuilt_at() -> str | None:
    """讀 data/derived/_meta.json 的 rebuilt_at；讀不到回 None。"""
    p = freshness.REPO / "data" / "derived" / "_meta.json"
    try:
        v = json.loads(p.read_text(encoding="utf-8")).get("rebuilt_at")
        return str(v) if v else None
    except (OSError, ValueError):
        return None
