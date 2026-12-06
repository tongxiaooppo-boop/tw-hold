"""資料新鮮度判斷——「資料到底新不新鮮」跟「為什麼不新鮮」的共用本體。

兩個呼叫端共用同一份容忍天數，不要兩邊各自維護一套：
  - `scripts/freshness_check.py`：CI（`heartbeat.yml` 開盤前守門）的薄 CLI 包裝
  - `app/streamlit_app.py`：表頭右側的新鮮度徽章

2026-09-16 從 `scripts/freshness_check.py` 搬過來（原本 app 執行期 import
`scripts/`，而那個目錄定位是 CI/CLI 工具、沒有 `__init__.py`，靠 namespace
package 硬 import——只要有人在 scripts/ 下任何一支加了 module-level 的重
依賴，就會被拖進 app 冷啟路徑）。

檢查三份資料各自的「最後一筆日期」跟不跟得上最近一個預期交易日：
  - `data/derived/_meta.json` 的 trading_date（三清單／個股查詢底層 bundle）
  - `data/reference/index_0050.parquet`（總經導航上市卡）
  - `data/reference/index_006201.parquet`（總經導航上櫃卡）

後兩者 2026-09-16 起各自獨立落地，**不再跟 bundle 共用同一個時鐘**，要分開檢查。

「預期交易日」略過六日與官方休市日：休市日讀 `data/derived/twse_closed_days.json`
（rebuild 每班累積官方 holidaySchedule）；檔不存在退回只避六日。落後以「交易日數」算，
容忍 `SLACK_TRADING_DAYS` 個交易日。颱風假等臨時休市不在預排表，當天仍可能誤報（已知限制）。
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from reference.tpe_time import taipei_date  # noqa: E402
from reference.trading_calendar import load_closed  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
SLACK_TRADING_DAYS = 2  # 容忍落後 2 個交易日


def expected_trading_date(today: date, closed: set[date] | frozenset = frozenset()) -> date:
    """今天日期往前找最近一個平日且非官方休市日。"""
    d = today - timedelta(days=1)
    while d.weekday() >= 5 or d in closed:  # 5=Sat, 6=Sun
        d -= timedelta(days=1)
    return d


def trading_days_between(a: date, b: date, closed: set[date] | frozenset = frozenset()) -> int:
    """a 之後（不含）到 b（含）之間的交易日數；b <= a 回 0。"""
    n = 0
    d = a + timedelta(days=1)
    while d <= b:
        if d.weekday() < 5 and d not in closed:
            n += 1
        d += timedelta(days=1)
    return n


def check_one(label: str, last_date: date | None, today: date,
              closed: set[date] | frozenset = frozenset()) -> dict:
    expected = expected_trading_date(today, closed)
    if last_date is None:
        return {"label": label, "ok": False, "reason": "找不到資料／檔案不存在",
                "last_date": None, "expected": expected.isoformat()}
    gap = (expected - last_date).days
    lag = trading_days_between(last_date, expected, closed)
    ok = lag <= SLACK_TRADING_DAYS
    return {
        "label": label, "ok": ok, "last_date": last_date.isoformat(),
        "expected": expected.isoformat(), "gap_days": gap, "lag_trading_days": lag,
        "reason": None if ok else f"落後預期交易日 {lag} 個交易日（容忍 {SLACK_TRADING_DAYS}）",
    }


def meta_trading_date() -> date | None:
    p = REPO / "data" / "derived" / "_meta.json"
    if not p.exists():
        return None
    try:
        td = json.loads(p.read_text(encoding="utf-8")).get("trading_date")
        return date.fromisoformat(td) if td else None
    except (ValueError, json.JSONDecodeError):
        return None


def pack_source_label(meta: dict | None) -> str:
    """bundle `_meta.json` 的 `pack_source` → 頁尾一行文字；沒這欄（舊 bundle）回空字串。"""
    ps = (meta or {}).get("pack_source")
    used = ps.get("used") if isinstance(ps, dict) else None
    if used == "selfhost":
        return "資料來源：自建官方"
    if used == "upstream":
        return "資料來源：上游（退回）" if ps.get("level") == "fallback" else "資料來源：上游"
    return ""


def meta_pack_source_label() -> str:
    p = REPO / "data" / "derived" / "_meta.json"
    try:
        return pack_source_label(json.loads(p.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return ""


def _parquet_last_date(p: Path) -> date | None:
    if not p.exists():
        return None
    try:
        import pandas as pd  # noqa: PLC0415
        d = pd.read_parquet(p, columns=["date"])
        if d.empty:
            return None
        return pd.to_datetime(d["date"]).max().date()
    except Exception:  # noqa: BLE001 — 壞檔等同沒資料，這裡不該把告警本身弄炸
        return None


def run(today: date | None = None, closed: set[date] | None = None) -> dict:
    today = today or taipei_date()
    if closed is None:
        closed = load_closed()
    ref = REPO / "data" / "reference"
    checks = [
        check_one("三清單／個股查詢（bundle trading_date）", meta_trading_date(), today, closed),
        check_one("上市代理 0050（總經導航）", _parquet_last_date(ref / "index_0050.parquet"), today, closed),
        check_one("上櫃代理 006201（總經導航）", _parquet_last_date(ref / "index_006201.parquet"), today, closed),
    ]
    return {"today": today.isoformat(), "checks": checks,
            "all_ok": all(c["ok"] for c in checks)}
