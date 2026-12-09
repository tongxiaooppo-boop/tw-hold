"""自建上游 D08：借券賣出餘額（上市 TWT93U＋上櫃 margin/sbl，每日）→ `data/selfhost/sbl.parquet`。

框架版本：2026-12-09（Opus 定；實作者只填函式內容，不改簽名、欄位、常數名與值、docstring 寫的行為）。

## 為什麼存在
借券賣出是空方主力（TSD 實測：2026 年借券賣出餘額約為融券的 70 倍以上，融券只佔空方約 1.4%），
現在 hold／swing 只有融券。官方端點可指定日期、歷史查得到，所以這支是「以後要用時能自己補」的備用程式。

## 狀態：備用程式，**不排程**（使用者 2026-12-09 定，同 D09 `selfhost_tdcc.py`）
寫好、測過，只在本機手動跑，產出 `data/selfhost/sbl.parquet`（gitignore）。歷史平常靠每週 TSD 備份；
要接進排程時再加 `selfhost_collect.yml` 一步＋`gate_checks`。

## 資料源（2026-12-09 Opus 實測，原始回應存在 `tests/fixtures/sbl/`）
- 上市：`https://www.twse.com.tw/rwd/zh/marginTrading/TWT93U?date=YYYYMMDD&response=json`
  頂層鍵 stat／date（YYYYMMDD）／title／hints／fields（15）／data／groups／notes／total。
  stat=="OK" 才有資料；非交易日 stat 是其他字串（例「很抱歉，沒有符合條件的資料!」），**不是錯誤**。
  `groups`＝[股票 2、融券 6、借券賣出 6、備註 1] → 借券段起始欄＝前面 span 累加＝8；算出來不是 8 → 整張拒收。
  data 最後一列是合計（代號欄空字串、名稱「合計」）→ 丟。total 含合計列。
- 上櫃：`https://www.tpex.org.tw/www/zh-tw/margin/sbl?date=YYYY/MM/DD&id=&response=json`（**西元斜線**，實測可用）
  頂層鍵 date（YYYYMMDD）／tables／stat（"ok"，小寫）；資料在 tables[0]（title／date 民國／totalCount／fields／data／notes）。
  **沒有 groups、沒有合計列** → 只能靠位置（同樣借券段從第 8 欄起），守衛＝fields 逐字比對 `FIELDS_TPEX`。
  tables 空或 data 空＝當天沒資料（非交易日）。
- 兩邊：fields 逐字比對（各欄先 strip）；對不上 → 整張拒收（官方改版要有人看）。
  數字帶千分位逗號；空字串／"-"／"--" 當 0。備註是文字（X、Y、V、%、Z、! 等），strip 後照存。
  回應的日期 ≠ 請求的日期 → 整張拒收（櫃買送錯日期格式時會靜默回別天）。
- **上市每日晚間二次更新（約 20:30、22:30）**：抓「今天」且台北時間早於 `SAME_DAY_READY` → 不抓（狀態 too_early），
  避免拿到看起來完全正常的半成品。
- 歷史：TSD 本機 `data/universe/sbl/YYYY-MM-DD.csv`（上市）、`data/universe/otcsbl/YYYY-MM-DD.csv`（上櫃），
  2015-01-05 起各 2,905 個交易日；欄 date,stock_id,s_prev,s_sell,s_buy,s_ret,s_balance,s_limit,
  sbl_prev,sbl_sell,sbl_return,sbl_adj,sbl_balance,sbl_limit,note（數字無千分位）。
  2026-12-04 兩邊與官方逐列相同（Opus 抽看）。

## 欄位（`COLS`）
date（datetime64，日）、ticker（str；寫檔存 category）、market（"TW"＝上市／"TWO"＝上櫃）、
s_prev, s_sell, s_buy, s_ret, s_balance, s_limit（這張表的**融券段**，總量管制視角，**跟 margin.parquet 不是同一口徑、不可互相取代**）、
sbl_prev, sbl_sell, sbl_return, sbl_adj, sbl_balance, sbl_limit（**借券賣出段**；要用的是 sbl_balance；
sbl_limit＝次一營業日可借券賣出限額，**不是餘額**）——以上 12 欄 int64（股）；
note（str，可空字串）、src（"official"／"tw-stock-data"）。主鍵 (date, ticker)。

## 規矩
- 只留 `TICKER_PATTERN` 的代號（普通股 4 碼＋ETF `00` 開頭 4–6 碼可帶字母；比 D09 寬，D09 會漏 006208 這類 6 碼 ETF）。
  2026-12-04 實測：上市 1,319 列 → 留 1,313（丟 2887I、910322／910861／911868／912000、合計）；上櫃 936 → 936。
- 恆等式（官方 notes 明文）：sbl_prev + sbl_sell − sbl_return + sbl_adj == sbl_balance（容差 `IDENT_TOL` 股）。
  不符的列丟掉並計數；一張表不符比例 > `BAD_MAX` → 整張拒收（代表欄位位置錯了）。
- 一張表清理後列數 < `MIN_ROWS[market]` → 視為截斷，拒收。
- 同主鍵：official 蓋 tw-stock-data；同 src 新的勝（`merge_rows`，同 D09）；official 蓋掉數值不同的 TSD 列要印 ::warning:: 筆數。
- 抓多天（--backfill）每次請求間隔 `SLEEP_SEC` 秒；任一天 error → 繼續下一天，最後回 1 並列出失敗日期。

用法：
    python scripts/selfhost_sbl.py                                  # 抓最近一個「已可抓」的日子（今天夠晚＝今天，否則昨天）往前找到有資料為止，最多 LOOKBACK 天
    python scripts/selfhost_sbl.py --date 2026-12-04                # 抓指定一天
    python scripts/selfhost_sbl.py --backfill 2026-11-01 2026-12-04 # 抓區間每一天（跳過檔案裡兩市場都已有 official 的日子）
    python scripts/selfhost_sbl.py --import-tsd <TSD根目錄>          # 一次性匯入歷史（只補檔案沒有的主鍵）
    python scripts/selfhost_sbl.py --verify-tsd <TSD根目錄> [--days N]  # 抓官方最近 N 個有資料的交易日（預設 3）vs TSD 同日；相符率 < VERIFY_MIN → exit 1
"""
from __future__ import annotations

import argparse
import sys
import time as time_mod
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).parent))
import _retry  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "selfhost" / "sbl.parquet"
URL_TWSE = "https://www.twse.com.tw/rwd/zh/marginTrading/TWT93U?date={ymd}&response=json"
URL_TPEX = "https://www.tpex.org.tw/www/zh-tw/margin/sbl?date={y}/{m}/{d}&id=&response=json"
UA = {"User-Agent": "Mozilla/5.0"}
TZ = timezone(timedelta(hours=8))

FIELDS_TWSE = ["代號", "名稱", "前日餘額", "賣出", "買進", "現券", "今日餘額",
               "次一營業日限額", "前日餘額", "當日賣出", "當日還券",
               "當日調整", "當日餘額", "次一營業日可限額", "備註"]
FIELDS_TPEX = ["股票代號", "股票名稱", "前日餘額", "賣出", "買進", "現券",
               "當日餘額", "限額", "前日餘額", "當日賣出", "當日還券",
               "當日調整數額", "當日餘額", "次一營業日可借券賣出限額", "備註"]
SBL_START_COL = 8                                # 借券段起始欄（上市由 groups 算出、上櫃寫死；兩邊都要等於這個）
NUM_COLS = ["s_prev", "s_sell", "s_buy", "s_ret", "s_balance", "s_limit",
            "sbl_prev", "sbl_sell", "sbl_return", "sbl_adj", "sbl_balance", "sbl_limit"]
COLS = ["date", "ticker", "market", *NUM_COLS, "note", "src"]
KEY = ["date", "ticker"]
MARKETS = ("TW", "TWO")
SRC_OFFICIAL = "official"
SRC_TSD = "tw-stock-data"
SRC_PRIORITY = {SRC_TSD: 0, SRC_OFFICIAL: 1}     # 數字大的蓋小的
TICKER_PATTERN = r"\d{4}|00\d{2,4}[A-Z]?"           # 比 D09 寬：收 6 碼 ETF（006208、006201）；丟特別股 2887I、存託憑證 91xxxx、合計列
MIN_ROWS = {"TW": 800, "TWO": 550}               # 2015-01-05 實測 884／603；2026-12-04 1,318／936
IDENT_TOL = 1
BAD_MAX = 0.01
SAME_DAY_READY = time(22, 45)                    # 上市 22:30 第二次更新之後
LOOKBACK = 10
SLEEP_SEC = 3.0
VERIFY_MIN = 0.999
TSD_DIRS = {"TW": "data/universe/sbl", "TWO": "data/universe/otcsbl"}
HIST_START = date(2015, 1, 1)

# fetch_day 的狀態
OK, NO_DATA, TOO_EARLY, ERROR = "ok", "no_data", "too_early", "error"


def _get_json(url: str, retries: int = _retry.TRIES) -> dict | None:
    """requests＋UA、timeout 60 → r.json()；失敗走 _retry.wait_after_failure；全失敗回 None。（照 selfhost_tdcc._get_text）"""
    for i in range(retries):
        try:
            r = requests.get(url, headers=UA, timeout=60)
            r.raise_for_status()
            return r.json()
        except Exception as e:
            print(f"請求失敗（第 {i + 1} 次）：{_retry.short_err(e)}", file=sys.stderr)
            _retry.wait_after_failure(i)
    return None


def _num(v) -> int:
    """官方數字字串 → int：去千分位、strip；""／"-"／"--"／None → 0。轉不動 → raise ValueError。"""
    if v is None:
        return 0
    text = str(v).replace(",", "").strip()
    if text in ("", "-", "--"):
        return 0
    return int(text)


def _rows_to_frame(rows: list[list], day: date, market: str) -> tuple[pd.DataFrame, int]:
    """data 列（15 欄）→ COLS（src=official）。丟：欄數 < 15、代號 strip 後不符 TICKER_PATTERN（含合計列）。
    恆等式不符的列丟掉；回 (表, 不符列數)。數字轉不動的列也算不符。"""
    import re

    out, bad = [], 0
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) < 15:
            continue
        ticker = str(row[0]).strip()
        if not re.fullmatch(TICKER_PATTERN, ticker):
            continue
        try:
            nums = [_num(v) for v in (*row[2:8], *row[8:14])]
        except (ValueError, TypeError):
            bad += 1
            continue
        sbl_prev, sbl_sell, sbl_return, sbl_adj, sbl_balance = nums[6:11]
        if abs(sbl_prev + sbl_sell - sbl_return + sbl_adj - sbl_balance) > IDENT_TOL:
            bad += 1
            continue
        out.append([pd.Timestamp(day), ticker, market, *nums, str(row[14]).strip(), SRC_OFFICIAL])
    return _typed(pd.DataFrame(out, columns=COLS)), bad


def _finish(rows: list[list], day: date, market: str) -> tuple[pd.DataFrame | None, str]:
    """parse 共用收尾：清理、不符比例、最少列數。"""
    df, bad = _rows_to_frame(rows, day, market)
    total = len(df) + bad
    if total and bad / total > BAD_MAX:
        print(f"::warning::{market} 恆等式不符 {bad}/{total} 超過 {BAD_MAX:.0%}，整張拒收", file=sys.stdout)
        return None, ERROR
    if len(df) < MIN_ROWS[market]:
        print(f"::warning::{market} 清理後只剩 {len(df)} 列 < {MIN_ROWS[market]}，視為截斷拒收", file=sys.stdout)
        return None, ERROR
    return df, OK


def parse_twse(payload: dict | None, day: date) -> tuple[pd.DataFrame | None, str]:
    """上市回應 → (表, 狀態)。
    None／不是 dict → (None, ERROR)。stat != "OK"，或 data 空 → (None, NO_DATA)
    （2026-12-09 實測：週六回 stat "OK"＋data []＋groups []，所以 data 空要在 groups 檢查之前判）。
    以下任一 → (None, ERROR) 並印 ::warning:: 說明哪一關：fields（strip 後）≠ FIELDS_TWSE；groups 算出的借券段起始欄
    ≠ SBL_START_COL（groups 缺也算）；date ≠ day；不符比例 > BAD_MAX；清理後列數 < MIN_ROWS["TW"]。
    否則 (表, OK)。"""
    if not isinstance(payload, dict):
        return None, ERROR
    if payload.get("stat") != "OK" or not payload.get("data"):
        return None, NO_DATA
    fields = [str(f).strip() for f in payload.get("fields") or []]
    if fields != FIELDS_TWSE:
        print("::warning::TWT93U 欄名與預期不符，整張拒收", file=sys.stdout)
        return None, ERROR
    groups = payload.get("groups")
    try:
        start = sum(int(g["span"]) for g in groups[:2]) if isinstance(groups, list) and len(groups) >= 3 else None
    except (KeyError, TypeError, ValueError):
        start = None
    if start != SBL_START_COL:
        print(f"::warning::TWT93U groups 借券段起始欄 {start} ≠ {SBL_START_COL}，整張拒收", file=sys.stdout)
        return None, ERROR
    if str(payload.get("date")) != f"{day:%Y%m%d}":
        print(f"::warning::TWT93U 回應日期 {payload.get('date')} ≠ 請求 {day:%Y%m%d}，整張拒收", file=sys.stdout)
        return None, ERROR
    return _finish(payload.get("data") or [], day, "TW")


def parse_tpex(payload: dict | None, day: date) -> tuple[pd.DataFrame | None, str]:
    """上櫃回應 → (表, 狀態)。資料在 payload["tables"][0]。
    None／不是 dict → (None, ERROR)。tables 空或 data 空 → (None, NO_DATA)。
    以下任一 → (None, ERROR) 並印 ::warning::：fields（strip 後）≠ FIELDS_TPEX；頂層 date ≠ day；
    不符比例 > BAD_MAX；清理後列數 < MIN_ROWS["TWO"]。否則 (表, OK)。"""
    if not isinstance(payload, dict):
        return None, ERROR
    tables = payload.get("tables")
    if not tables or not isinstance(tables[0], dict) or not tables[0].get("data"):
        return None, NO_DATA
    table = tables[0]
    fields = [str(f).strip() for f in table.get("fields") or []]
    if fields != FIELDS_TPEX:
        print("::warning::櫃買借券欄名與預期不符，整張拒收", file=sys.stdout)
        return None, ERROR
    if str(payload.get("date")) != f"{day:%Y%m%d}":
        print(f"::warning::櫃買借券回應日期 {payload.get('date')} ≠ 請求 {day:%Y%m%d}，整張拒收", file=sys.stdout)
        return None, ERROR
    return _finish(table["data"], day, "TWO")


def fetch_day(day: date, now: datetime | None = None) -> tuple[pd.DataFrame | None, str]:
    """抓一天兩市場。now 預設台北現在時間（測試會傳）。
    day > now.date()，或 day == now.date() 且 now.time() < SAME_DAY_READY → (None, TOO_EARLY)，不發請求。
    兩市場各抓各解析（之間 sleep SLEEP_SEC）：兩邊都 OK → (合併表, OK)；兩邊都 NO_DATA → (None, NO_DATA)；
    其他組合（任一 ERROR，或一邊 OK 一邊 NO_DATA）→ (None, ERROR)。"""
    now = now or datetime.now(TZ)
    if day > now.date() or (day == now.date() and now.time() < SAME_DAY_READY):
        return None, TOO_EARLY
    twse, st_tw = parse_twse(_get_json(URL_TWSE.format(ymd=f"{day:%Y%m%d}")), day)
    time_mod.sleep(SLEEP_SEC)
    tpex, st_two = parse_tpex(_get_json(URL_TPEX.format(y=f"{day:%Y}", m=f"{day:%m}", d=f"{day:%d}")), day)
    if st_tw == OK and st_two == OK:
        return pd.concat([twse, tpex], ignore_index=True), OK
    if st_tw == NO_DATA and st_two == NO_DATA:
        return None, NO_DATA
    return None, ERROR


def latest_ready_day(now: datetime | None = None) -> date:
    """now.time() ≥ SAME_DAY_READY → now.date()；否則 now.date() − 1 天。"""
    now = now or datetime.now(TZ)
    return now.date() if now.time() >= SAME_DAY_READY else now.date() - timedelta(days=1)


def _load_tsd_files(paths: list[Path], market: str) -> pd.DataFrame:
    """讀指定的 TSD 檔（日期取自檔名）→ COLS；恆等式不符的列丟掉並印筆數。"""
    parts = []
    for path in paths:
        raw = pd.read_csv(path, dtype=str, keep_default_na=False)
        raw["ticker"] = raw["stock_id"].str.strip()
        raw = raw.loc[raw.ticker.str.fullmatch(TICKER_PATTERN)].copy()
        for col in NUM_COLS:
            cleaned = raw[col].str.replace(",", "", regex=False).str.strip().replace({"": "0", "-": "0", "--": "0"})
            raw[col] = pd.to_numeric(cleaned, errors="coerce")
        raw = raw.dropna(subset=NUM_COLS)
        raw["date"] = pd.Timestamp(date.fromisoformat(path.stem))
        raw["market"] = market
        raw["note"] = raw["note"].str.strip()
        raw["src"] = SRC_TSD
        parts.append(raw[COLS])
    if not parts:
        return _typed(pd.DataFrame(columns=COLS))
    df = pd.concat(parts, ignore_index=True)
    ident = (df.sbl_prev + df.sbl_sell - df.sbl_return + df.sbl_adj - df.sbl_balance).abs() <= IDENT_TOL
    if (~ident).any():
        print(f"::warning::TSD {market} 恆等式不符丟 {int((~ident).sum())} 列", file=sys.stdout)
    return _typed(df.loc[ident])


def _read_tsd_market(root: Path, market: str, start: date) -> pd.DataFrame:
    """讀 root/TSD_DIRS[market]/*.csv（檔名日期 ≥ start），stock_id→ticker（strip、只留 TICKER_PATTERN），加 market、
    src=tw-stock-data → `_typed`。恆等式不符的列丟掉（印筆數）。目錄不存在 → 回空表。"""
    folder = root / TSD_DIRS[market]
    if not folder.exists():
        return _typed(pd.DataFrame(columns=COLS))
    paths = []
    for path in sorted(folder.glob("*.csv")):
        try:
            if date.fromisoformat(path.stem) >= start:
                paths.append(path)
        except ValueError:
            continue
    return _load_tsd_files(paths, market)


def import_tsd(tsd_root: Path, start: date = HIST_START) -> pd.DataFrame:
    """兩市場 `_read_tsd_market` 合併；兩個都空 → raise FileNotFoundError。"""
    parts = [_read_tsd_market(tsd_root, m, start) for m in MARKETS]
    if not any((tsd_root / TSD_DIRS[m]).exists() for m in MARKETS):
        raise FileNotFoundError(f"TSD 借券目錄不存在：{tsd_root}")
    parts = [p for p in parts if not p.empty]
    if not parts:
        return _typed(pd.DataFrame(columns=COLS))
    return _typed(pd.concat(parts, ignore_index=True))


def merge_rows(old: pd.DataFrame, new: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """同 selfhost_tdcc.merge_rows（KEY 改 (date, ticker)、比對欄改 NUM_COLS＋note）：SRC_PRIORITY 高的勝，同 src 時 new 勝；
    回 (合併後依 KEY 排序的表, official 蓋掉數值不同的 TSD 列數)；該數 > 0 印 ::warning::。"""
    frames = [f for f in (old, new) if not f.empty]
    if not frames:
        return _typed(pd.DataFrame(columns=COLS)), 0
    joined = pd.concat(frames, ignore_index=True)
    joined["_priority"] = joined["src"].map(SRC_PRIORITY)
    result = joined.sort_values("_priority", kind="stable").drop_duplicates(KEY, keep="last")[COLS]
    tsd = old.loc[old.src.eq(SRC_TSD)].drop_duplicates(KEY, keep="last")
    changes = tsd.merge(result.loc[result.src.eq(SRC_OFFICIAL)], on=KEY, suffixes=("_old", "_new"))
    different = pd.Series(False, index=changes.index)
    for col in [*NUM_COLS, "note"]:
        different |= changes[f"{col}_old"].ne(changes[f"{col}_new"])
    overridden = int(different.sum())
    if overridden:
        print(f"::warning::official 覆蓋不同數值 TSD：{overridden} 筆", file=sys.stdout)
    return _typed(result.sort_values(KEY).reset_index(drop=True)), overridden


def compare(a: pd.DataFrame, b: pd.DataFrame) -> pd.DataFrame:
    """兩表在共同 (date, ticker) 上逐格比 NUM_COLS（相等才算相符）。回每個 date×market 一列：
    date, market, rows（共同列數）, only_a, only_b, ratio（相符格數 / 比較格數）。無共同日 → 空表（有欄名）。"""
    columns = ["date", "market", "rows", "only_a", "only_b", "ratio"]
    common = set(a.date.unique()) & set(b.date.unique())
    if not common:
        return pd.DataFrame(columns=columns)
    a = a.loc[a.date.isin(common)].drop_duplicates(KEY)
    b = b.loc[b.date.isin(common)].drop_duplicates(KEY)
    both = a.merge(b, on=KEY, suffixes=("_a", "_b"))
    both["_eq"] = sum(both[f"{c}_a"].eq(both[f"{c}_b"]).astype(int) for c in NUM_COLS)
    only_a = a.merge(b[KEY], on=KEY, how="left", indicator=True).query("_merge == 'left_only'")
    only_b = b.merge(a[KEY], on=KEY, how="left", indicator=True).query("_merge == 'left_only'")
    keys = pd.concat([a[["date", "market"]], b[["date", "market"]]]).drop_duplicates().sort_values(["date", "market"])
    out = []
    for d, m in keys.itertuples(index=False):
        sub = both.loc[both.date.eq(d) & both.market_a.eq(m)]
        n = len(sub)
        ratio = float(sub["_eq"].sum() / (n * len(NUM_COLS))) if n else 0.0
        out.append([d, m, n, int(((only_a.date == d) & (only_a.market == m)).sum()),
                    int(((only_b.date == d) & (only_b.market == m)).sum()), ratio])
    return pd.DataFrame(out, columns=columns)


def _typed(df: pd.DataFrame) -> pd.DataFrame:
    """欄序照 COLS；date→datetime64[ns]（normalize）、ticker／market／note／src→str（note 的 NaN→""）、NUM_COLS→int64。
    空表也回帶 COLS 的空表。"""
    df = df.reindex(columns=COLS).copy()
    df["date"] = pd.to_datetime(df["date"]).dt.normalize().astype("datetime64[ns]")
    df["note"] = df["note"].fillna("")
    for col in ("ticker", "market", "note", "src"):
        df[col] = df[col].astype(str)
    for col in NUM_COLS:
        df[col] = df[col].astype("int64")
    return df


def write(df: pd.DataFrame, out: Path = OUT) -> None:
    """寫 parquet（zstd；ticker 轉 category）。寫前檢查：KEY 不重複、market ⊆ MARKETS、src ⊆ SRC_PRIORITY、
    NUM_COLS 無 NaN、sbl_balance／s_balance ≥ 0；不符 → raise ValueError 不寫。父目錄不存在就建。"""
    if (df.duplicated(KEY).any() or not df.market.isin(MARKETS).all() or not df.src.isin(SRC_PRIORITY).all()
            or df[NUM_COLS].isna().any().any() or not df.sbl_balance.ge(0).all() or not df.s_balance.ge(0).all()):
        raise ValueError("sbl 主鍵、市場、來源、空值或負餘額檢查失敗")
    stored = _typed(df)
    stored["ticker"] = stored["ticker"].astype("category")
    out.parent.mkdir(parents=True, exist_ok=True)
    stored.to_parquet(out, compression="zstd", index=False)


def _read(out: Path = OUT) -> pd.DataFrame:
    """OUT 存在 → read_parquet 後 `_typed`；不存在 → `_typed(空表)`。"""
    return _typed(pd.read_parquet(out) if out.exists() else pd.DataFrame(columns=COLS))


def main(argv=None, now: datetime | None = None) -> int:
    """CLI（見檔頭用法）。路徑一律在呼叫時讀模組層 `OUT`（測試會 monkeypatch）。now 給測試用。
    - 無參數：從 latest_ready_day(now) 往前最多 LOOKBACK 天，第一個 fetch_day 回 OK 的那天併入；
      遇 ERROR 立刻 ::error:: 回 1；全是 NO_DATA → ::error::「近 LOOKBACK 天都沒資料」回 1。
      成功印「資料日期 YYYY-MM-DD｜上市 N 檔｜上櫃 M 檔｜新增 X 列｜overridden Y｜累積 W 天」回 0。
    - --date D：fetch_day(D)；OK → 併入回 0；NO_DATA → 印「D 沒資料（非交易日？）」回 0、不寫；TOO_EARLY／ERROR → ::error:: 回 1。
    - --backfill A B：A..B 每一天（跳過檔案裡該日兩市場都已有 official 列的日子）fetch_day；OK 累積、NO_DATA 略過、
      ERROR 記下；最後一次 merge＋write（有 OK 才寫）；印「OK n 天｜沒資料 m 天｜失敗 k 天：日期…」；k > 0 回 1。
    - --import-tsd ROOT：merge_rows(新匯入當 old、舊檔當 new)（只補沒有的主鍵）→ write；印「匯入新增 X 列｜累積 W 天｜最早…最晚…」回 0。
    - --verify-tsd ROOT [--days N]：從 latest_ready_day 往前找 N 個 fetch_day 回 OK 的日子（最多查 LOOKBACK×2 天），
      每天 compare(官方, TSD 同日)；印表；TSD 沒有那天 → 印「官方 D TSD 沒有，略過」不算失敗；
      任一列 ratio < VERIFY_MIN、或一天都沒比到、或 fetch ERROR → 回 1。不寫檔。"""
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--date", type=date.fromisoformat)
    modes.add_argument("--backfill", nargs=2, type=date.fromisoformat, metavar=("A", "B"))
    modes.add_argument("--import-tsd", type=Path)
    modes.add_argument("--verify-tsd", type=Path)
    parser.add_argument("--days", type=int, default=3)
    args = parser.parse_args(argv)
    now = now or datetime.now(TZ)

    def summary(df: pd.DataFrame) -> str:
        return (f"上市 {int(df.market.eq('TW').sum()):,} 檔｜上櫃 {int(df.market.eq('TWO').sum()):,} 檔")

    if args.verify_tsd:
        found, bad = 0, False
        day = latest_ready_day(now)
        for _ in range(LOOKBACK * 2):
            if found >= args.days:
                break
            df, status = fetch_day(day, now)
            if status == ERROR or status == TOO_EARLY:
                print(f"::error::{day} 官方抓取失敗", file=sys.stderr)
                return 1
            if status == OK:
                found += 1
                tsd = pd.concat([_load_tsd_files([args.verify_tsd / TSD_DIRS[m] / f"{day:%Y-%m-%d}.csv"], m)
                                 for m in MARKETS if (args.verify_tsd / TSD_DIRS[m] / f"{day:%Y-%m-%d}.csv").exists()]
                                or [_typed(pd.DataFrame(columns=COLS))], ignore_index=True)
                result = compare(df, tsd)
                if result.empty:
                    print(f"官方 {day:%Y-%m-%d} TSD 沒有，略過")
                else:
                    print(result.to_string(index=False))
                    bad = bad or bool(result.ratio.lt(VERIFY_MIN).any())
            day -= timedelta(days=1)
            time_mod.sleep(SLEEP_SEC)
        if found == 0:
            print("::error::一天都沒比到", file=sys.stderr)
            return 1
        return int(bad)

    old = _read(OUT)
    if args.import_tsd:
        imported = import_tsd(args.import_tsd)
        result, _ = merge_rows(imported, old)
        write(result, OUT)
        print(f"匯入新增 {len(result) - len(old):,} 列｜累積 {result.date.nunique()} 天｜"
              f"最早 {result.date.min():%Y-%m-%d} 最晚 {result.date.max():%Y-%m-%d}")
        return 0

    if args.backfill:
        start, end = args.backfill
        have = old.loc[old.src.eq(SRC_OFFICIAL)].groupby("date").market.nunique()
        done = {d.date() for d, n in have.items() if n >= len(MARKETS)}
        frames, ok, nodata, failed = [], 0, 0, []
        day = start
        while day <= end:
            if day not in done:
                df, status = fetch_day(day, now)
                if status == OK:
                    frames.append(df)
                    ok += 1
                elif status == NO_DATA:
                    nodata += 1
                else:
                    failed.append(f"{day:%Y-%m-%d}")
                time_mod.sleep(SLEEP_SEC)
            day += timedelta(days=1)
        if frames:
            result, _ = merge_rows(old, pd.concat(frames, ignore_index=True))
            write(result, OUT)
        names = "、".join(failed)
        print(f"OK {ok} 天｜沒資料 {nodata} 天｜失敗 {len(failed)} 天" + (f"：{names}" if failed else ""))
        return int(bool(failed))

    if args.date:
        df, status = fetch_day(args.date, now)
        if status == NO_DATA:
            print(f"{args.date:%Y-%m-%d} 沒資料（非交易日？）")
            return 0
        if status != OK:
            print(f"::error::{args.date:%Y-%m-%d} 抓取失敗（{status}）", file=sys.stderr)
            return 1
    else:
        df = None
        day = latest_ready_day(now)
        for _ in range(LOOKBACK):
            df, status = fetch_day(day, now)
            if status == OK:
                break
            if status != NO_DATA:
                print(f"::error::{day:%Y-%m-%d} 抓取失敗（{status}）", file=sys.stderr)
                return 1
            day -= timedelta(days=1)
            time_mod.sleep(SLEEP_SEC)
        else:
            print(f"::error::近 {LOOKBACK} 天都沒資料", file=sys.stderr)
            return 1
    result, overridden = merge_rows(old, df)
    write(result, OUT)
    print(f"資料日期 {df.date.max():%Y-%m-%d}｜{summary(df)}｜新增 {len(result) - len(old):,} 列｜"
          f"overridden {overridden}｜累積 {result.date.nunique()} 天")
    return 0


if __name__ == "__main__":
    sys.exit(main())
