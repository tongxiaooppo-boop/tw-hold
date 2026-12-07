"""個股「AI 數據包」組包（規格：d:/g/claude/ai talk/t1/DECISION.md v1.3；來源腳本 ai talk/tools/export_pack.py --v2）。

【框架由 Opus 定（2026-11-30），實作者不得改介面／常數名／回傳型別】
- app 個股查詢頁的「下載數據包」按鈕與本機 `ai talk/tools/export_pack.py` **共用這一支**，不准另寫第二套。
- 純函式：不 import streamlit、不寫檔、不呼叫 git／gh／網路（網路只在 `ensure_derived`）。
- 只輸出 v1.3（analysis/＋basis/），v1（raw/＋ours/）不再支援。
- 輸出內容必須與 export_pack.py --v2（2026-11-30 版，備份 `ai talk/tools/export_pack_legacy.py`）逐檔一致，
  唯一允許的差異見 `KNOWN_DIFFS`（v1.3 瘦身後與 legacy 不再逐檔一致，見 TRIM_ROWS 等）。

Streamlit Cloud 只有 1GB RAM：讀 bundle 一律走 `bundle_data._read`／pyarrow filters，不整張讀大表
（universe／company_basic 小表例外，照 export_pack 現況）。
"""
from __future__ import annotations

import io
import json
import logging
import os
import sys
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from pathlib import Path

import pandas as pd

_REPO = Path(__file__).resolve().parents[1]
TPE = timezone(timedelta(hours=8))
PACK_VERSION = "v1.5"
# v1.3 瘦身：只留最近 N 列（依日期排序後取尾）
TRIM_ROWS = {"basis/prices_adj.csv": 250, "basis/per.csv": 250, "basis/chips.csv": 250, "basis/margin.csv": 120}
REVENUE_MONTHS = 60     # basis/revenue.csv 只留最近 60 個月（依 month）
SUMMARY_MONTHS = 60
SUMMARY_MIN_N = 12
BRIEF_MAX_CHARS = 9000
_NEWS_RISK_RE = "增資|可轉|轉換公司債|減資|質押|處置|注意|更正|重編|訴訟|申讓|轉讓|私募|背書|資金貸與"
MH_COLS = ["month", "date", "price_adj", "eps_ttm", "eps_fwd", "bvps", "pe", "pe_fwd", "pb",
           "valid_pe", "valid_pe_fwd", "valid_pb", "n_est_ttm", "n_est_fwd", "pe_exchange"]
SPEC = "ai talk/t1/DECISION.md"
DERIVED_RELEASE = "https://github.com/tongxiaooppo-boop/tw-hold/releases/download/derived-latest"
DERIVED_PARQUETS = ("factors_value.parquet", "factors_deposit.parquet",
                    "multiples_hist.parquet", "eps_revision.parquet", "material_news.parquet")
REFRESH_HOURS = 6
STALE_PRICE_DAYS = 4     # 本股最後交易日距今 > 4 個日曆日 → manifest.stale 加 upstream_bundle

# export_pack.py --v2 不輸出的 basis 檔（v1.2 規格）；搬過來後 build_pack 直接不產生，不必再經 M() 轉換
SKIP_V2 = frozenset({"company.csv", "prices_raw_close.csv", "monthly_raw_close.csv", "income.csv", "balance.csv",
                     "cashflow.csv", "dividend.csv", "macro_tx_futures.csv", "macro_foreign_futures.csv",
                     "macro_inst_flow.csv", "macro_index_0050.csv"})

# 與 export_pack_legacy.py 輸出比對時允許不同的地方（PROOF 腳本照這張表忽略，其他一律要相同）
KNOWN_DIFFS = {
    "manifest.json": ("generated_at_taipei",),       # 產出時間
    "README.md": ("產出時間",),                        # 第 3 行時間戳
    "stale.upstream_bundle": "舊版看本機 data/upstream 檔案修改時間（雲端＝下載時間，沒意義）；"
                             "新版看本股 prices_adj 最後交易日距今 > STALE_PRICE_DAYS",
}
# README（v2 版）唯一要改的一句：legacy 原文 → 新文字（其餘一字不改；PROOF 會把舊檔的這句換掉再比）
README_STALE_OLD = "或 bundle 超過 3 天未更新"
README_STALE_NEW = "或本股最後交易日距今超過 4 天"

# 產業別→官方產業指數名稱：整張從 export_pack.py 原樣搬來（32 列，key＝(market_type, industry)）
INDUSTRY_INDEX: dict[tuple[str, str], str] = {
    ("twse", "光電業"): "光電類指數",
    ("twse", "其他"): "其他類指數",
    ("twse", "其他電子業"): "其他電子類指數",
    ("twse", "化學工業"): "化學類指數",
    ("twse", "半導體業"): "半導體類指數",
    ("twse", "塑膠工業"): "塑膠類指數",
    ("twse", "居家生活"): "居家生活類指數",
    ("twse", "建材營造"): "建材營造類指數",
    ("twse", "數位雲端"): "數位雲端類指數",
    ("twse", "橡膠工業"): "橡膠類指數",
    ("twse", "水泥工業"): "水泥類指數",
    ("twse", "汽車工業"): "汽車類指數",
    ("twse", "油電燃氣業"): "油電燃氣類指數",
    ("twse", "玻璃陶瓷"): "玻璃陶瓷類指數",
    ("twse", "生技醫療業"): "生技醫療類指數",
    ("twse", "紡織纖維"): "紡織纖維類指數",
    ("twse", "綠能環保"): "綠能環保類指數",
    ("twse", "航運業"): "航運類指數",
    ("twse", "觀光餐旅"): "觀光餐旅類指數",
    ("twse", "貿易百貨"): "貿易百貨類指數",
    ("twse", "資訊服務業"): "資訊服務類指數",
    ("twse", "通信網路業"): "通信網路類指數",
    ("twse", "造紙工業"): "造紙類指數",
    ("twse", "運動休閒"): "運動休閒類指數",
    ("twse", "金融保險"): "金融保險類指數",
    ("twse", "鋼鐵工業"): "鋼鐵類指數",
    ("twse", "電器電纜"): "電器電纜類指數",
    ("twse", "電子通路業"): "電子通路類指數",
    ("twse", "電子零組件業"): "電子零組件類指數",
    ("twse", "電機機械"): "電機機械類指數",
    ("twse", "電腦及週邊設備業"): "電腦及週邊設備類指數",
    ("twse", "食品工業"): "食品類指數",
}


@dataclass(frozen=True)
class PackPaths:
    """資料位置。app 用預設值；PROOF／本機腳本可指到別處（例 derived_parquet＝ai talk/cache/derived）。"""
    upstream: Path = _REPO / "data" / "upstream"                 # bundle（fundamentals/ 在其下）
    derived_json: Path = _REPO / "data" / "derived"              # 版控的 *.json
    derived_parquet: Path = _REPO / "data" / "derived"           # Release derived-latest 的 parquet
    reference: Path = _REPO / "data" / "reference"               # 私有 refdata（global_macro、index_0050…）
    pcf: Path = _REPO / "data" / "pcf"                           # 私有 PCF 快照


@dataclass
class PackResult:
    files: dict[str, bytes]                  # zip 內相對路徑（posix，例 "analysis/val_card.json"）→ 內容
    manifest: dict                           # 與 files["manifest.json"] 同內容（已 parse）
    missing: list[str] = field(default_factory=list)   # status=missing 的檔名（給 UI 顯示）


def ensure_derived(derived: Path | None = None, now: float | None = None, fetch=None) -> dict[str, bool]:
    """DERIVED_PARQUETS 缺檔或 mtime 超過 REFRESH_HOURS 就從 DERIVED_RELEASE 重抓；先寫 .part 再 replace，失敗保留舊檔。
    回 {檔名: 現在有沒有檔}。行為與 val_inputs.ensure_multiples 相同（那支只管兩檔，這支管五檔）；
    `fetch(url, dest)` 可注入（測試用），預設 urllib.request.urlretrieve。"""
    import time
    import urllib.request
    now = time.time() if now is None else now
    fetch = urllib.request.urlretrieve if fetch is None else fetch
    derived = Path(derived) if derived is not None else _REPO / "data" / "derived"
    derived.mkdir(parents=True, exist_ok=True)
    got: dict[str, bool] = {}
    for name in DERIVED_PARQUETS:
        path = derived / name
        if not (path.exists() and now - path.stat().st_mtime <= REFRESH_HOURS * 3600):
            part = path.with_suffix(path.suffix + ".part")
            try:
                fetch(f"{DERIVED_RELEASE}/{name}", part)
                part.replace(path)
            except Exception:  # noqa: BLE001  拉不到就保留舊檔
                part.unlink(missing_ok=True)
        got[name] = path.exists() and path.stat().st_size > 0
    return got


def fetch_gnews(code: str, name: str, *, now: datetime, timeout: float = 5.0, opener=None):
    """產包當下即時抓 Google News RSS（近 30 天、最多 15 則）。回 (DataFrame|None, meta)；逾時 5 秒不重試，任何例外不丟出。
    `opener(url, timeout) -> bytes` 可注入（測試用），預設 urllib.request。"""
    import urllib.parse
    import urllib.request
    import xml.etree.ElementTree as ET
    from email.utils import parsedate_to_datetime
    q = f"{name} {code} when:30d"
    try:
        url = ("https://news.google.com/rss/search?q=" + urllib.parse.quote(q)
               + "&hl=zh-TW&gl=TW&ceid=TW:zh-Hant")
        if opener is None:
            def opener(u, t):
                req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=t) as resp:
                    return resp.read()
        root = ET.fromstring(opener(url, timeout))
        today = now.astimezone(TPE).date()
        start = today - timedelta(days=30)
        rows, seen = [], set()
        for it in root.findall("./channel/item"):
            title = (it.findtext("title") or "").strip()
            link = (it.findtext("link") or "").strip()
            src = (it.findtext("source") or "").strip()
            pub = parsedate_to_datetime(it.findtext("pubDate") or "")
            d = (pub.astimezone(TPE) if pub.tzinfo else pub.replace(tzinfo=timezone.utc).astimezone(TPE)).date()
            if src and title.endswith(" - " + src):
                title = title[: -len(" - " + src)].rstrip()
            if d < start or d > today or title in seen:
                continue
            seen.add(title)
            rows.append((d.strftime("%Y-%m-%d"), title, src, link))
        rows.sort(key=lambda r: r[0], reverse=True)
        df = pd.DataFrame(rows[:15], columns=["date", "title", "source", "link"])
        return df, {"status": "ok", "query": q, "fetched_at": now.astimezone(TPE).strftime("%Y-%m-%dT%H:%M"), "n": int(len(df))}
    except Exception as e:  # noqa: BLE001
        return None, {"status": "未取得", "reason": type(e).__name__, "query": q}


def _nl(s: str) -> bytes:
    """文字檔換行照平台（與 legacy 腳本 Path.write_text／to_csv 的行為一致：Windows＝CRLF、Linux＝LF）。"""
    return s.replace("\n", os.linesep).encode("utf-8")


def _round_floats(o, nd: int = 4):
    """遞迴把 obj 內所有 float round(nd)（整數、字串、bool、None 不動；NaN 照舊）。"""
    if isinstance(o, float):
        return round(o, nd)
    if isinstance(o, dict):
        return {k: _round_floats(v, nd) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_round_floats(v, nd) for v in o]
    return o


def _compact(o) -> str:
    return json.dumps(_round_floats(o), ensure_ascii=False, separators=(",", ":"), default=str)


def _readme(code: str, now_tpe: str, qf_ok: bool) -> str:
    return f"""# {code} 股市雷達分析數據包（給 AI 讀的說明）

先讀 `brief.md`（可直接貼進對話）；analysis／basis 是補充用的完整數據。

產出時間：{now_tpe}。清單、欄位中文、單位、筆數、起訖日見 `manifest.json`（含公司基本資料 `company`）。

## 一、analysis/ ——主體：股市雷達（本系統）對這檔的分析
**全部是本系統規則產出，不是官方數字**；每份附 `rule_version`、`asof`、`rule_note`。你的任務是**解讀與驗證**這些分析，聯網補事件／產業／客戶，發現分析之間矛盾或過期（asof 落後）要指出。引用時請標「本系統」。
- `checklist.json`：四軌體檢（`short` 短線、`swing` 波段、`value` 價值、`deposit` 定存）。每軌：`rows`（組、項目、門檻、現值、狀態）、`summary`（亮點／缺口／待確認／風險命中）、`counts`（成立／未達／無資料／風險命中／總列數）。狀態只有 ✅成立、❌未達、— 無資料、⚠️命中；**不加總、不評分、不給買賣**；短線軌零回測；價值、定存軌取自因子表，`period_end` 可能早於 basis 最新季。
- `fscore.json`：Piotroski F-Score 9 分項各自通過與否、`total_f_score`（缺項已換算回 9 分制）與 `quarter`（季別）。診斷用。
- `price_levels.json`：停損參考（現價 − 2×週 ATR）、日 K 估計的大量成交區（非實際分價成交）、持股停損、60 日籌碼密集區價；還原價基準，附基準日。是規則推算，不是買賣指令。
- `list_status.json`：這檔在各名單（價值／定存持股與候補、短線掃描、月營收成長、估值排行、主動 ETF 旗標）的狀態與名次；`in_list=false` 表示目前不在榜；各名單 asof 不同，見各節。
- `val_card.json`：估值卡（以近四季 EPS 與前瞻 EPS 乘歷史本益比的低／中／高價位區間、現價位置）；是推算，不是目標價。
- `stock_class.json`：企業類型分類（一般／成長／景氣循環等）與理由。
- `factors_value.json`、`factors_deposit.json`：價值／定存軌的因子與判定（單列，`period_end` 為建表所用財報季）。
- `multiples_hist.csv`：每月末倍數歷史（PE／PB 自家重算，`pe_exchange` 為交易所版；`valid_*` 為有效旗標，已排除 excluded 列）；`multiples_summary.json`：近 5 年月末倍數分位（p25／p50／p75，只用有效值，AI 報告保守劇本倍數取 P25～P50）；`eps_revision.json`：前瞻 EPS 修正軌跡。
- 缺的分析檔在 manifest 以 `status: missing` 列出原因，沒有列出的就是都在。
- `market.json`：市場氛圍。國際指數／指標／美股個股（取自 Yahoo Finance，股市雷達每日抓取）與台股大盤（目前為 0050 代理，非加權指數）的最後收盤、起訖日與近 1 個月（21 個交易日）漲跌%；各列 `to` 可能不同。
- `manifest.stale`：本包資料落後提示。非空代表因子表財報季比 basis 最新財報舊，{README_STALE_NEW}；空陣列＝無落後。`manifest.industry_index` 為該股所屬產業指數名稱（對不到為 null）。

## 二、basis/ ——底稿（分析用到、外面拿不到或口徑不同的原始資料）
`prices_adj`（本系統還原價，最近 250 交易日）、`qf`（已拆單季、TTM、比率）、`per`（最近 250 交易日）、`revenue`（最近 60 個月）、`chips`（最近 250 交易日）、`margin`（最近 120 交易日）、`peers`、`dividend_recent`（最近 5 筆現金股利與除息日）、`news`（近 365 天重大訊息主旨）、`gnews`（Google News 標題，產包當下抓）、`pcf`。
1. **時間四種，不要混**：①交易日（價、PER、籌碼、融資券）；②營收所屬月（`revenue.csv` 的 `month`）；③財報季（`period_end`＝季末日）；④資料產出時間（上方，台北）。`revenue.csv` 的 `announced` 是**抓取日，不是公布日**。
2. **單位**：法人買賣（`chips.csv`）是**股**；融資券（`margin.csv`）是**張**（1 張＝1000 股）；成交量是股；財報與營收金額是**元**；`qf.csv` 比率是比例（0.12＝12%）；`peers.csv` 的 `_pct` 欄與殖利率是百分比數字。
3. **還原**：`prices_adj.csv` 是還原價（含除權息並補正分割／面額變更），適合算報酬均線；日線只留最近 250 交易日（長期價格看 `multiples_hist` 的 `price_adj`）。
4. **現金流**：官方原值是年初累計；{"`qf.csv` 已差分成單季並算好近四季（TTM）。`cash_carried=True` 表示該季現金流沿用前季。" if qf_ok else "本版未附 qf，請自行由三表差分。"}
5. **金融業**的毛利率與自由現金流無意義；qf 計算未傳入金融股清單，金融股的 FCF 欄不可用。
6. 財報與營收是官方 MOPS 值（經第三方鏡像取得）；`peers.csv` 同業由官方產業別＋市值前 5 機械挑選，不代表真正競品；`pcf.csv` 是主動式 ETF 每日持股快照中該股的列（私有快照）。
7. 除 `basis/gnews.csv`（產包當下抓的 Google News 標題）外，本包不含網路新抓資料；`news.csv` 較早的部分取自 TSD 備份（重大訊息主旨），其餘為證交所／櫃買中心 OpenAPI 每日收集；缺檔見 manifest。
"""


def build_pack(code: str, *, paths: PackPaths = PackPaths(), now: datetime | None = None,
               rule_version: str = "unknown", news_fetch=None) -> PackResult:
    """組一檔的數據包（不寫檔）。

    流程（順序與 export_pack.py --v2 相同，manifest.files 的順序也要一樣）：
      1. basis/：prices_adj、per、chips、margin、revenue、qf、peers、pcf
         （export_pack 的 company／prices_raw／monthly_raw_close／income／balance／cashflow／dividend 屬 SKIP_V2，不產）
      2. analysis/：stock_class、val_card、factors_value、factors_deposit、multiples_hist、eps_revision、
         checklist、fscore、price_levels、list_status、market（multiples_hist 為 CSV，另有 multiples_summary.json）
      3. manifest.json（pack_version、spec、ticker、generated_at_taipei、data_cutoff、company、industry_index、stale、files）
      4. README.md（export_pack 的 v2 版文字原樣）
    - 每一份用 export_pack 的 safe() 語意：例外 → manifest 記 status=missing＋原因，其他照做，整包不因單檔失敗而失敗。
    - `now` 預設 datetime.now(TPE)；generated_at、asof_today、val_card 的 asof、stale 判斷都用它（測試可固定）。
    - `rule_version`：呼叫端給（app／本機腳本用 `git_rule_version()`），寫成 "tw-hold git <rule_version>"。
    - CSV：pandas to_csv(index=False) 再 encode utf-8；JSON：json.dumps(ensure_ascii=False, indent=1, default=str)。
    - 讀 derived parquet 的地方（factors_value／deposit、multiples_hist、eps_revision 的 analysis 檔、checklist 的
      factor_row、stale 季別檢查）一律用 `paths.derived_parquet`；但 val_card（`val_inputs.card_inputs(..., bundle=bd)`）
      與 D["mh"]（`val_inputs.load_mh(code)`）照 app `_val_card`／`_stock_data` 用 val_inputs 預設目錄，不傳 paths。
    - 讀 derived parquet（四檔）一律 `pd.read_parquet(p, filters=[("ticker", "==", code)])`（四檔 ticker 皆為無後綴字串，2026-11-30 查）
      或等效 pyarrow filter，不准整張讀再篩（1GB RAM）；結果列順序須與 legacy 整張讀再篩相同（filter 保留檔內順序）。
    - bundle 讀取照 export_pack 用 `bundle_data`（模組預設 UPSTREAM）；`paths.upstream` 只給 bundle_data 沒包的直讀
      （company_basic、universe、per／revenue／income 給 peers）。
    - 代號不在 bundle（prices 與 financials 都空）→ 照樣回結果（大多數檔 missing），由 UI 決定要不要給下載。
    """
    for p in (str(_REPO / "app"), str(_REPO)):          # bundle_data／stockcharts／valuation 是 app/ 下的頂層模組
        if p not in sys.path:
            sys.path.insert(0, p)
    import bundle_data as bd
    from app import checklist as cl
    from app import val_inputs as _vi

    now = now or datetime.now(TPE)
    now_tpe = now.strftime("%Y-%m-%d %H:%M:%S (台北)")
    asof_today = now.strftime("%Y-%m-%d")
    rule_ver = f"tw-hold git {rule_version}"
    UP = paths.upstream
    FD = UP / "fundamentals"
    DER, DERP, REF, PCF = paths.derived_json, paths.derived_parquet, paths.reference, paths.pcf

    out: dict[str, bytes] = {}      # 相對路徑 → 內容
    entries: list[dict] = []        # manifest.files 條目
    last_price: dict = {"date": None}

    def tk(df, col="ticker"):
        return df[df[col].astype(str).str.split(".").str[0] == code]

    def dates_of(df, c):
        if c == "month" and c in df.columns and len(df):
            return str(df[c].astype(str).min()), str(df[c].astype(str).max())
        if c and c in df.columns and len(df):
            s = pd.to_datetime(df[c].astype(str), errors="coerce").dropna()
            if len(s):
                return str(s.min().date()), str(s.max().date())
        return None, None

    def put(rel, df, source, cols_zh, date_col=None, note=""):
        df = df.copy()
        for c in df.columns:
            if pd.api.types.is_float_dtype(df[c]):
                df[c] = df[c].round(4)
        out[rel] = df.to_csv(index=False).encode("utf-8")      # pandas 已按平台換行（lineterminator＝os.linesep）
        a, b = dates_of(df, date_col)
        zh = {c: cols_zh.get(c, c) for c in df.columns}
        entries.append({"file": rel, "status": "ok", "rows": int(len(df)), "start": a, "end": b,
                        "columns": zh, "source": source, "note": note})

    def missing(rel, reason, source=""):
        entries.append({"file": rel, "status": "missing", "reason": reason, "source": source})
        logging.debug("MISSING %s %s", rel, reason)

    def safe(rel, fn):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            missing(rel, f"{type(e).__name__}: {e}")
            logging.debug("pack %s 失敗", rel, exc_info=True)

    def jdump(rel, obj, rv, asof, rule_note, source):
        doc = {"rule_version": rv, "asof": asof, "rule_note": rule_note, "source": source, "data": obj}
        out[rel] = _nl(_compact(doc))
        n = len(obj) if isinstance(obj, list) else 1
        entries.append({"file": rel, "status": "ok", "rows": n, "start": None, "end": asof, "source": source,
                        "note": rule_note, "rule_version": rv})

    def clean(o):
        return json.loads(json.dumps(o, ensure_ascii=False, default=str))

    def read_derived(name):
        """derived parquet 一律 ticker filter 讀（1GB RAM，不整張讀）。"""
        return pd.read_parquet(DERP / f"{name}.parquet", filters=[("ticker", "==", code)])

    # ---------------- basis ----------------
    def prices_adj():
        df = bd.prices(code, lookback_days=36500)
        if len(df):
            last_price["date"] = df["date"].max()
        df = df.sort_values("date").tail(TRIM_ROWS["basis/prices_adj.csv"]).copy()
        df["date"] = df["date"].dt.strftime("%Y-%m-%d")
        put("basis/prices_adj.csv", df.drop(columns=["ticker"]), "bundle prices_adj.parquet（還原；經 corporate_actions.adjust_prices）",
            {"date": "交易日", "open": "開（元，還原）", "high": "高（元，還原）", "low": "低（元，還原）", "close": "收（元，還原）", "volume": "成交量（股）"}, "date",
            f"只留最近 {TRIM_ROWS['basis/prices_adj.csv']} 列")
    safe("basis/prices_adj.csv", prices_adj)

    def per():
        df = bd.per_history(code).sort_values("date").tail(TRIM_ROWS["basis/per.csv"]).copy()
        df["date"] = df["date"].dt.strftime("%Y-%m-%d")
        put("basis/per.csv", df.drop(columns=["ticker"]), "bundle per.parquet（交易所 PER/PBR/殖利率；經配股修正）",
            {"date": "交易日", "per": "本益比（倍）", "pbr": "股價淨值比（倍）", "dividend_yield": "殖利率（%）"}, "date",
            f"只留最近 {TRIM_ROWS['basis/per.csv']} 列")
    safe("basis/per.csv", per)

    def chips():
        from reference.chips_guard import fill_dealer
        d = bd._read("chips.parquet", code, True, ["date", "ticker", "foreign_net", "trust_net", "dealer_net", "total_net"])
        d = fill_dealer(d)
        d["date"] = pd.to_datetime(d["date"]).dt.strftime("%Y-%m-%d")
        d = d.drop(columns=["ticker"]).sort_values("date").tail(TRIM_ROWS["basis/chips.csv"])
        put("basis/chips.csv", d, "bundle chips.parquet（證交所三大法人；上櫃自營空白由 fill_dealer 補）",
            {"date": "交易日", "foreign_net": "外資淨買賣（股）", "trust_net": "投信淨買賣（股）", "dealer_net": "自營商淨買賣（股）", "total_net": "三大法人合計（股）"}, "date",
            f"單位是股（app 畫圖才除以 1000 變張）；只留最近 {TRIM_ROWS['basis/chips.csv']} 列")
    safe("basis/chips.csv", chips)

    def margin():
        d = bd._read("margin.parquet", code, True)
        d["date"] = pd.to_datetime(d["date"]).dt.strftime("%Y-%m-%d")
        d = d.drop(columns=["ticker"]).sort_values("date").tail(TRIM_ROWS["basis/margin.csv"])
        put("basis/margin.csv", d, "bundle margin.parquet", {"date": "交易日", "margin_balance": "融資餘額（張）", "margin_buy": "融資買進（張）",
            "margin_sell": "融資賣出（張）", "short_balance": "融券餘額（張）", "short_buy": "融券買進（張）", "short_sell": "融券賣出（張）"}, "date",
            f"本機自 2025-10-23 起；只留最近 {TRIM_ROWS['basis/margin.csv']} 列")
    safe("basis/margin.csv", margin)

    def revenue():
        r = bd._read("revenue.parquet", code, False).drop(columns=["ticker"])
        r["month"] = r["month"].astype(str)
        r["source"] = "revenue.parquet"
        merged = bd.revenue(code)
        mm = merged["month"].dt.strftime("%Y-%m")
        extra = merged[~mm.isin(r["month"])].copy()
        if len(extra):
            extra = pd.DataFrame({"month": extra["month"].dt.strftime("%Y-%m"), "revenue": extra["revenue"], "announced": None, "source": "revenue_mops"})
            r = pd.concat([r, extra], ignore_index=True)
        r = r.sort_values("month").tail(REVENUE_MONTHS)
        put("basis/revenue.csv", r, "bundle revenue.parquet（官方 MOPS，經第三方鏡像取得）＋ data/revenue_mops 補缺月",
            {"month": "營收所屬月 YYYY-MM", "revenue": "月營收（元）", "announced": "抓取日（不是公布日）", "source": "列來源"}, "month",
            f"announced 是抓取日，不是實際公布日；只留最近 {REVENUE_MONTHS} 個月")
    safe("basis/revenue.csv", revenue)

    QF_ZH = {"period_end": "財報季末日", "eps": "單季 EPS（元）", "ttm_eps": "近四季 EPS（元）", "ttm_revenue": "近四季營收（元）", "ttm_net_income": "近四季淨利（元）",
             "ttm_gross_profit": "近四季毛利（元）", "ttm_op_income": "近四季營益（元）", "ttm_pretax_income": "近四季稅前（元）", "ttm_ocf": "近四季營業現金流（元）",
             "ttm_ocf_net": "近四季營業現金流淨額（元）", "ttm_capex": "近四季資本支出（元）", "ttm_fcf": "近四季自由現金流（元）= OCF − |資本支出|",
             "cash_carried": "現金流是否沿用前季（True＝沿用）", "roe": "ROE（近四季淨利/歸母權益，比例）", "roa": "ROA（比例）", "gross_margin": "毛利率（近四季，比例）",
             "debt_ratio": "負債比（比例）", "current_ratio": "流動比（倍）", "asset_turnover": "資產周轉（倍）", "rev_yoy": "近四季營收年增（比例）",
             "ocf": "營業現金流（單季，由年初累計差分，元）", "icf": "投資現金流（單季，元）", "capex": "資本支出（單季，元）", "ocf_ytd": "營業現金流（年初累計，元）",
             "capex_ytd": "資本支出（年初累計，元）", "icf_ytd": "投資現金流（年初累計，元）", "revenue": "單季營收（元）", "gross_profit": "單季毛利（元）",
             "net_income": "單季淨利（元）", "op_income": "單季營益（元）", "pretax_income": "單季稅前（元）", "disclosure_date": "揭露日（估計）",
             "f_score": "Piotroski F 分數（0–9）", "normalized_eps": "近 5 年年度 EPS 均值（元）"}

    def _cls_entry():
        """stock_class.json 裡這檔的項目；讀不到或沒有此股 → None。"""
        try:
            return next((x for x in json.loads((DER / "stock_class.json").read_text(encoding="utf-8"))["stocks"]
                         if x["ticker"] == code), None)
        except Exception:  # noqa: BLE001
            return None

    def qf():
        fin = bd.financials(code)
        q = _vi.stock_qf(fin, _cls_entry())
        q = q.drop(columns=["ticker"], errors="ignore")
        q["period_end"] = pd.to_datetime(q["period_end"]).dt.strftime("%Y-%m-%d")
        put("basis/qf.csv", q, "factors.quarterly_factors(bundle_data.financials)；與個股頁 _stock_data 的 qf 相同呼叫（金融業傳 fin_tickers，ttm_fcf 留空）", QF_ZH, "period_end",
            "現金流單季＝年初累計相鄰季差分；cash_carried 為 True 表示該季現金流沿用前一季；金融業 FCF 無意義；未列中文的欄名同 factors.py")
    try:
        qf()
    except Exception as e:  # noqa: BLE001
        missing("basis/qf.csv", f"import／計算失敗：{type(e).__name__}: {e}；本版未附 qf，請自行由三表差分")

    def peers():
        u = pd.read_parquet(FD / "universe.parquet")
        u["ticker"] = u["ticker"].astype(str)
        me = u[u.ticker == code].iloc[0]
        same = u[(u.industry == me.industry) & (u.ticker != code)].sort_values("market_cap", ascending=False).head(5)
        sel = pd.concat([u[u.ticker == code], same])
        ts = list(sel.ticker)
        per_all = pd.read_parquet(UP / "per.parquet", filters=[("ticker", "in", ts)])
        rev_all = pd.read_parquet(UP / "revenue.parquet", filters=[("ticker", "in", ts)])
        inc_all = pd.read_parquet(FD / "income.parquet", filters=[("ticker", "in", ts)])
        for df in (per_all, rev_all, inc_all):
            df["ticker"] = df["ticker"].astype(str)
        rows = []
        for _, r in sel.iterrows():
            t = r.ticker
            p = per_all[per_all.ticker == t].sort_values("date").tail(1)
            rv = rev_all[rev_all.ticker == t].copy()
            rv["month"] = rv["month"].astype(str)
            rv = rv.sort_values("month")
            yoy = ym = None
            if len(rv):
                ym = rv.iloc[-1]["month"]
                prev = str(int(ym[:4]) - 1) + ym[4:]
                pv = rv[rv.month == prev]
                if len(pv) and pv.iloc[0]["revenue"]:
                    yoy = round((rv.iloc[-1]["revenue"] / pv.iloc[0]["revenue"] - 1) * 100, 2)
            ic = inc_all[inc_all.ticker == t].sort_values("period_end").tail(1)
            gm = gq = None
            if len(ic) and ic.iloc[0]["revenue"]:
                gm = round(ic.iloc[0]["gross_profit"] / ic.iloc[0]["revenue"] * 100, 2)
                gq = str(pd.Timestamp(ic.iloc[0]["period_end"]).date())
            rows.append({"ticker": t, "name": r.stock_name, "is_target": t == code, "market_cap": r.market_cap,
                         "per": p.iloc[0]["per"] if len(p) else None, "pbr": p.iloc[0]["pbr"] if len(p) else None,
                         "dividend_yield": p.iloc[0]["dividend_yield"] if len(p) else None, "per_date": str(pd.Timestamp(p.iloc[0]["date"]).date()) if len(p) else None,
                         "rev_month": ym, "rev_yoy_pct": yoy, "gross_margin_pct": gm, "gross_margin_quarter": gq})
        put("basis/peers.csv", pd.DataFrame(rows), "universe 同產業市值前 5（排除本股）＋本股；各欄取自 per／revenue／income 最新值",
            {"ticker": "代號", "name": "名稱", "is_target": "是否本股", "market_cap": "市值（元）", "per": "本益比（倍）", "pbr": "股價淨值比（倍）",
             "dividend_yield": "殖利率（%）", "per_date": "PER 資料日", "rev_month": "營收所屬月", "rev_yoy_pct": "月營收年增（%，單月 vs 去年同月）",
             "gross_margin_pct": "最近季毛利率（%，單季）", "gross_margin_quarter": "毛利率所屬季末"}, "per_date",
            "同業是依官方產業別＋市值機械挑選，不代表真正競品")
    safe("basis/peers.csv", peers)

    def pcf():
        idx = json.loads((PCF / "_index.json").read_text(encoding="utf-8"))["funds"]
        rows = []
        for fd in sorted(p for p in PCF.iterdir() if p.is_dir()):
            for f in sorted(fd.glob("*.parquet")):
                d = pd.read_parquet(f)
                d = d[d.stock_code.astype(str) == code]
                for _, r in d.iterrows():
                    rows.append({"fund": fd.name, "fund_name": idx.get(fd.name, {}).get("name"), "data_date": str(r.data_date)[:10], "shares": r.shares,
                                 "weight": r.weight, "market_value": r.market_value, "price": r.price, "fund_nav": r.fund_nav})
        if not rows:
            raise RuntimeError("私有 PCF 快照中沒有該股持股列")
        put("basis/pcf.csv", pd.DataFrame(rows), "data/pcf（主動 ETF 每日 PCF，私有快照）",
            {"fund": "基金代號", "fund_name": "基金名稱", "data_date": "資料日", "shares": "持有股數（股）", "weight": "權重（以來源為準）", "market_value": "市值（元）",
             "price": "PCF 當日價（元）", "fund_nav": "基金淨值（元）"}, "data_date")
    safe("basis/pcf.csv", pcf)

    # ---------------- analysis ----------------
    def ours_stock_class():
        j = json.loads((DER / "stock_class.json").read_text(encoding="utf-8"))
        e = [x for x in j["stocks"] if x["ticker"] == code]
        if not e:
            raise RuntimeError("stock_class.json 沒有此股")
        jdump("analysis/stock_class.json", e[0], j.get("rule_version"), j.get("asof"), "本系統的企業類型分類（成長／價值等）與理由；是本系統判斷，不是官方資料", "data/derived/stock_class.json")
    safe("analysis/stock_class.json", ours_stock_class)

    def ours_val_card():
        from screener import val_card
        cls = None
        try:
            cj = json.loads((DER / "stock_class.json").read_text(encoding="utf-8"))
            cls = next((x for x in cj["stocks"] if x["ticker"] == code), None)
        except Exception:  # noqa: BLE001
            pass
        asof = pd.Timestamp(now.date())
        inputs = _vi.card_inputs(code, asof, cls, bundle=bd)
        if "missing" in inputs:
            raise RuntimeError(str(inputs["missing"]))
        card = val_card.build_card(**inputs)
        jdump("analysis/val_card.json", card, "val2（screener/val_card.build_card）", str(asof.date()), "本系統估值卡（價位區間、倍數歷史位置）；是本系統推算，不是官方或目標價", "app 個股頁 _val_card 同一呼叫")
    safe("analysis/val_card.json", ours_val_card)

    def ours_factors(nm):
        d = read_derived(f"factors_{nm}")
        if d.empty:
            raise RuntimeError(f"factors_{nm}.parquet 沒有此股（未進該榜）")
        recs = json.loads(d.to_json(orient="records", date_format="iso", force_ascii=False))
        meta = json.loads((DER / "_meta.json").read_text(encoding="utf-8"))
        jdump(f"analysis/factors_{nm}.json", recs, f"factors_{nm}（依 build_factors.py 現況）", str(meta.get("trading_date")),
              "價值／定存軌的因子與判定；列的 period_end 是該榜建表所用財報季，可能早於 raw 最新季；verdict 等是本系統判斷", f"data/derived/factors_{nm}.parquet")
    for nm in ("value", "deposit"):
        safe(f"analysis/factors_{nm}.json", lambda nm=nm: ours_factors(nm))

    def ours_parq(name, note):
        d = read_derived(name)
        if d.empty:
            raise RuntimeError("無此股列")
        if "date" in d.columns:
            d["date"] = pd.to_datetime(d["date"]).dt.strftime("%Y-%m-%d")
        recs = json.loads(d.to_json(orient="records", force_ascii=False))
        jdump(f"analysis/{name}.json", recs, f"{name}（月度建表）", str(d["month"].max()), note, f"data/derived/{name}.parquet")
    def multiples_hist_csv():
        d = read_derived("multiples_hist")
        if d.empty:
            raise RuntimeError("無此股列")
        if "excluded" in d.columns:
            d = d[~d["excluded"].fillna(False).astype(bool)]
        if "date" in d.columns:
            d["date"] = pd.to_datetime(d["date"]).dt.strftime("%Y-%m-%d")
        d = d[[c for c in MH_COLS if c in d.columns]].sort_values("month")
        put("analysis/multiples_hist.csv", d, "data/derived/multiples_hist.parquet（月度建表）",
            {"month": "月份", "date": "取價日", "price_adj": "還原價（元）", "eps_ttm": "近四季 EPS（元）", "eps_fwd": "前瞻 EPS（元）",
             "bvps": "每股淨值（元）", "pe": "本益比（自家重算）", "pe_fwd": "前瞻本益比", "pb": "股價淨值比（自家重算）",
             "valid_pe": "pe 是否有效", "valid_pe_fwd": "pe_fwd 是否有效", "valid_pb": "pb 是否有效",
             "n_est_ttm": "TTM 預估家數", "n_est_fwd": "前瞻預估家數", "pe_exchange": "交易所版本益比"}, "month",
            f"每月末倍數歷史：PE／PB 為自家用還原價與 TTM EPS 重算（pe_exchange 為交易所版）；eps_fwd 含 1–2 家預估，n_est 小＝不可靠；已排除 excluded 列；rule_version={rule_ver}")
    safe("analysis/multiples_hist.csv", multiples_hist_csv)

    def multiples_summary_json():
        d = read_derived("multiples_hist")
        if d.empty:
            raise RuntimeError("無此股列")
        jdump("analysis/multiples_summary.json", multiples_summary(d), rule_ver, str(d["month"].astype(str).max()),
              "近 5 年月末倍數分位（只用有效值）；AI 報告保守劇本倍數取 P25～P50", "data/derived/multiples_hist.parquet")
    safe("analysis/multiples_summary.json", multiples_summary_json)
    safe("analysis/eps_revision.json", lambda: ours_parq("eps_revision", "前瞻 EPS 隨月份的修正軌跡；n_est_q 為預估季數，event 標示滾動／異常"))

    # ---------------- 多軌體檢／F-Score／價位／名單狀態 ----------------
    def _g(fn, *a):
        try:
            return fn(*a)
        except Exception as e:  # noqa: BLE001
            logging.debug("D 重組失敗 %s %s", getattr(fn, "__name__", fn), e)
            return pd.DataFrame()
    D = {}   # 重組 streamlit_app._stock_data 的同一個 dict（純函式版，不 import streamlit）
    px_, per_, fin_ = _g(bd.prices, code), _g(bd.per_history, code), _g(bd.financials, code)
    D.update({"px": px_, "per": per_, "fin": fin_, "div": _g(bd.dividends, code), "rev": _g(bd.revenue, code), "chips": _g(bd.chips, code),
              "margin": _g(bd.margin, code), "qf": _g(_vi.stock_qf, fin_, _cls_entry()) if not fin_.empty else fin_, "mh": _g(_vi.load_mh, code)})

    def dividend_recent():
        d = _g(bd.dividends, code)
        if d.empty:
            raise RuntimeError("bundle dividend.parquet 沒有此股列")
        d = d[pd.to_numeric(d["year"], errors="coerce").notna()].copy()
        if d.empty:
            raise RuntimeError("bundle dividend.parquet 此股無年度有效列")
        d["year"] = pd.to_numeric(d["year"]).astype(int)
        d["cash"] = d["CashEarningsDistribution"].fillna(0) + d["CashStatutorySurplus"].fillna(0)
        d["ex"] = pd.to_datetime(d["CashExDividendTradingDate"], errors="coerce")
        # 同年度多筆（季配／半年配、0 元占位列）合併：金額加總、除息日取最晚
        g = d.groupby("year").agg(cash=("cash", "sum"), ex=("ex", "max")).reset_index().sort_values("year").tail(5)
        df = pd.DataFrame({"year": g["year"].values, "cash": g["cash"].round(4).values,
                           "ex_date": g["ex"].dt.strftime("%Y-%m-%d").values})
        put("basis/dividend_recent.csv", df, "bundle dividend.parquet（bundle_data.dividends；每股現金股利已配股修正）",
            {"year": "股利所屬年度", "cash": "每股現金股利（元）＝盈餘分配＋公積分配", "ex_date": "除息交易日"}, None,
            "同年度多筆合併（金額加總、除息日取最晚），只留最近 5 個年度；ex_date 空白＝來源無除息日")
    safe("basis/dividend_recent.csv", dividend_recent)

    news_cov: dict | None = None

    def news():
        nonlocal news_cov
        pq = DERP / "material_news.parquet"
        if not pq.exists():
            raise RuntimeError("material_news.parquet 不存在")
        dd = pd.read_parquet(pq, columns=["date"])["date"].dropna()
        if len(dd):
            news_cov = {"from": str(dd.min()), "to": str(dd.max())}
        d = pd.read_parquet(pq, filters=[("stock_id", "==", code)])
        cut = (now - timedelta(days=365)).strftime("%Y-%m-%d")
        d = d[d["date"] >= cut].sort_values(["date", "time"], ascending=False)
        d = d[["date", "time", "subject", "clause", "fact_date", "source"]]
        put("basis/news.csv", d, "data/derived/material_news.parquet（TSD 備份＋證交所／櫃買中心 OpenAPI 每日收集）",
            {"date": "發言日期", "time": "發言時間", "subject": "主旨", "clause": "符合條款（TSD 來源為空）",
             "fact_date": "事實發生日（TSD 來源為空）", "source": "資料來源（tsd／twse_openapi／tpex_openapi）"}, "date",
            "近 365 天重大訊息主旨（只存主旨，不含內文），新到舊；0 列＝期間內無重大訊息")
    safe("basis/news.csv", news)

    def factor_row(track):
        df = read_derived(f"factors_{track}")
        hit = df[df["ticker"].astype(str).str.split(".").str[0] == code]
        return hit.iloc[0].to_dict() if not hit.empty else None

    def active_flag():
        a = json.loads((DER / "active_etf_flags.json").read_text(encoding="utf-8"))
        m = a.get("_meta") or {}
        if not m.get("schema_ok"):
            return None
        ad = m.get("anchor_date")
        if ad and (pd.Timestamp(asof_today) - pd.Timestamp(ad)).days > 4:
            return None
        return (a.get("flags") or {}).get(code) or {}

    def checklist_file():
        aef = active_flag()
        fv, fd = factor_row("value"), factor_row("deposit")
        tracks = {}
        for key, fn, args, label in (("short", cl.short_checks, (D,), "短線"), ("swing", cl.swing_checks, (D,), "波段"),
                                     ("value", cl.value_checks, (fv,), "價值"), ("deposit", cl.deposit_checks, (fd,), "定存")):
            try:
                kw = {"active_etf": aef} if key in ("short", "swing") else {}
                rows = fn(*args, **kw)
                if not rows:
                    raise RuntimeError("無列（資料不足或不在因子表）")
                cnt = {"成立": sum(r["狀態"].startswith("✅") for r in rows), "未達": sum(r["狀態"].startswith("❌") for r in rows),
                       "無資料": sum(r["狀態"] == "— 無資料" for r in rows), "風險命中": sum(r["狀態"].startswith("⚠️") for r in rows), "總列數": len(rows)}
                tracks[key] = {"track": label, "rows": clean(rows), "summary": clean(cl.summarize(rows)), "counts": cnt}
            except Exception as e:  # noqa: BLE001
                tracks[key] = {"track": label, "status": "missing", "reason": f"{type(e).__name__}: {e}", "rows": []}
                missing(f"analysis/checklist.json#{key}", f"{type(e).__name__}: {e}")
        doc = {"rule_version": rule_ver, "asof": asof_today,
               "rule_note": "app/checklist.py 四軌體檢：逐條攤開門檻與現值，只打勾不加總不給買賣；短線軌零回測；價值／定存軌取自因子表（period_end 可能早於 raw 最新季）；本系統規則產出，非官方數字",
               "source": "app/checklist.py short_checks／swing_checks／value_checks／deposit_checks＋summarize；輸入同多軌體檢頁（_stock_data 以 bundle_data 純函式重組、_factor_row、_active_flags）",
               **tracks}
        rel = "analysis/checklist.json"
        out[rel] = _nl(_compact(doc))
        entries.append({"file": rel, "status": "ok", "rows": sum(len(t["rows"]) for t in tracks.values()), "start": None, "end": asof_today,
                        "source": doc["source"], "note": doc["rule_note"], "rule_version": rule_ver})
    safe("analysis/checklist.json", checklist_file)

    def fscore_file():
        import stockcharts as ch
        qf_ = D["qf"]
        if qf_.empty:
            raise RuntimeError("qf 為空")
        last = qf_.iloc[-1]
        tbl = ch.fscore_table(qf_)
        items = []
        for k, lab in ch.F_LABELS.items():
            v = last.get(k)
            items.append({"key": k, "item": lab, "pass": bool(v) if pd.notna(v) else None, "score": int(bool(v)) if pd.notna(v) else None})
        doc = {"quarter": str(pd.Timestamp(last["period_end"]).date()), "total_f_score": None if pd.isna(last.get("f_score")) else float(last["f_score"]),
               "items_passed": sum(1 for i in items if i["pass"]), "items": items, "table_from_app": clean(tbl.to_dict(orient="records")),
               "f_score_partial": None if pd.isna(last.get("f_score_partial")) else float(last["f_score_partial"])}
        jdump("analysis/fscore.json", doc, rule_ver, doc["quarter"], "Piotroski F-Score 9 分項（stockcharts.fscore_table 同一份 qf 最新季）；total_f_score 是 qf 的 f_score（缺項依算出項數換算回 9 分制）；診斷用，不是買賣依據", "app/stockcharts.py fscore_table＋factors.quarterly_factors")
    safe("analysis/fscore.json", fscore_file)

    def levels_file():
        import valuation as va
        px2 = D["px"]
        rk = va.risk_levels(px2)
        if not rk:
            raise RuntimeError("週 ATR 算不出來（資料不足）")
        buyable = False
        try:
            vc2 = json.loads(out["analysis/val_card.json"].decode("utf-8"))["data"]
            buyable = bool(vc2.get("buy_range") and vc2["buy_range"].get("where") == "in")
        except Exception:  # noqa: BLE001
            pass
        hold = None if buyable else va.hold_stop(px2)
        zones = va.volume_zones(px2)
        p = px2.sort_values("date")
        ccp = cl._ccp(p["close"].astype(float), p["volume"].astype(float))
        doc = {"base_date": str(pd.Timestamp(p["date"].iloc[-1]).date()), "buyable_in_buy_range": buyable,
               "risk_levels": clean(rk), "hold_stop": clean(hold), "volume_zones": clean(zones),
               "ccp_60d": {"price": ccp, "window_days": 60, "note": "近 60 日收盤×量直方圖峰值（checklist._ccp，30 箱）"},
               "windows": {"volume_zones_days": va.VP_DAYS, "stop": f"現價 − {va.STOP_WATR_MULT}×週ATR", "hold_stop": "週線持股停損（見 valuation.hold_stop）"}}
        jdump("analysis/price_levels.json", doc, rule_ver, doc["base_date"], "停損參考（現價−2×週ATR，只看波動）、日K估計的大量成交區、持股停損、籌碼密集區價；還原價基準；是本系統規則推算，不是買賣指令", "app/valuation.py risk_levels／hold_stop／volume_zones＋checklist._ccp")
    safe("analysis/price_levels.json", levels_file)

    def list_file():
        def j(f):
            return json.loads((DER / f).read_text(encoding="utf-8"))
        res = {}

        def hit_list(name, f):
            l = j(f)
            m = l.get("_meta", {})
            r = {"asof": m.get("trading_date"), "period": m.get("period")}
            rows = l.get("holdings") or []
            idx = next((i for i, x in enumerate(rows) if str(x.get("ticker")) == code), None)
            r["holdings"] = {"in_list": idx is not None, "rank": None if idx is None else idx + 1, "n": len(rows), "row": clean(rows[idx]) if idx is not None else None}
            cd = l.get("candidates") or {}
            tk_ = lambda lst: [str(x.get("ticker")) if isinstance(x, dict) else str(x) for x in (lst or [])]  # noqa: E731
            ch_ = l.get("changes") or {}
            r["candidates"] = {"likely_in": code in tk_(cd.get("likely_in")), "likely_out": code in tk_(cd.get("likely_out")), "as_if_rebalanced_today": code in tk_(cd.get("as_if_rebalanced_today"))}
            r["changes"] = {"added_this_period": code in tk_(ch_.get("added")), "removed_this_period": code in tk_(ch_.get("removed"))}
            res[name] = r
        hit_list("value_list", "value_list.json")
        hit_list("deposit_list", "deposit_list.json")
        s_ = j("short_scan.json")
        m = s_.get("_meta", {})
        row = next((x for x in s_.get("stocks", []) if str(x.get("ticker")) == code), None)
        dropped = s_.get("dropped")
        in_dropped = code in json.dumps(dropped, ensure_ascii=False) if dropped is not None else None
        res["short_scan"] = {"asof": m.get("asof"), "scanned": m.get("scanned"), "passed": m.get("passed"), "tracking_since": m.get("tracking_since"),
                             "in_list": row is not None, "in_dropped_today": in_dropped, "row": clean(row) if row else None}
        vr = j("value_rank.json")
        found = None
        for gname, rows in (vr.get("groups") or {}).items():
            for i, x in enumerate(rows):
                if str(x.get("ticker")) == code:
                    found = {"group": gname, "rank_in_group": i + 1, "group_n": len(rows), "row": clean(x)}
        # 月營收成長排行：2026-11-20 起併入估值排行第二表（value_rank.json 的 growth）；舊 revenue_watch.json 已停更
        g_ = vr.get("growth") or {}
        g_row = next((x for x in g_.get("rows", []) if str(x.get("ticker")) == code), None)
        res["revenue_growth"] = {"asof": vr.get("asof"), "month": g_.get("month"), "published": g_.get("published"), "total": g_.get("total"),
                                 "provisional": g_.get("provisional"), "top_n": g_.get("top_n"), "in_list": g_row is not None,
                                 "rank": g_row.get("rank") if g_row else None, "row": clean(g_row) if g_row else None,
                                 "note": "估值排行頁的月營收成長榜（單月年增排序、前 top_n）；provisional=true 表示該月公布未達九成、暫排"}
        res["value_rank"] = {"asof": vr.get("asof"), "universe_n": vr.get("universe_n"), "carded_n": vr.get("carded_n"), "in_list": found is not None, "found": found}
        a = j("active_etf_flags.json")
        m = a.get("_meta", {})
        f = (a.get("flags") or {}).get(code)
        res["active_etf_flags"] = {"anchor_date": m.get("anchor_date"), "schema_ok": m.get("schema_ok"), "in_list": f is not None, "flag": clean(f)}
        jdump("analysis/list_status.json", res, rule_ver, asof_today, "這檔在本系統各名單（價值／定存持股與候補、短線掃描、月營收成長、估值排行、主動 ETF 旗標）的狀態與名次；in_list=false 代表目前不在榜，不是資料缺漏；各名單 asof 不同，見各節", "data/derived/*.json")
    safe("analysis/list_status.json", list_file)

    # 公司基本資料併入 manifest（v1.2：不單獨輸出 company.csv）
    try:
        uu = tk(pd.read_parquet(FD / "universe.parquet")).iloc[0]
        cbb = tk(pd.read_parquet(UP / "company_basic.parquet")).iloc[0]
        company_info = {"ticker": code, "name": uu.stock_name, "market": uu.market_type, "industry": uu.industry, "issued_shares": float(uu.issued_shares),
                        "par_value": float(cbb.par_value), "market_cap_yuan": float(uu.market_cap), "mktcap_rank": int(uu.mktcap_rank), "close": float(uu.close),
                        "asof": str(uu.asof_date)[:10], "listed_date": str(uu.listed_date)[:10], "units": "股數＝股；市值＝元；收盤＝元"}
    except Exception as e:  # noqa: BLE001
        company_info = {"status": "missing", "reason": str(e)}

    # ---- basis/gnews.csv（Google News 標題，產包當下即時抓；news_fetch=None＝不抓）----
    gnews_meta: dict = {"status": "未抓（本次產包未啟用）"}
    if news_fetch is not None:
        try:
            gdf, gnews_meta = news_fetch(code, company_info.get("name") or "", now=now)
        except Exception as e:  # noqa: BLE001
            gdf, gnews_meta = None, {"status": "未取得", "reason": type(e).__name__}
        if gnews_meta.get("status") == "ok" and gdf is not None:
            put("basis/gnews.csv", gdf, "Google News RSS（產包當下即時抓，近 30 天，最多 15 則）",
                {"date": "發布日期（台北）", "title": "標題（已去掉媒體尾巴）", "source": "媒體", "link": "連結"}, "date",
                "只有標題，可能混入同名或無關新聞；0 列＝近 30 天查無相關新聞")
        else:
            missing("basis/gnews.csv", f"未取得：{gnews_meta.get('reason') or gnews_meta.get('status')}")

    # ---- analysis/market.json（市場氛圍：國際行情＋台股大盤，近 21 筆漲跌）----
    def market_json():
        INDICES = {"^DJI": "道瓊", "^IXIC": "那斯達克", "^SOX": "費城半導體", "^N225": "日經225", "^HSI": "恆生指數", "^KS11": "韓國KOSPI"}
        GAUGES = {"^VIX": "VIX", "DX-Y.NYB": "美元指數", "^IRX": "美債短天期(13週)", "^TNX": "美債10年", "^TYX": "美債長天期(30年)", "CL=F": "WTI原油"}
        STOCKS = {"AAPL": "Apple", "MSFT": "Microsoft", "GOOGL": "Alphabet", "AMZN": "Amazon", "META": "Meta", "NVDA": "NVIDIA", "TSLA": "Tesla", "MU": "美光"}
        grp = {**{k: ("index", v) for k, v in INDICES.items()}, **{k: ("gauge", v) for k, v in GAUGES.items()}, **{k: ("stock", v) for k, v in STOCKS.items()}}

        def row(sym, name, g, s, src):
            s = s.dropna().sort_index()
            if len(s) < 22:
                return None
            return {"symbol": sym, "name": name, "group": g, "close": round(float(s.iloc[-1]), 4), "to": str(pd.Timestamp(s.index[-1]).date()),
                    "from": str(pd.Timestamp(s.index[-22]).date()), "chg_1m_pct": round(100 * (float(s.iloc[-1]) / float(s.iloc[-22]) - 1), 2), "source": src}
        gm = pd.read_parquet(REF / "global_macro.parquet")
        gm["date"] = pd.to_datetime(gm["date"])
        data = {"index": [], "gauge": [], "stock": [], "tw_market": []}
        for sym, (g, nm) in grp.items():
            sub = gm[gm["symbol"] == sym].set_index("date")["close"]
            r = row(sym, nm, g, sub, "Yahoo Finance")
            if r:
                data[g].append(r)
        # tw-swing 的大盤代理＝0050.TW（market.py MARKET_PROXY），無加權指數檔 → 用 index_0050
        i50 = pd.read_parquet(REF / "index_0050.parquet")
        i50["date"] = pd.to_datetime(i50["date"])
        r = row("0050", "0050（代理大盤，非加權指數）", "tw_market", i50.set_index("date")["close"], "data/reference/index_0050.parquet")
        if r:
            data["tw_market"].append(r)
        asof = max(x["to"] for v in data.values() for x in v)
        jdump("analysis/market.json", data, "market v1（1 個月＝往前第 21 個交易日）", asof,
              "國際行情取自 Yahoo Finance（股市雷達每日抓取）；台股取自 tw-hold data/reference/index_0050.parquet（0050 代理大盤，非加權指數，tw-swing 亦以 0050.TW 為大盤代理）。chg_1m_pct＝100×(P[t]/P[t-21]-1)，from/to 為所用兩個交易日；各列 to 可能不同（時區／休市）",
              "data/reference/global_macro.parquet、index_0050.parquet")
    safe("analysis/market.json", market_json)

    # ---- manifest：industry_index 與 stale ----
    industry_index = {"market": company_info.get("market"), "name": INDUSTRY_INDEX.get((company_info.get("market"), company_info.get("industry")))}
    stale = []
    try:
        fv = read_derived("factors_value")
        inc = bd._read("income.parquet", code, False, ["ticker", "period_end"])
        fpe = pd.Timestamp(fv["period_end"].max())
        lpe = pd.Timestamp(inc["period_end"].max())
        if fpe < lpe:
            stale.append({"item": "factors_value", "period_end": str(fpe.date()), "latest_financial": str(lpe.date())})
    except Exception as e:  # noqa: BLE001
        logging.debug("季別檢查失敗 %s", e)
    sp_ = stale_price(last_price["date"], now)
    if sp_:
        stale.append(sp_)

    # ---------------- README / manifest ----------------
    ends = {f["file"]: f.get("end") for f in entries if f["status"] == "ok"}
    manifest = {"pack_version": PACK_VERSION, "spec": SPEC, "ticker": code, "generated_at_taipei": now_tpe,
                "data_cutoff": {"prices": ends.get("basis/prices_adj.csv"), "revenue_month": ends.get("basis/revenue.csv"),
                                "financials_quarter": ends.get("basis/income.csv") or ends.get("basis/qf.csv"),
                                "per": ends.get("basis/per.csv"), "chips": ends.get("basis/chips.csv")},
                "company": company_info, "industry_index": industry_index, "stale": stale,
                "news_coverage": news_cov, "gnews": gnews_meta, "files": entries}
    mbytes = _nl(json.dumps(manifest, ensure_ascii=False, indent=1))
    out["manifest.json"] = mbytes
    qf_ok = any(f["file"] == "basis/qf.csv" and f["status"] == "ok" for f in entries)
    out["README.md"] = _nl(_readme(code, now_tpe, qf_ok))
    try:      # brief.md 讀的是上面已產出的檔案（含 manifest），再把 brief 一列補進 manifest.files
        btxt = build_brief(out)
        out["brief.md"] = _nl(btxt)
        entries.append({"file": "brief.md", "status": "ok", "rows": btxt.count("\n") + 1, "start": None, "end": None,
                        "source": "build_brief", "note": "由本包其他檔機械組成的摘要，可直接貼進對話；不是官方資料"})
        mbytes = _nl(json.dumps(manifest, ensure_ascii=False, indent=1))
        out["manifest.json"] = mbytes
    except Exception as e:  # noqa: BLE001
        missing("brief.md", f"{type(e).__name__}: {e}", "build_brief")
        mbytes = _nl(json.dumps(manifest, ensure_ascii=False, indent=1))
        out["manifest.json"] = mbytes
    miss = [f["file"] for f in entries if f["status"] == "missing"]
    return PackResult(files=out, manifest=json.loads(mbytes.decode("utf-8")), missing=miss)


_NODATA = "無資料"


def build_brief(files: dict[str, bytes]) -> str:
    """由 build_pack 已產出的檔案（rel path → bytes）組 brief.md 文字。只讀 files，不碰磁碟、不連網。
    任何來源檔缺或欄位缺：該行寫「無資料（缺 <檔名>）」，不丟例外。數字一律取自檔案，不另算（機械基準與上漲空間除外）。"""
    import math

    def jd(name):
        try:
            return json.loads(files[name].decode("utf-8"))
        except Exception:  # noqa: BLE001
            return None

    def jdata(name):
        d = jd(name)
        return d.get("data") if isinstance(d, dict) else None

    def csv(name):
        try:
            return pd.read_csv(io.BytesIO(files[name]))
        except Exception:  # noqa: BLE001
            return None

    def num(x):
        try:
            v = float(x)
            return None if math.isnan(v) else v
        except Exception:  # noqa: BLE001
            return None

    def row(label, fn, src):
        try:
            r = fn()
            if r is None:
                return f"{label}：{_NODATA}（缺 {src}）"
            return f"{label}：{r}"
        except Exception:  # noqa: BLE001
            return f"{label}：{_NODATA}（缺 {src}）"

    def f1(x):
        return f"{x:.1f}"

    def pct1(x):
        return f"{x:+.1f}%"

    mf = jd("manifest.json") or {}
    comp = mf.get("company") if isinstance(mf.get("company"), dict) else {}
    code = mf.get("ticker") or "—"
    name = comp.get("name") or ""
    vc = jdata("analysis/val_card.json")
    ms = jdata("analysis/multiples_summary.json")
    sc = jdata("analysis/stock_class.json")
    qf = csv("basis/qf.csv")
    rev = csv("basis/revenue.csv")
    per_csv = csv("basis/per.csv")
    chips = csv("basis/chips.csv")
    margin = csv("basis/margin.csv")
    price = num((vc or {}).get("price"))
    industry = comp.get("industry") or (sc or {}).get("industry")
    is_fin = None if not industry else ("金融" in str(industry))

    L: list[str] = []
    L.append(f"# {code} {name} 股市雷達摘要（brief v5）".replace("  ", " "))
    L.append("本摘要是股市雷達規則產出，不是官方資料，也不是投資建議。")

    # ---- 資料截止
    L.append("\n## 資料截止")
    dc = mf.get("data_cutoff") if isinstance(mf.get("data_cutoff"), dict) else {}
    L.append(row("股價日", lambda: dc.get("prices"), "manifest.json"))
    L.append(row("營收月", lambda: dc.get("revenue_month"), "manifest.json"))
    L.append(row("財報季", lambda: dc.get("financials_quarter"), "manifest.json"))
    L.append(row("數據包", lambda: f"{mf['pack_version']}，產出 {mf['generated_at_taipei']}", "manifest.json"))
    kind = "金融業" if is_fin else ("非金融業" if is_fin is not None else "金融業與否" + _NODATA)
    dtype = (sc or {}).get("display_type")
    kind2 = f"{dtype}；{kind}" if dtype else kind
    L.append(row("估值路徑", lambda: f"{vc['route']}（{kind2}）", "val_card.json"))

    # ---- 基本資料
    L.append("\n## 基本資料")
    mk_ = comp.get("market")
    mkt_zh = {"twse": "上市", "tpex": "上櫃"}.get(str(mk_).lower(), mk_) if mk_ else None
    L.append(row("市場別", lambda: mkt_zh, "manifest.json"))
    L.append(row("Yahoo 代號", lambda: f"{code}.{'TWO' if str(mk_).lower() == 'tpex' else 'TW'}" if mk_ else None, "manifest.json"))
    L.append(row("產業別", lambda: comp.get("industry"), "manifest.json"))
    L.append(row("市值", lambda: f"{float(comp['market_cap_yuan']) / 1e8:.0f} 億元（市值排名 {comp['mktcap_rank']}）", "manifest.json"))
    L.append(row("上市日", lambda: comp.get("listed_date"), "manifest.json"))

    # ---- 價格與雷達估值
    L.append("\n## 價格與雷達估值")
    L.append(row("現價", lambda: f"{f1(price)}（{vc['px_date']}）", "val_card.json"))

    def curmult():
        t = per_csv.dropna(how="all", subset=["per", "pbr", "dividend_yield"]).sort_values("date").iloc[-1]
        return f"本益比 {num(t['per'])}／淨值比 {num(t['pbr'])}／殖利率 {num(t['dividend_yield'])}%（{t['date']}）"
    L.append(row("目前倍數", curmult, "per.csv"))

    def pr3(key):
        p = vc[key]
        return f"便宜 {f1(p['cheap'])}／合理 {f1(p['fair'])}／偏貴 {f1(p['dear'])}（基準 {p.get('base_name')} {f1(p['base'])}）"
    L.append(row("雷達合理價（近四季 EPS）", lambda: pr3("prices"), "val_card.json"))
    L.append(row("雷達合理價（前瞻 EPS）", lambda: pr3("fwd_prices"), "val_card.json"))

    # ---- 估值材料
    L.append("\n## 雷達三價算法（照抄，不是目標價）")

    def base_lines():
        fp, tp = vc.get("fwd_prices"), vc.get("prices")
        use_fwd = isinstance(fp, dict)
        p = fp if use_fwd else tp
        if not isinstance(p, dict):
            return None
        fair = float(p["fair"])
        mu = p["mults"]
        way = "前瞻" if use_fwd else ("淨值" if p.get("metric") == "pb" else "近四季")
        bn = str(p.get("base_name") or "")
        lab = bn if bn.startswith(way) else f"{way} {bn}"     # base_name 已含「前瞻」時不重複
        out = [f"雷達三價（主路徑，價格梯用這組）：便宜 {f1(float(p['cheap']))}／合理 {f1(fair)}／偏貴 {f1(float(p['dear']))}",
               f"雷達合理價（中）：{f1(fair)}，較現價 {pct1((fair / price - 1) * 100)}",
               f"算法：{lab} {f1(float(p['base']))} × 倍數 {mu[1]}（{p.get('metric')}，窗口 {p.get('window')}）",
               f"雷達倍數：便宜 {mu[0]}／合理 {mu[1]}／偏貴 {mu[2]}"]
        if not use_fwd and vc.get("fwd_note"):
            out.append(f"前瞻：未計算（{vc['fwd_note']}）")
        elif use_fwd and isinstance(tp, dict):
            tf = float(tp["fair"])
            out.append(f"參考（近四季）：合理價 {f1(tf)}，較現價 {pct1((tf / price - 1) * 100)}")
        return chr(10).join(out)
    try:
        bl = base_lines()
    except Exception:  # noqa: BLE001
        bl = None
    L.append(bl if bl is not None else f"雷達合理價（中）：{_NODATA}（缺 val_card.json）")

    # ---- EPS 與倍數
    L.append("\n## EPS 與倍數")

    def eps8():
        t = qf.dropna(subset=["eps"]).tail(8)
        if t.empty:
            return None
        parts = []
        for _, r in t.iterrows():
            d = pd.Timestamp(r["period_end"])
            parts.append(f"{d.year}Q{(d.month - 1) // 3 + 1} {float(r['eps']):.2f}")
        return "　".join(parts)
    L.append(row("近 8 季單季 EPS", eps8, "qf.csv"))

    def eps_flag():
        t = qf.dropna(subset=["eps"]).tail(8)
        if len(t) < 2:
            return None
        vals = []
        for _, r in t.iterrows():
            d = pd.Timestamp(r["period_end"])
            vals.append((f"{d.year}Q{(d.month - 1) // 3 + 1}", float(r["eps"])))
        whys = []
        if any(v < 0 for _, v in vals):
            whys.append("有虧損季")
        imax = max(range(len(vals)), key=lambda i: vals[i][1])
        qmax, vmax = vals[imax]
        rest = [v for i, (_, v) in enumerate(vals) if i != imax]
        if rest:
            med = float(pd.Series([abs(v) for v in rest]).median())
            if (med > 0 and vmax > med * 3) or (med == 0 and vmax > max(rest) * 3):
                whys.append(f"{qmax} 單季 {vmax:.2f} 遠高於其他季")
        if whys:
            return f"⚠ EPS 不穩：{'、'.join(whys)}；可能有一次性損益或循環波動，目標價宜標低信心"
        return None
    try:
        fl = eps_flag()
    except Exception:  # noqa: BLE001
        fl = None
    if fl:
        L.append(fl)

    def mult(k):
        m = ms[k]
        if m.get("p50") is None:
            body = f"P25／P50／P75 {_NODATA}（n={m['n']}）"
        else:
            body = f"P25 {m['p25']}／P50 {m['p50']}／P75 {m['p75']}（n={m['n']}）"
        return body + f"，窗口 {ms['start_month']}～{ms['end_month']}"
    _mlab = {"pe": "pe（價格÷近四季 EPS）",
             "pe_fwd": "pe_fwd（價格÷近 3 季實際＋進行中 1 季估計 EPS，仍是近四季口徑）", "pb": "pb"}
    for k in ("pe", "pe_fwd", "pb"):
        L.append(row(_mlab[k], lambda k=k: mult(k), "multiples_summary.json"))

    # ---- 營收
    L.append("\n## 營收（近 13 個月）")

    def revline():
        r = rev.dropna(subset=["revenue"]).copy()
        r["month"] = r["month"].astype(str)
        m = dict(zip(r["month"], r["revenue"].astype(float)))
        cells = []
        for mo in sorted(m)[-13:]:
            prev = str(int(mo[:4]) - 1) + mo[4:]
            yoy = "—" if not m.get(prev) else f"{(m[mo] / m[prev] - 1) * 100:+.1f}%"
            cells.append(f"{mo} {m[mo] / 1e8:.1f} 年增 {yoy}")
        return "；".join(cells) if cells else None
    L.append(row("月營收（億元）", revline, "revenue.csv"))

    # ---- 獲利品質
    L.append("\n## 獲利品質（近四季）")

    def last_qf():
        return qf.sort_values("period_end").iloc[-1]
    no_gross = False
    if not is_fin and qf is not None:
        try:
            from screener import val_card as _vc
            no_gross = _vc.no_gross_item(qf, False)
        except Exception:
            no_gross = False
    if is_fin:
        L.append("毛利率與自由現金流：金融業不適用")
    else:
        if no_gross:
            L.append(row("毛利率", lambda: "報表無毛利科目", "qf.csv"))
        else:
            L.append(row("毛利率", lambda: f"{num(last_qf()['gross_margin']) * 100:.1f}%（{last_qf()['period_end']}）", "qf.csv"))
    L.append(row("營益率", lambda: f"{num(last_qf()['ttm_op_income']) / num(last_qf()['ttm_revenue']) * 100:.1f}%（近四季營益／營收）", "qf.csv"))
    L.append(row("ROE", lambda: f"{num(last_qf()['roe']) * 100:.1f}%", "qf.csv"))

    def qmargin(col):
        if is_fin:
            return "不適用（金融業）"
        t = qf.dropna(subset=["eps"]).tail(8)
        if t.empty:
            return None
        parts = []
        for _, r in t.iterrows():
            d = pd.Timestamp(r["period_end"])
            rv_, v_ = num(r["revenue"]), num(r[col])
            cell = "—" if rv_ is None or rv_ <= 0 or v_ is None else f"{v_ / rv_ * 100:.1f}%"
            parts.append(f"{d.year}Q{(d.month - 1) // 3 + 1} {cell}")
        return "　".join(parts)
    L.append(row("近 8 季單季毛利率", lambda: qmargin("gross_profit"), "qf.csv"))
    L.append(row("近 8 季單季營益率", lambda: qmargin("op_income"), "qf.csv"))
    if not is_fin:
        L.append(row("自由現金流（億元）", lambda: f"{num(last_qf()['ttm_fcf']) / 1e8:.1f}", "qf.csv"))

    # ---- 獲利來源與現金流（v4）
    L.append("\n## 獲利來源與現金流（近 8 季）")

    def _q8():
        t = qf.dropna(subset=["eps"]).tail(8)
        if t.empty:
            return None
        return [(f"{pd.Timestamp(r['period_end']).year}Q{(pd.Timestamp(r['period_end']).month - 1) // 3 + 1}", r)
                for _, r in t.iterrows()]

    def _col(r, c):
        return num(r[c]) if c in r.index else None

    def nonop():
        if is_fin:
            return "不適用（金融業）"
        if no_gross:
            return "報表無毛利科目（沒有營業利益，算不出業外）"
        q = _q8()
        if q is None:
            return None
        cells, hi = [], []
        for lab, r in q:
            p, o = _col(r, "pretax_income"), _col(r, "op_income")
            if p is None or o is None or p <= 0:
                cells.append(f"{lab} —")
                continue
            v = (p - o) / p * 100
            cells.append(f"{lab} {v:.1f}%")
            if abs(v) >= 30:
                hi.append(lab)
        s = "　".join(cells)
        if hi:
            s += f"\n⚠ 業外占比高：{'、'.join(hi)}（≥30%），這幾季 EPS 變動可能來自業外，不是本業"
        return s
    L.append(row("近 8 季業外占稅前", nonop, "qf.csv"))

    def parent_share():
        q = _q8()
        if q is None:
            return None
        cells, lo = [], []
        for lab, r in q:
            n, p = _col(r, "net_income"), _col(r, "ni_parent")
            if n is None or p is None or n <= 0:
                cells.append(f"{lab} —")
                continue
            v = p / n * 100
            cells.append(f"{lab} {v:.1f}%")
            if v < 80:
                lo.append(lab)
        s = "　".join(cells)
        if lo:
            s += f"\n⚠ 歸母占比低於 80% 的季：{'、'.join(lo)}；合併淨利有一部分屬子公司少數股東，推估 EPS 要乘歸母占比"
        return s
    L.append(row("近 8 季歸母占合併淨利", parent_share, "qf.csv"))

    def shares():
        q = _q8()
        if q is None:
            return None
        caps = [(lab, _col(r, "capital_stock")) for lab, r in q]
        caps = [(lab, v) for lab, v in caps if v is not None]
        if not caps:
            return None
        s = f"股本 {caps[-1][1] / 1e8:.2f} 億元；"
        sh = None
        for lab, r in reversed(q):
            e, p = _col(r, "eps"), _col(r, "ni_parent")
            if e is not None and abs(e) >= 0.1 and p is not None:
                sh = (lab, p / e)
                break
        s += f"加權股數約 {sh[1] / 1e8:.4f} 億股（{sh[0]} 歸母淨利÷EPS）" if sh else "加權股數 無資料"
        vals = [v for _, v in caps]
        if max(vals) > 0 and (max(vals) - min(vals)) / max(vals) > 0.005:
            s += f"\n⚠ 近 8 季股本變動：{vals[0] / 1e8:.2f}→{vals[-1] / 1e8:.2f} 億元，可能有現增、減資或股票股利"
        return s
    L.append(row("股本與股數", shares, "qf.csv"))

    def cash(free):
        if is_fin:
            return "不適用（金融業）"
        q = _q8()
        if q is None:
            return None
        cells = []
        for lab, r in q:
            o = _col(r, "ocf_net")
            if o is None:
                o = _col(r, "ocf")
            if free:
                cx = _col(r, "capex")
                o = None if o is None or cx is None else o - abs(cx)
            cells.append(f"{lab} {'—' if o is None else f'{o / 1e8:.1f}'}")
        return "　".join(cells)
    L.append(row("近 8 季單季營業現金流（億元）", lambda: cash(False), "qf.csv"))
    L.append(row("近 8 季單季自由現金流（億元）", lambda: cash(True), "qf.csv"))

    def annual_fcf():
        if is_fin:
            return "不適用（金融業）"
        if qf is None or "period_end" not in qf.columns:
            return None
        t = qf[pd.to_datetime(qf["period_end"], errors="coerce").dt.month == 12].copy()
        if t.empty:
            return None
        t["_pe"] = pd.to_datetime(t["period_end"])
        t = t.sort_values("_pe").tail(3)
        cells, vals = [], []
        for _, r in t.iterrows():
            v = _col(r, "ttm_fcf")
            vals.append(v)
            if v is None:
                cells.append(f"{r['_pe'].year} —")
                continue
            carried = "cash_carried" in r.index and str(r["cash_carried"]).strip().lower() in ("true", "1", "1.0")
            cells.append(f"{r['_pe'].year} {v / 1e8:.1f}" + ("（沿用前季）" if carried else ""))
        s = "　".join(cells)
        if len(vals) == 3 and all(v is not None and v > 0 for v in vals):
            return s + "；3 年皆為正"
        return s + "；⚠ 未滿 3 年皆為正（技能不做反向 DCF）"
    L.append(row("近 3 年年度自由現金流（億元）", annual_fcf, "qf.csv"))

    # ---- 雷達體檢
    L.append("\n## 雷達體檢")
    ck = jd("analysis/checklist.json")
    for key, lab in (("short", "短線"), ("swing", "波段"), ("value", "價值"), ("deposit", "定存")):
        def tr(key=key):
            t = ck[key]
            c = t["counts"]
            gap = [str(x) for x in (t.get("summary") or {}).get("缺口", [])]
            gtxt = ("、".join(gap[:5]) + (f"…等 {len(gap)} 項" if len(gap) > 5 else "")) if gap else "無"
            return f"成立 {c['成立']}／未達 {c['未達']}／無資料 {c['無資料']}；未達項目：{gtxt}"
        L.append(row(lab, tr, "checklist.json"))

    def fs():
        d = jdata("analysis/fscore.json")
        return f"{num(d['total_f_score']):g} 分（季別 {d['quarter']}）"
    L.append(row("F-Score", fs, "fscore.json"))
    L.append(row("企業分類", lambda: str(sc["display_type"]), "stock_class.json"))

    def lists():
        ls = jdata("analysis/list_status.json")
        hit = []
        for k, lab in (("value_list", "價值名單"), ("deposit_list", "定存名單")):
            v = ls[k]
            if v["holdings"]["in_list"]:
                hit.append(f"{lab}（持股）")
            elif v["candidates"]["likely_in"] or v["candidates"]["as_if_rebalanced_today"]:
                hit.append(f"{lab}（候補）")
        if ls["short_scan"]["in_list"]:
            hit.append("短線掃描")
        if ls["revenue_growth"]["in_list"]:
            hit.append("月營收成長")
        if ls["value_rank"]["in_list"]:
            hit.append("估值排行")
        if ls["active_etf_flags"]["in_list"]:
            hit.append("主動 ETF 旗標")
        return "、".join(hit) if hit else "目前不在任何名單"
    L.append(row("名單", lists, "list_status.json"))

    # ---- 籌碼
    L.append("\n## 籌碼（近 20 交易日）")

    def chip():
        t = chips.sort_values("date").tail(20)
        return "；".join(f"{lab} {int(t[c].sum() / 1000):+d}" for c, lab in
                        (("foreign_net", "外資"), ("trust_net", "投信"), ("dealer_net", "自營")))
    L.append(row("累計買賣超（張）", chip, "chips.csv"))

    def mar():
        t = margin.sort_values("date")["margin_balance"].astype(float).dropna()
        if len(t) < 21:
            return None
        return f"{int(t.iloc[-1])}（20 日變化 {int(t.iloc[-1] - t.iloc[-21]):+d}）"
    L.append(row("融資餘額（張）", mar, "margin.csv"))

    # ---- 市場
    L.append("\n## 市場（近 1 個月）")

    def mk():
        d = jdata("analysis/market.json")
        cells = [f"{r['name']} {r['close']:g} {r['chg_1m_pct']:+.1f}%" for g in ("index", "tw_market", "gauge", "stock") for r in d.get(g, [])]
        if not cells:
            return None
        h = (len(cells) + 1) // 2
        return "；".join(cells[:h]) + "\n" + "；".join(cells[h:])
    L.append(row("行情", mk, "market.json"))

    # ---- 股利與除權息
    L.append("\n## 股利與除權息")

    def divs():
        t = csv("basis/dividend_recent.csv")
        t = t.sort_values("year", ascending=False).head(5)
        cells = []
        for _, r in t.iterrows():
            if pd.isna(r.get("year")):
                continue
            ex = r.get("ex_date")
            extxt = f"（除息 {ex}）" if isinstance(ex, str) and ex else ""
            cells.append(f"{int(r['year'])} {float(r['cash']):g} 元{extxt}")
        return "；".join(cells) if cells else None
    L.append(row("近年現金股利", divs, "dividend_recent.csv"))
    L.append("（每股金額已依配股／減資還原到現行股本，可能與當年公告金額不同；季配／半年配同年度已加總，最新年度可能尚未配完）")

    # ---- 重大訊息
    L.append("\n## 重大訊息（近 90 天，官方公告主旨）")
    nc = mf.get("news_coverage") if isinstance(mf.get("news_coverage"), dict) else None
    nws = csv("basis/news.csv")
    if nc is None or nws is None:
        L.append(f"重大訊息：{_NODATA}（缺 material_news）")
    else:
        try:
            today = pd.Timestamp(str(mf["generated_at_taipei"])[:10])
            start90 = (today - pd.Timedelta(days=90)).strftime("%Y-%m-%d")
            start365 = (today - pd.Timedelta(days=365)).strftime("%Y-%m-%d")
            nws = nws.copy()
            nws["date"] = nws["date"].astype(str)
            nws["time"] = nws["time"].astype(str)
            nws["subject"] = nws["subject"].fillna("").astype(str)
            nws = nws.sort_values(["date", "time"], ascending=False)
            r90 = nws[nws["date"] >= start90]
            n90 = len(r90)
            short = str(nc.get("from") or "9999") > start90
            sfx = "（涵蓋不足 90 天）" if short else ""
            cov = f"資料涵蓋 {nc.get('from')}～{nc.get('to')}"
            if n90 == 0:
                L.append(f"近 90 天無重大訊息（{cov}）{sfx}")
            else:
                L.append(f"{cov}；近 90 天 {n90} 則，列最新 {min(n90, 15)} 則：{sfx}")
                for _, r in r90.head(15).iterrows():
                    sj = str(r["subject"])
                    sj = sj if len(sj) <= 80 else sj[:80] + "…"
                    L.append(f"- {r['date']} {sj}")
                rest = r90.iloc[15:]
                risk = rest[rest["subject"].str.contains(_NEWS_RISK_RE, regex=True)].head(15)
                if len(risk):
                    L.append("- 較早的排雷相關：")
                    for _, r in risk.iterrows():
                        sj = str(r["subject"])
                        sj = sj if len(sj) <= 80 else sj[:80] + "…"
                        L.append(f"- {r['date']} {sj}")
                n_other = n90 - min(n90, 15) - len(risk)
                if n_other > 0:
                    L.append(f"其餘 {n_other} 則未含排雷關鍵字（例行公告）")
            ir = nws[(nws["date"] >= start365) & nws["subject"].str.contains("法人說明會|投資人說明會|法說會", regex=True)]
            L.append(f"近 1 年法說會：{len(ir)} 場" + (f"（最近 {ir.iloc[0]['date']}）" if len(ir) else ""))
            L.append("（只列主旨；內文請至公開資訊觀測站查詢）")
        except Exception:  # noqa: BLE001
            L.append(f"重大訊息：{_NODATA}（缺 material_news）")

    # ---- 新聞標題（Google News，產包當下抓；brief 本身不連網，只讀 manifest.gnews 與 gnews.csv）
    L.append("\n## 新聞標題（Google News，近 30 天，產包當下抓）")
    gm = mf.get("gnews") if isinstance(mf.get("gnews"), dict) else {}
    gdf = csv("basis/gnews.csv")
    if gm.get("status") != "ok":
        L.append(f"新聞：未取得（{gm.get('reason') or gm.get('status') or '無 gnews 記錄'}）")
    elif gdf is None or gdf.empty:
        L.append(f"近 30 天 Google News 無相關新聞（查詢：{gm.get('query')}）")
    else:
        L.append(f"抓取時間 {gm.get('fetched_at')}；查詢「{gm.get('query')}」；共 {len(gdf)} 則")
        for _, r in gdf.iterrows():
            tt = str(r["title"])
            tt = tt if len(tt) <= 60 else tt[:60] + "…"
            L.append(f"- {r['date']}｜{tt}｜{'' if pd.isna(r['source']) else r['source']}")
    L.append("（只有標題，可能混入同名或無關新聞；要用請自行搜尋內文確認）")

    # ---- 同業
    L.append("\n## 同業（官方產業別市值前 5，機械挑選，不代表真正競品）")
    pe_ = csv("basis/peers.csv")
    if pe_ is None:
        L.append(f"同業：{_NODATA}（缺 peers.csv）")
    else:
        def nz(v, suf=""):
            x = num(v)
            return "—" if x is None else f"{x:g}{suf}"
        oth = pe_[~pe_["is_target"].astype(str).str.lower().isin(["true", "1"])]
        if oth.empty:
            L.append(f"同業：{_NODATA}（缺 peers.csv）")
        for _, r in oth.iterrows():
            rm = r.get("rev_month")
            gq = r.get("gross_margin_quarter")
            L.append(f"{r['name']}({r['ticker']})：本益比 {nz(r['per'])}／淨值比 {nz(r['pbr'])}／殖利率 {nz(r['dividend_yield'], '%')}"
                     f"／營收年增 {nz(r['rev_yoy_pct'], '%')}（{rm if isinstance(rm, str) else '—'}）"
                     f"／毛利率 {nz(r['gross_margin_pct'], '%')}（{gq if isinstance(gq, str) else '—'}）")

    # ---- 公布時程
    L.append("\n## 接下來的公布時程（法定期限）")

    def next_rev():
        y, m = int(str(dc["revenue_month"])[:4]), int(str(dc["revenue_month"])[5:7])

        def add(k):
            t = y * 12 + (m - 1) + k
            return f"{t // 12}-{t % 12 + 1:02d}"
        return f"{add(1)} 營收，期限 {add(2)}-10"
    L.append(row("下次月營收", next_rev, "manifest.json"))

    def next_fin():
        q = pd.Timestamp(dc["financials_quarter"])
        y = q.year
        nxt = {(3, 31): ("Q2", f"{y}-08-14"), (6, 30): ("Q3", f"{y}-11-14"),
               (9, 30): ("年報", f"{y + 1}-03-31"), (12, 31): ("Q1", f"{y + 1}-05-15")}[(q.month, q.day)]
        if is_fin:
            return f"{nxt[0]}，期限依金融業法定期限"
        return f"{nxt[0]}，期限 {nxt[1]}"
    L.append(row("下次財報", next_fin, "manifest.json"))

    # ---- 讀法
    L.append("\n## 讀法")
    L.append("AI 報告只需要本摘要＋ai6 技能；同一包的 analysis/、basis/ 是原始數據，供使用者自行查核。")
    L.append("各段數字的來源檔：價格與估值＝val_card；倍數＝multiples_summary；EPS 與獲利＝qf；獲利來源與現金流＝qf；營收＝revenue；"
             "體檢＝checklist、fscore、stock_class、list_status；籌碼＝chips、margin；市場＝market；"
             "基本資料＝manifest；股利＝dividend_recent；重大訊息＝news；新聞標題＝gnews；同業＝peers；時程＝manifest 推算。")
    txt = "\n".join(L) + "\n"
    if len(txt) > BRIEF_MAX_CHARS:
        txt = txt[:BRIEF_MAX_CHARS - 1] + "…"
    return txt


def multiples_summary(mh: pd.DataFrame, months: int = SUMMARY_MONTHS) -> dict:
    """近 months 個月（以 mh.month 最大值往回含本月共 months 個月）有效值的倍數分位（純函式）。
    有效：pe／pe_fwd／pb 各用 valid_pe／valid_pe_fwd／valid_pb==True，值非 NaN，excluded 非 True（欄不存在視為 False）。
    分位 p25／p50／p75（pandas linear）四捨五入 2 位；n < SUMMARY_MIN_N 時三者為 None、n 照填。"""
    m = pd.PeriodIndex(mh["month"].astype(str), freq="M")
    end = m.max()
    start = end - (months - 1)
    inwin = (m >= start) & (m <= end)
    if "excluded" in mh.columns:
        not_excl = ~mh["excluded"].fillna(False).astype(bool).to_numpy()
    else:
        not_excl = True
    res = {"window_months": months, "start_month": str(start), "end_month": str(end)}
    for col, vcol in (("pe", "valid_pe"), ("pe_fwd", "valid_pe_fwd"), ("pb", "valid_pb")):
        if col in mh.columns and vcol in mh.columns:
            ok = inwin & not_excl & mh[vcol].fillna(False).astype(bool).to_numpy()
            vals = pd.to_numeric(mh[col], errors="coerce")[ok].dropna()
        else:
            vals = pd.Series(dtype=float)
        n = int(len(vals))
        if n < SUMMARY_MIN_N:
            res[col] = {"p25": None, "p50": None, "p75": None, "n": n}
        else:
            q = vals.quantile([0.25, 0.5, 0.75])
            res[col] = {"p25": round(float(q.iloc[0]), 2), "p50": round(float(q.iloc[1]), 2), "p75": round(float(q.iloc[2]), 2), "n": n}
    return res


def stale_price(last_price_date, now: datetime) -> dict | None:
    """本股最後交易日（date／Timestamp／字串；None 或 NaT＝沒有價格）距 now 的台北日期 > STALE_PRICE_DAYS 個日曆日
    → {"item": "upstream_bundle", "last_price_date": "YYYY-MM-DD", "note": "本股最後交易日距今超過 4 天"}；
    沒有價格 → {"item": "upstream_bundle", "last_price_date": None, "note": "本股沒有價格資料"}；否則 None。
    build_pack 用 prices_adj（bundle_data.prices 同一份）最後一列日期呼叫它，非 None 就 append 到 stale 最後。"""
    ts = None if last_price_date is None else pd.Timestamp(last_price_date)
    if ts is None or pd.isna(ts):
        return {"item": "upstream_bundle", "last_price_date": None, "note": "本股沒有價格資料"}
    today = (now.astimezone(TPE) if now.tzinfo else now).date()
    if (today - ts.date()).days > STALE_PRICE_DAYS:
        return {"item": "upstream_bundle", "last_price_date": str(ts.date()), "note": "本股最後交易日距今超過 4 天"}
    return None


def to_zip(files: dict[str, bytes]) -> bytes:
    """檔名排序、ZIP_DEFLATED、每個 ZipInfo 的 date_time 固定 (1980,1,1,0,0,0)：同內容 → 同 bytes。"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(files):
            zi = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            z.writestr(zi, files[name])
    return buf.getvalue()


def zip_name(code: str, now: datetime | None = None) -> str:
    """下載檔名：f"{code}_{YYYYMMDD}.zip"（使用者 11/30 要求去掉 pack_）（台北日期）。"""
    now = now or datetime.now(TPE)
    if now.tzinfo:
        now = now.astimezone(TPE)
    return f"{code}_{now:%Y%m%d}.zip"


def brief_name(code: str, day: str | None = None) -> str:
    """摘要檔名：f"{code}_{YYYYMMDD}_brief.md"，日期寫法同 zip_name。day 給 YYYYMMDD 或 YYYY-MM-DD 字串可固定日期。"""
    if day is None:
        prefix = zip_name(code)[:-len(".zip")]
    else:
        prefix = f"{code}_{day.replace('-', '')}"
    return f"{prefix}_brief.md"


def git_rule_version(repo: Path = _REPO) -> str:
    """`git -C repo rev-parse --short HEAD`；失敗（雲端沒 git、timeout 5 秒）回 "unknown"。唯一准用 subprocess 的地方。"""
    import subprocess
    try:
        r = subprocess.run(["git", "-C", str(repo), "rev-parse", "--short", "HEAD"],
                           capture_output=True, text=True, timeout=5)
        return r.stdout.strip() or "unknown" if r.returncode == 0 else "unknown"
    except Exception:  # noqa: BLE001
        return "unknown"
