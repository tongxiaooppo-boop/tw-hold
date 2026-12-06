"""證交所官方休市日曆（holidaySchedule）——新鮮度、週收集守門共用。官方只回一個年度（12 月實測已回下一年），所以本機／CI 累積存檔（只增不減）。"""
from __future__ import annotations

import json
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

URL = "https://openapi.twse.com.tw/v1/holidaySchedule/holidaySchedule"
OPEN_MARKERS = ("開始交易日", "最後交易日")      # 名稱含這些的是「有交易」的日子（春節前最後交易日等），不是休市
CAL_FILE = Path(__file__).resolve().parents[1] / "data" / "derived" / "twse_closed_days.json"


def _roc(s: str) -> date:
    s = str(s).strip()
    return date(int(s[:-4]) + 1911, int(s[-4:-2]), int(s[-2:]))


def closed_dates(rows: list[dict]) -> set[date]:
    """官方 holidaySchedule 的列 → 休市日集合（排除「開始交易日」「最後交易日」）。"""
    out: set[date] = set()
    for r in rows:
        try:
            if any(m in str(r.get("Name", "")) for m in OPEN_MARKERS):
                continue
            out.add(_roc(r["Date"]))
        except (KeyError, ValueError):
            continue
    return out


def is_trading_day(d: date, closed: set[date]) -> bool:
    return d.weekday() < 5 and d not in closed


def fetch_closed() -> set[date] | None:
    try:
        import requests  # noqa: PLC0415
        r = requests.get(URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=60)
        r.raise_for_status()
        rows = r.json()
        if not isinstance(rows, list) or not rows:
            return None
        return closed_dates(rows)
    except Exception as e:      # noqa: BLE001
        print(f"::warning::抓不到證交所休市日表（{str(e)[:100]}）——fail-open，照常執行", file=sys.stderr)
        return None


def load_closed(path: Path | None = None) -> set[date]:
    """讀累積檔；不存在或壞檔回空集合（＝退回只避六日，不可讓新鮮度判斷本身炸掉）。"""
    path = CAL_FILE if path is None else path
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return {date.fromisoformat(s) for s in data.get("closed", [])}
    except (OSError, ValueError, AttributeError, TypeError):
        return set()


def save_closed(new: set[date], path: Path | None = None) -> int:
    """與既有檔聯集後寫回（排序、只增不減），回傳總天數。"""
    path = CAL_FILE if path is None else path
    path = Path(path)
    allc = load_closed(path) | set(new)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "updated_at": datetime.now(ZoneInfo("Asia/Taipei")).isoformat(timespec="seconds"),
        "closed": [d.isoformat() for d in sorted(allc)],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return len(allc)


def main() -> int:
    got = fetch_closed()
    if not got:
        print("::warning::休市日曆：沒抓到官方資料，保留既有累積檔", file=sys.stderr)
        return 0
    total = save_closed(got)
    print(f"休市日曆：本次 {len(got)} 天，累積 {total} 天")
    return 0


if __name__ == "__main__":
    sys.exit(main())
