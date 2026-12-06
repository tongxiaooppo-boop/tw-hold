"""自建 zip 發佈前的閘門（B11 起步版）：新的一包不可以比已發佈的那包差。

檢查（任一不過 → exit 1，不上傳；已發佈那包保持不動）：
  1. zip 打得開、內容完整（`testzip`）
  2. 完整日不早於已發佈那包（不可倒退）
  3. 日線檔數不比已發佈那包少超過 2%
  4. 錨點代號（0050、2330 上市；6488 上櫃）都在，且最後一列日期＝完整日、收盤＝官方未還原收盤（最新一天 F＝1）
  5. 法人、融資檔數 > 0
  6. manifest 的 `gaps`（完整日前 14 天內的中間缺日）必須是空的
  7. 法人、融資的最後日（取三個錨點檔）＝完整日——併入雖已用完整日截斷，這裡再驗 zip 本身

通過後把 zip 的 sha256、檔數、完整日寫進 manifest（下游 tw-swing 要比對 sha256 才用，避免讀到傳到一半的 zip）。

    python scripts/selfhost_zip_gate.py --zip merged/data_pack_selfhost.zip --manifest merged/merge_manifest.json \
        --raw merged/raw_prices.parquet [--published published_manifest.json]
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
from datetime import datetime, timezone
import zipfile
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from reference import completeness as cp  # noqa: E402

ANCHORS = {"0050": "TW", "2330": "TW", "6488": "TWO"}
SHRINK_TOL = 0.02
ROWS_TOL = {"inst": 0.10}  # 完整日各表各市場列數相對已發佈那包的容許縮水，預設 0.05（merge 已退回殘缺日，這裡是 zip 層第二道）；
ROWS_TOL_DEFAULT = 0.05    # 2026-11-28 只放寬法人（上櫃日間可 808→755）；merge 重抓確認過的鍵（manifest rows_confirmed）不比
# stock_list 名稱／產業別守門：tw-swing 用 `sector.notna()` 判個股，sector 空掉 = 全宇宙零候選（靜默）
MIN_SECTOR_ABS = 1500      # 個股約 1,968 檔；低於這個絕對下限一律擋
MIN_NAMED_ABS = 1800
UNCLASSIFIED = "未分類（新上市）"      # 與 selfhost_to_datapack.UNCLASSIFIED 同步
MAX_UNCLASSIFIED = 50


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check(zip_path: Path, manifest: dict, raw: pd.DataFrame, published: dict | None) -> tuple[list[str], dict]:
    errs: list[str] = []
    cday = pd.Timestamp(manifest["complete_day"])
    stats: dict = {}
    with zipfile.ZipFile(zip_path) as zf:
        bad = zf.testzip()
        if bad:
            errs.append(f"zip 內容損壞：{bad}")
        names = zf.namelist()
        price_names = [n for n in names if n.startswith("data/") and n.count("/") == 1 and n.endswith((".TW.csv", ".TWO.csv"))]
        stats["price_files"] = len(price_names)
        by_group: dict[str, int] = {}
        for n in price_names:
            code, _, suf = n[len("data/"):-len(".csv")].rpartition(".")
            g = f"{suf}／{'ETF' if code.startswith('00') else '股票'}"
            by_group[g] = by_group.get(g, 0) + 1
        stats["price_files_by_group"] = by_group
        stats["inst_files"] = sum(1 for n in names if n.startswith("data/institutional/"))
        stats["margin_files"] = sum(1 for n in names if n.startswith("data/margin/"))
        for code, mk in ANCHORS.items():
            n = f"data/{code}.{mk}.csv"
            if n not in names:
                errs.append(f"錨點 {n} 不在 zip 裡")
                continue
            df = pd.read_csv(io.BytesIO(zf.read(n)))
            last = df.iloc[-1]
            if pd.Timestamp(last["Date"]) != cday:
                errs.append(f"錨點 {code} 最後日 {last['Date']} ≠ 完整日 {cday.date()}")
                continue
            r = raw[(raw["ticker"] == code) & (pd.to_datetime(raw["date"]) == cday)]
            if r.empty or abs(float(last["Close"]) / float(r["close"].iloc[0]) - 1) > 1e-9:
                errs.append(f"錨點 {code} 最新收盤 {last['Close']} ≠ 官方未還原收盤 {None if r.empty else float(r['close'].iloc[0])}")
    if manifest.get("gaps"):
        errs.append(f"完整日前有中間缺日：{manifest['gaps']}")
    with zipfile.ZipFile(zip_path) as zf:
        names = set(zf.namelist())
        for kind, pat, col in (("inst", "data/institutional/{c}_inst.csv", "date"), ("margin", "data/margin/{c}_margin.csv", "date")):
            lasts = []
            for code in ANCHORS:
                n = pat.format(c=code)
                if n in names:
                    d = pd.read_csv(io.BytesIO(zf.read(n)), encoding="utf-8-sig", usecols=[col])[col]
                    mx = pd.to_datetime(d, errors="coerce").max()
                    if pd.notna(mx):
                        lasts.append(str(mx.date()))
            if not lasts:
                errs.append(f"{kind} 錨點檔都找不到或沒有日期（檔名改版？）——不可靜默略過")
            # 用 max 而非「每個都要等於完整日」：個別錨點本來就可能缺日（6488 法人 2686 列 vs 2330 的 2864 列、0050 沒有融資檔）
            elif max(lasts) != str(cday.date()):
                errs.append(f"{kind} 錨點最後日 {sorted(set(lasts))} 與完整日 {cday.date()} 不一致（最新者應等於完整日）")
    with zipfile.ZipFile(zip_path) as zf:
        if "data/stock_list.csv" not in zf.namelist():
            errs.append("zip 裡沒有 data/stock_list.csv")
        else:
            sl = pd.read_csv(io.BytesIO(zf.read("data/stock_list.csv")), dtype=str, keep_default_na=False)
            stats["stock_list_named"] = int((sl["name"].str.strip() != "").sum())
            sec = sl["sector"].str.strip()
            n_unc = int((sec == UNCLASSIFIED).sum())
            # 「未分類（新上市）」是補位標籤，不算真的有產業別——否則來源全斷時補位會讓下限照樣過
            stats["stock_list_sector"] = int(((sec != "") & (sec != UNCLASSIFIED)).sum())
            stats["stock_list_unclassified"] = n_unc
            if n_unc > MAX_UNCLASSIFIED:
                errs.append(f"stock_list 補位「{UNCLASSIFIED}」{n_unc} 檔 > {MAX_UNCLASSIFIED}（正常約 16 檔）——名稱／產業別來源斷了")
            if stats["stock_list_sector"] < MIN_SECTOR_ABS:
                errs.append(f"stock_list 有產業別的只有 {stats['stock_list_sector']} 檔 < {MIN_SECTOR_ABS}"
                            "（tw-swing 以產業別判個股，空掉會讓全宇宙零候選）")
            if stats["stock_list_named"] < MIN_NAMED_ABS:
                errs.append(f"stock_list 有名稱的只有 {stats['stock_list_named']} 檔 < {MIN_NAMED_ABS}")
    if stats["inst_files"] == 0 or stats["margin_files"] == 0:
        errs.append(f"法人／融資檔數為 0：{stats}")
    if published:
        if cday < pd.Timestamp(published["complete_day"]):
            errs.append(f"完整日倒退：{cday.date()} < 已發佈 {published['complete_day']}")
        old = (published.get("zip") or {}).get("price_files")
        if old and stats["price_files"] < old * (1 - SHRINK_TOL):
            errs.append(f"日線檔數縮水：{stats['price_files']} < 已發佈 {old} × {1 - SHRINK_TOL}")
        pz = published.get("zip") or {}
        if pz.get("price_files_by_group"):          # 第一次（已發佈沒這欄）不判
            errs += [f.detail for f in cp.groups_vs_prev("zip 日線", stats["price_files_by_group"], pz["price_files_by_group"],
                                                         ratio=1 - SHRINK_TOL, min_prev=5, level="block")]
        for k in ("inst_files", "margin_files"):
            errs += [f"{k}：{f.detail}" for f in cp.count_vs_prev("zip 檔數", stats[k], pz.get(k), max_drop=0.05, level="block")]
        confirmed = set(manifest.get("rows_confirmed") or [])
        for k, oldn in (published.get("cday_rows") or {}).items():
            if k not in (manifest.get("cday_rows") or {}) and k not in confirmed:
                errs.append(f"完整日分格消失：{k}（已發佈 {oldn} 列）")
        for k, n in (manifest.get("cday_rows") or {}).items():
            if k in confirmed:                      # merge 已向官方重抓確認這天就是這麼多列
                continue
            tol = ROWS_TOL.get(k.split(".")[0], ROWS_TOL_DEFAULT)
            oldn = (published.get("cday_rows") or {}).get(k)
            if oldn and n < oldn * (1 - tol):
                errs.append(f"完整日列數縮水（半邊殘缺？）：{k} {n} < 已發佈完整日 {oldn} × {1 - tol}")
        for k, label in (("stock_list_sector", "產業別"), ("stock_list_named", "名稱")):
            oldn = (published.get("zip") or {}).get(k)
            if oldn and stats.get(k, 0) < oldn * (1 - SHRINK_TOL):
                errs.append(f"stock_list {label}縮水：{stats.get(k)} < 已發佈 {oldn} × {1 - SHRINK_TOL}")
    return errs, stats


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--zip", required=True)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--raw", required=True)
    ap.add_argument("--published")
    a = ap.parse_args(argv)
    zp, mp = Path(a.zip), Path(a.manifest)
    man = json.loads(mp.read_text(encoding="utf-8"))
    pub = json.loads(Path(a.published).read_text(encoding="utf-8")) if a.published and Path(a.published).exists() else None
    raw = pd.read_parquet(a.raw, columns=["ticker", "date", "close"])
    errs, stats = check(zp, man, raw, pub)
    if errs:
        for e in errs:
            print(f"::error::zip 閘門：{e}", file=sys.stderr)
        return 1
    man["zip"] = {"name": zp.name, "sha256": sha256(zp), "bytes": zp.stat().st_size, **stats}
    man["published_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")    # R4：影子期統計每個完整日的發佈時間
    mp.write_text(json.dumps(man, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[gate] 通過：完整日 {man['complete_day']}、{stats}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
