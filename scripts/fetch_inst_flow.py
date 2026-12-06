"""三大法人買賣超（上市現貨，金額）——總經導航「三大法人」卡。

## 資料源

TWSE `https://www.twse.com.tw/rwd/zh/fund/BFI82U?response=json&type=day&dayDate=YYYYMMDD`
（「三大法人買賣金額統計表」，免金鑰）。**可帶日期查歷史**，所以首次跑自動回補、漏跑自癒；
沒開市的日子 API 回非 OK，直接略過。

⚠️ 每次都**重抓近 REFETCH_DAYS（14）天並覆寫**（2026-12-05）：Cloudflare 15:23 那班抓到的是 TWSE 的
初值，官方晚點才定稿（投信差最多）；原本「只抓檔案裡沒有的日期」之後各班就不再更新，數字與官方不同。
某天抓失敗／回 None 時保留舊值。

⚠️ openapi.twse.com.tw 的同名端點回的是 HTML，不要用；上面這個 www 的 rwd 路徑才是 JSON。
⚠️ 只含**上市**；上櫃（TPEx）不在這支裡。

欄位（單位：元）：外資 ＝ 外資及陸資(不含外資自營商) + 外資自營商；自營商 ＝ 自行買賣 + 避險；
另存 TWSE 自己給的「合計」，不自己加（加了跟官方對不上時才看得出來）。

用法：
    python scripts/fetch_inst_flow.py [--days N]   # 也可用環境變數 INST_FLOW_DAYS（--days 優先）
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from reference import completeness as cp  # noqa: E402
from reference.tpe_time import taipei_date  # noqa: E402

URL = "https://www.twse.com.tw/rwd/zh/fund/BFI82U?response=json&type=day&dayDate={d}"
OUT = Path(__file__).resolve().parents[1] / "data" / "reference" / "inst_flow.parquet"
BACKFILL_DAYS = 45     # 首次回補（日曆日）
REFRESH_DAYS = 14      # 平時補近 N 天缺的平日
REFETCH_DAYS = 14      # 平時重抓並覆寫近 N 個日曆日（官方初值→定稿）
SLEEP = 1.5            # TWSE 對連續請求會擋，保守間隔
UA = {"User-Agent": "Mozilla/5.0"}


def _num(x: str) -> int:
    return int(str(x).replace(",", "").strip())


class IncompleteDay(ValueError):
    """官方有回資料（stat OK）但缺必填分類或加總對不上＝真的少一天，不是假日。"""


def parse(j: dict) -> dict | None:
    """BFI82U JSON → `{date, foreign, trust, dealer, total}`（元）。

    stat 不是 OK／沒有 data（假日）→ None；stat OK 但缺必填分類或加總不符 → raise IncompleteDay。
    「外資自營商」為可選（缺就當 0）。"""
    if j.get("stat") != "OK" or not j.get("data"):
        return None
    by = {str(r[0]).strip(): _num(r[3]) for r in j["data"]}

    def _get(prefix: str) -> int | None:
        for k, v in by.items():
            if k.startswith(prefix):
                return v
        return None

    parts = {"dealer_self": _get("自營商(自行買賣)"), "dealer_hedge": _get("自營商(避險)"),
             "trust": _get("投信"), "foreign_main": _get("外資及陸資(不含外資自營商)"),
             "foreign_dealer": _get("外資自營商"), "total": _get("合計")}
    names = {"dealer_self": "自營商(自行買賣)", "dealer_hedge": "自營商(避險)", "trust": "投信",
             "foreign_main": "外資及陸資(不含外資自營商)", "total": "合計"}
    miss = [n for k, n in names.items() if parts[k] is None]
    if miss:
        raise IncompleteDay(f"{j.get('date')} 缺分類：{'、'.join(miss)}")
    foreign = parts["foreign_main"] + (parts["foreign_dealer"] or 0)
    dealer = parts["dealer_self"] + parts["dealer_hedge"]
    if abs(foreign + parts["trust"] + dealer - parts["total"]) > 1:
        raise IncompleteDay(f"{j.get('date')} 外資+投信+自營≠官方合計：{parts}")
    return {"date": pd.Timestamp(str(j["date"])), "foreign": foreign,
            "trust": parts["trust"], "dealer": dealer, "total": parts["total"]}


def fetch_day(d: date) -> dict | None:
    req = urllib.request.Request(URL.format(d=d.strftime("%Y%m%d")), headers=UA)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return parse(json.loads(resp.read().decode("utf-8")))


def plan_days(have: set[date], today: date, has_old: bool, refetch_days: int) -> list[date]:
    """要抓的平日（由舊到新、去重）。純函式、不打網路。

    有舊檔：today 往前 refetch_days 日曆日（含兩端）的平日一律抓（不論 have），
    再加 REFRESH_DAYS 日曆日內 have 沒有的平日；沒舊檔：BACKFILL_DAYS 內所有平日。
    """
    def _days(span: int) -> list[date]:
        return [today - timedelta(days=i) for i in range(span, -1, -1) if (today - timedelta(days=i)).weekday() < 5]

    if not has_old:
        return _days(BACKFILL_DAYS)
    want = set(_days(refetch_days)) | {d for d in _days(REFRESH_DAYS) if d not in have}
    return sorted(want)


def _diff_notice(old_row: pd.Series, new_rec: dict) -> None:
    names = {"foreign": "外資", "trust": "投信", "dealer": "自營", "total": "合計"}
    ch = [f"{n} {old_row[k] / 1e8:+.2f}→{new_rec[k] / 1e8:+.2f} 億"
          for k, n in names.items() if int(old_row[k]) != int(new_rec[k])]
    if ch:
        print(f"::notice::{new_rec['date'].date()} 官方數字已更新：" + "、".join(ch))


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=None)
    args = ap.parse_args(argv)
    days = REFETCH_DAYS
    env = os.environ.get("INST_FLOW_DAYS", "").strip()
    if env:
        days = int(env)
    if args.days is not None:
        days = args.days
    old = pd.read_parquet(OUT) if OUT.exists() else None
    have = set(pd.to_datetime(old["date"]).dt.date) if old is not None else set()
    want = plan_days(have, taipei_date(), old is not None, days)
    recs, fails = [], 0
    bad: list[tuple[date, str]] = []
    for d in want:
        try:
            r = fetch_day(d)
        except IncompleteDay as e:
            bad.append((d, str(e)))
            print(f"::warning::{e}")
            time.sleep(SLEEP)
            continue
        except Exception as e:  # noqa: BLE001
            fails += 1
            print(f"::warning::{d} 抓取失敗：{type(e).__name__}: {e}")
            time.sleep(SLEEP)
            continue
        if r is not None:
            recs.append(r)
        time.sleep(SLEEP)
    # 舊檔已有值就保留舊值（原行為），不算缺；舊檔沒有的 bad 日才是真的少一天
    bad_missing = [d for d, _ in bad if d not in have]
    cp.report(cp.date_gaps("三大法人", [], bad_missing, level="red"))
    if not recs:
        print(f"這次沒有新增（嘗試 {len(want)} 天，失敗 {fails}；假日或 TWSE 還沒更新）")
        return
    corrected = 0
    if old is not None:
        old_by = {pd.Timestamp(r["date"]): r for _, r in old.iterrows()}
        for r in recs:
            o = old_by.get(pd.Timestamp(r["date"]))
            if o is not None and any(int(o[k]) != int(r[k]) for k in ("foreign", "trust", "dealer", "total")):
                corrected += 1
                _diff_notice(o, r)
    new = pd.DataFrame.from_records(recs)
    comb = new if old is None else pd.concat([old, new], ignore_index=True)
    comb = comb.drop_duplicates("date", keep="last").sort_values("date").reset_index(drop=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    comb.to_parquet(OUT, index=False)
    last = comb.iloc[-1]
    print(f"三大法人 {last['date'].date()} 合計 {last['total'] / 1e8:+.2f} 億"
          f"（外資 {last['foreign'] / 1e8:+.2f}／投信 {last['trust'] / 1e8:+.2f}／自營 {last['dealer'] / 1e8:+.2f}）"
          f"，抓取 {len(recs)} 天，更正 {corrected} 天，累積 {len(comb)} 天 → {OUT}")


if __name__ == "__main__":
    main()
