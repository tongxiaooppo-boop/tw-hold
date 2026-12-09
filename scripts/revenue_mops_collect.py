"""月營收公布期每晚抓 MOPS 彙總頁，記下每家「第一次看到」的時間。

⚠️ **漏抓補不回來**：頁面只有最新狀態，
今晚沒存，就永遠不知道哪幾家是今晚才出現的。

每次執行：
- 兩個市場各打一發（間隔幾秒、斷線退避重試），MOPS 連打會被斷線。
- 併進 `data/revenue_mops/<期別>.parquet`（見 revenue_mops.merge_seen）。
- 不論成敗都 append 一行到 `data/revenue_mops/runs.csv`——逐次列數就是
  「頁面是不是逐家長出來」的證據（2026-11 第一個公布期要回頭看）。

用法：
    python scripts/revenue_mops_collect.py
    python scripts/revenue_mops_collect.py --period 2026-09 --dry-run
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import pandas as pd
import requests

from reference import completeness as cp
from reference import revenue_mops as rm

HEADERS = {"User-Agent": "Mozilla/5.0", "Referer": "https://mopsov.twse.com.tw/"}


def _taipei_now() -> pd.Timestamp:
    from datetime import datetime
    from zoneinfo import ZoneInfo
    return pd.Timestamp(datetime.now(ZoneInfo("Asia/Taipei")).replace(tzinfo=None))


def fetch(url: str, tries: int = 4) -> tuple[bytes | None, str | None]:
    last = ""
    for i in range(tries):
        if i:
            time.sleep(15 * i)
        try:
            r = requests.get(url, headers=HEADERS, timeout=60)
            if r.status_code < 500:
                r.raise_for_status()
                return r.content, None
            last = f"HTTP {r.status_code}"
        except requests.HTTPError as e:
            return None, f"{type(e).__name__}: {e}"
        except Exception as e:                       # noqa: BLE001 - 斷線/逾時都重試
            last = f"{type(e).__name__}: {e}"
    return None, last


# 回 0 列時再抓的等待秒數（2026-12-09 加）：12/5、12/8 兩次 18:47 班上市上櫃同時回 0 列、
# 23:23 晚班又正常。等一下重抓，分得出「來源暫時回空」還是「一直被擋」。
# 合計最多多等 60 秒／市場，step timeout 已一併放寬。
EMPTY_RETRY_WAITS = (20, 40)


def fetch_rows(market: str, period: pd.Period, had: int,
               waits: tuple[int, ...] = EMPTY_RETRY_WAITS
               ) -> tuple[pd.DataFrame | None, bytes | None, str | None]:
    """抓一個市場並解析。之前已有 had 家、這次卻 0 列時，照 waits 等一下重抓。

    回傳 (df, raw, err)：err 非空＝失敗；每次 0 列都記回應大小，寫進 err 供事後判斷。
    """
    url = rm.page_url(market, period)
    sizes: list[str] = []
    for k in range(len(waits) + 1):
        if k:
            print(f"[RETRY] {market} 回 0 列，{waits[k - 1]} 秒後重抓（第 {k} 次）")
            time.sleep(waits[k - 1])
        raw, err = fetch(url)
        if err:
            return None, None, err
        df = rm.parse_page(rm.decode(raw), market, period)
        if not (df.empty and had):
            if sizes:
                print(f"[RETRY] {market} 重抓成功（之前 0 列的回應：{'、'.join(sizes)}）")
            return df, raw, None
        sizes.append(f"{len(raw):,} bytes")
    return None, None, (f"回應 0 列（之前已有 {had} 家，疑似被擋；"
                        f"抓 {len(sizes)} 次，回應大小 {'、'.join(sizes)}）")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--period", help="YYYY-MM，預設＝台北今天的上個月")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    now = _taipei_now().floor("min")
    period = (pd.Period(args.period, freq="M") if args.period
              else rm.target_period(now))
    if not rm.in_window(now) and not args.dry_run:
        # 公布期外抓到的是早就公布完的一期，記成「今天第一次看到」是假的公告時間
        # （2026-10-29 手動觸發就踩到）。只抓、印，不寫——當連線檢查用。
        print(f"今天 {now:%m/%d} 不在公布期（1～{rm.WINDOW_LAST_DAY} 號，及 {rm.WINDOW_LAST_DAY + 1} 號中午前晨班），只抓不寫")
        args.dry_run = True
    elif args.period and period != rm.target_period(now) and not args.dry_run:
        # 公布期內補抓別的期別，同樣會把舊資料記成「今天第一次看到」（2026-10-29 雲端審查）
        print(f"--period {period} 不是本期（{rm.target_period(now)}），只抓不寫")
        args.dry_run = True

    existing = rm.load_period(period)
    frames, log, failed = [], [], []
    findings: list = []
    for i, market in enumerate(rm.MARKETS):
        if i:
            time.sleep(5)
        had = 0 if existing is None else int((existing["market"] == market).sum())
        # 之前已收到過這個市場、這次 0 列＝空回應／被擋，不是「還沒人公布」（重抓後仍 0 列才算失敗）
        df, raw, err = fetch_rows(market, period, had)
        if err:
            failed.append(market)
            print(f"[FAIL] {market} {err}")
            findings += cp.failed(f"月營收 {market}", err, level="red")
            log.append({"run_at": now, "period": str(period), "market": market,
                        "rows": 0 if err.startswith("回應 0 列") else None,
                        "error": err})
            continue
        print(f"[OK]   {market:<5} {period} {len(df):>5} 家  ({len(raw):,} bytes)")
        log.append({"run_at": now, "period": str(period), "market": market,
                    "rows": len(df), "error": ""})
        if not df.empty:
            findings += rm.snapshot_findings(market, df, existing)
        frames.append(df)

    snapshot = (pd.concat(frames, ignore_index=True) if frames
                else pd.DataFrame(columns=rm.COLUMNS[:-3]))
    merged = rm.merge_seen(existing, snapshot, now)
    n_new = len(merged) - (0 if existing is None else len(existing))

    print(f"\n{period}：累積 {len(merged)} 家，本次新出現 {n_new} 家")
    if n_new:
        fresh = merged[merged["first_seen_at"] == now].copy()
        fresh["yoy%"] = (fresh["revenue"] / fresh["revenue_last_year"] - 1) * 100
        print(fresh.sort_values("yoy%", ascending=False)
              [["ticker", "name", "revenue", "yoy%"]].head(15)
              .to_string(index=False, float_format=lambda x: f"{x:,.1f}"))

    cp.report(findings, ledger=None if args.dry_run else rm.MOPS_DIR / "_quality.csv")
    if args.dry_run:
        print("\n[DRY-RUN] 不寫檔")
        return 0 if not failed else 1

    rm.MOPS_DIR.mkdir(parents=True, exist_ok=True)
    if not snapshot.empty:
        merged.to_parquet(rm.period_path(period), index=False)
    pd.DataFrame(log).to_csv(rm.RUNS_LOG, mode="a", index=False,
                             header=not rm.RUNS_LOG.exists(), encoding="utf-8")
    # 兩個市場都失敗才算失敗；一邊失敗另一邊照存（那一邊仍是今晚唯一的證據）
    return 1 if len(failed) == len(rm.MARKETS) else 0


if __name__ == "__main__":
    sys.exit(main())
