"""個股「AI 數據包」組包（規格：d:/g/claude/ai talk/t1/DECISION.md v1.2；來源腳本 ai talk/tools/export_pack.py --v2）。

【框架由 Opus 定（2026-11-30），實作者不得改介面／常數名／回傳型別】
- app 個股查詢頁的「下載數據包」按鈕與本機 `ai talk/tools/export_pack.py` **共用這一支**，不准另寫第二套。
- 純函式：不 import streamlit、不寫檔、不呼叫 git／gh／網路（網路只在 `ensure_derived`）。
- 只輸出 v1.2（analysis/＋basis/），v1（raw/＋ours/）不再支援。
- 輸出內容必須與 export_pack.py --v2（2026-11-30 版，備份 `ai talk/tools/export_pack_legacy.py`）逐檔一致，
  唯一允許的差異見 `KNOWN_DIFFS`。

Streamlit Cloud 只有 1GB RAM：讀 bundle 一律走 `bundle_data._read`／pyarrow filters，不整張讀大表
（universe／company_basic 小表例外，照 export_pack 現況）。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
TPE = timezone(timedelta(hours=8))
PACK_VERSION = "v1.2"
SPEC = "ai talk/t1/DECISION.md"
DERIVED_RELEASE = "https://github.com/tongxiaooppo-boop/tw-hold/releases/download/derived-latest"
DERIVED_PARQUETS = ("factors_value.parquet", "factors_deposit.parquet",
                    "multiples_hist.parquet", "eps_revision.parquet")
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
INDUSTRY_INDEX: dict[tuple[str, str], str] = {}   # TODO(Sonnet)：照抄 export_pack.py 第 66–99 行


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
    回 {檔名: 現在有沒有檔}。行為與 val_inputs.ensure_multiples 相同（那支只管兩檔，這支管四檔）；
    `fetch(url, dest)` 可注入（測試用），預設 urllib.request.urlretrieve。"""
    raise NotImplementedError


def build_pack(code: str, *, paths: PackPaths = PackPaths(), now: datetime | None = None,
               rule_version: str = "unknown") -> PackResult:
    """組一檔的數據包（不寫檔）。

    流程（順序與 export_pack.py --v2 相同，manifest.files 的順序也要一樣）：
      1. basis/：prices_adj、per、chips、margin、revenue、qf、peers、macro_global、pcf
         （export_pack 的 company／prices_raw／monthly_raw_close／income／balance／cashflow／dividend 屬 SKIP_V2，不產）
      2. analysis/：stock_class、val_card、factors_value、factors_deposit、multiples_hist、eps_revision、
         checklist、fscore、price_levels、list_status、market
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
    raise NotImplementedError


def stale_price(last_price_date, now: datetime) -> dict | None:
    """本股最後交易日（date／Timestamp／字串；None 或 NaT＝沒有價格）距 now 的台北日期 > STALE_PRICE_DAYS 個日曆日
    → {"item": "upstream_bundle", "last_price_date": "YYYY-MM-DD", "note": "本股最後交易日距今超過 4 天"}；
    沒有價格 → {"item": "upstream_bundle", "last_price_date": None, "note": "本股沒有價格資料"}；否則 None。
    build_pack 用 prices_adj（bundle_data.prices 同一份）最後一列日期呼叫它，非 None 就 append 到 stale 最後。"""
    raise NotImplementedError


def to_zip(files: dict[str, bytes]) -> bytes:
    """檔名排序、ZIP_DEFLATED、每個 ZipInfo 的 date_time 固定 (1980,1,1,0,0,0)：同內容 → 同 bytes。"""
    raise NotImplementedError


def zip_name(code: str, now: datetime | None = None) -> str:
    """下載檔名：f"pack_{code}_{YYYYMMDD}.zip"（台北日期）。"""
    raise NotImplementedError


def git_rule_version(repo: Path = _REPO) -> str:
    """`git -C repo rev-parse --short HEAD`；失敗（雲端沒 git、timeout 5 秒）回 "unknown"。唯一准用 subprocess 的地方。"""
    raise NotImplementedError
