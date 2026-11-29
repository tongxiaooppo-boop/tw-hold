"""推薦歷史（近 30 個工作日回顧）— tw-hold 三條線的每日快照與檢視模型。

三條線（只記候選／訊號，**模擬單不納入**）：
  swing  = tw-swing 短線（只存分享級欄位：代號／名稱／進場／停損／訊號名稱；本 repo 公開，**不存 rule_id 欄位**；
           訊號名稱沿用 tw-swing 公開分享頁上本來就有的文字，其中含「H2」「V6」這類前綴，這不是新洩漏）
  short  = tw-hold 短線（條件掃描 short_scan.json）
  long   = tw-hold 長波段（swing_list.json 的候選池）——2026-11-30 起不再寫入（舊候選池退役），舊檔保留
  long_v2 = tw-hold 長波段新策略「三條件 S3＋MA60」的**模擬單**（swing_v2.json 主策略：明天買、持有、明天賣）。
           使用者 2026-11-29 定：這條線例外，記模擬單不記候選；濾網中「沒有濾網會買」的不記。

data/history/<asof>.json：{"schema":1,"asof","lines":{"swing":{...},"short":{...},"long":{...}}}
每條線各自封存：第一次寫入後不覆寫（--force 才改，舊版摘要進 revisions）。
**「沒跑」與「空清單」分得開**：該日有該線記錄、n=0、status=ok＝真的沒訊號；交易日沒記錄＝沒跑；
git 歷史撈不到的日子＝not_retained（無資料，不補值）。休市日表是獨立來源（證交所公告），不從已有檔推。
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
HIST_DIR = ROOT / "data" / "history"
SCHEMA = 1
WINDOW = 30
LINES = {"swing": "tw-swing 短線", "short": "tw-hold 短線（條件掃描）", "long": "tw-hold 長波段（候選池）",
         "long_v2": "tw-hold 長波段（三條件 S3＋MA60 模擬單）"}
#: tw-swing 在 2026-09-10～10-14 有規則輸入資料不完整（PE 百分位全缺）——該段零訊號不可信。
SWING_DEGRADED = ("2026-09-10", "2026-10-14")


def _r(x, n=2):
    return round(float(x), n) if isinstance(x, (int, float)) and x == x else None


def short_line(doc: dict, origin: str, min_scanned: int | None = None) -> tuple[str, dict]:
    m = doc.get("_meta") or {}
    stocks = doc.get("stocks") or []
    status, note = "ok", ""
    if not (m.get("has_margin") and m.get("has_chips")):
        status, note = "degraded", "這天缺融資券或法人資料，條件不完整"
    if min_scanned is not None and (m.get("scanned") or 0) < min_scanned:
        status, note = "degraded", f"掃描檔數偏少（{m.get('scanned')}）"
    return m["asof"], {
        "origin": origin, "status": status, "note": note, "n": len(stocks),
        "scanned": m.get("scanned"),
        "candidates": [{"t": x["ticker"], "nm": x.get("name"), "px": _r(x.get("close")),
                        "fs": x.get("first_seen"), "st": x.get("streak_days")} for x in stocks],
        "revisions": []}


def long_line(doc: dict, origin: str) -> tuple[str, dict]:
    m = doc.get("_meta") or {}
    pool = doc.get("candidates_pool") or []
    status, note = ("degraded", "上游資料待補（u1b_pending）") if m.get("u1b_pending") else ("ok", "")
    return m["trading_date"], {
        "origin": origin, "status": status, "note": note, "n": len(pool),
        "candidates": [{"t": x["ticker"], "nm": x.get("name"), "px": _r(x.get("close")),
                        "stop": _r(x.get("risk_stop")), "fs": x.get("first_seen"),
                        "st": x.get("streak_days")} for x in pool],
        "revisions": []}


#: 與 app/swing_v2_view.REASON_TEXT 同步（測試會比對兩者相同；這裡不 import app）
_REASON = {
    "ma20": "連 3 天收盤跌破 20 日線",
    "stop": "從最高收盤回落 25%",
    "ma100": "收盤跌破 100 日線",
    "rank": "動能掉出前 30%",
    "max_hold": "持有滿 120 天且不再符合進場",
    "delist": "停牌或下市，以最後價格結算",
}


def long_v2_line(doc: dict, origin: str) -> tuple[str, dict]:
    """swing_v2.json → (asof, line)。取 strategies 裡 role=='main' 的那一條；找不到 → raise ValueError。
    candidates 每列 {"t", "nm", "act", "px", "ret"}，順序：明天買 → 明天賣 → 持有（各自依代號排序）：
      - next_open.buy 每檔：act="明天開盤買"，px=None，ret=None
      - holdings 中 sell_next_open 有值：act=f"明天開盤賣（{理由}）"（理由用 app.swing_v2_view.REASON_TEXT 的同一份對照——
        **不准 import app**，把對照表複製成本模組常數 _REASON 並在註解寫「與 app/swing_v2_view.REASON_TEXT 同步」，測試會比對兩者相同），
        px=_r(close)，ret=_r(ret, 4)
      - 其餘 holdings：act="持有"，px=_r(close)，ret=_r(ret, 4)
    status 一律 "ok"；note＝_meta.filter.bear 為 True → "濾網中（0050 低於 60 日線），不買新股"，否則 ""。
    n＝len(candidates)；另存 "nav"＝nav_now（int）、"ytd"＝_r(ytd.ret, 4)。asof＝_meta.asof。revisions=[]。"""
    m = doc.get("_meta") or {}
    main = next((s for s in doc.get("strategies") or [] if s.get("role") == "main"), None)
    if main is None:
        raise ValueError("swing_v2.json 沒有 role=main 的策略")
    holds = main.get("holdings") or []
    buys = sorted(((main.get("next_open") or {}).get("buy") or []), key=lambda b: str(b.get("ticker")))
    sells = sorted((h for h in holds if h.get("sell_next_open")), key=lambda h: str(h.get("ticker")))
    keeps = sorted((h for h in holds if not h.get("sell_next_open")), key=lambda h: str(h.get("ticker")))
    cands = [{"t": b["ticker"], "nm": b.get("name"), "act": "明天開盤買", "px": None, "ret": None} for b in buys]
    for h in sells:
        cands.append({"t": h["ticker"], "nm": h.get("name"),
                      "act": f"明天開盤賣（{_REASON.get(h['sell_next_open'], h['sell_next_open'])}）",
                      "px": _r(h.get("close")), "ret": _r(h.get("ret"), 4)})
    for h in keeps:
        cands.append({"t": h["ticker"], "nm": h.get("name"), "act": "持有",
                      "px": _r(h.get("close")), "ret": _r(h.get("ret"), 4)})
    bear = (m.get("filter") or {}).get("bear") is True
    nav = main.get("nav_now")
    return m["asof"], {
        "origin": origin, "status": "ok", "note": "濾網中（0050 低於 60 日線），不買新股" if bear else "",
        "n": len(cands), "candidates": cands,
        "nav": int(nav) if isinstance(nav, (int, float)) else None,
        "ytd": _r((main.get("ytd") or {}).get("ret"), 4),
        "revisions": []}


def swing_line(asof: str, cands: list[dict], origin: str, warnings: list[str] | None = None) -> tuple[str, dict]:
    """cands：[{ticker,name,entry,stop,signal}]（分享 JSON 或 tw-swing csv 轉出，皆不含規則 ID）。"""
    status, note = "ok", ""
    if SWING_DEGRADED[0] <= asof <= SWING_DEGRADED[1]:
        status, note = "degraded", "這段期間 tw-swing 部分規則的輸入資料不完整，零訊號不代表當天沒有符合的股票"
    if warnings:      # tw-swing 自己在清單上標了資料警示（share JSON 的 data_warnings）→ 這天不可信
        status, note = "degraded", "tw-swing 當天標示資料有問題：" + "；".join(warnings)[:300]
    rows, seen = [], {}
    for c in cands:
        t = c["ticker"]
        if t in seen:                       # 同一檔被多條規則觸發：合併訊號名稱，停損取低
            r = seen[t]
            r["sig"] = "、".join(dict.fromkeys([*r["sig"].split("、"), c.get("signal") or ""]))
            if c.get("stop") is not None and r["stop"] is not None:
                r["stop"] = min(r["stop"], _r(c["stop"]))
            continue
        seen[t] = {"t": t, "nm": c.get("name"), "px": _r(c.get("entry")), "stop": _r(c.get("stop")),
                   "sig": c.get("signal") or ""}
        rows.append(seen[t])
    return asof, {"origin": origin, "status": status, "note": note, "n": len(rows),
                  "candidates": sorted(rows, key=lambda x: x["t"]), "revisions": []}


def _digest(line: dict) -> str:
    d = {k: v for k, v in line.items() if k != "revisions"}
    return hashlib.sha256(json.dumps(d, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def add_line(asof: str, key: str, line: dict, *, force: bool = False, out_dir: Path | None = None) -> str:
    """'written' | 'sealed'（該線該日已封存）| 'revised'。"""
    out_dir = out_dir or HIST_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    p = out_dir / f"{asof}.json"
    doc = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"schema": SCHEMA, "asof": asof, "lines": {}}
    res = "written"
    if key in doc["lines"]:
        old = doc["lines"][key]
        # 封存規則：status=ok 才算封存（交接單 §13.3）；degraded 的可被之後的版本取代。
        # live 同一天會 rebuild 好幾次、內容可能不同：同為 live 時以「當天最後一版」為準（頁面上使用者看到的是最終版），
        # 內容有差才留一筆 revisions；回填（backfill-*）不得蓋掉 live。
        replace = force or old.get("status") == "degraded" or (
            old.get("origin") == "live" and line.get("origin") == "live" and _digest(old) != _digest(line))
        if (str(line.get("origin", "")).startswith("backfill") and old.get("origin") == "live"
                and old.get("status") != "degraded" and not force):
            replace = False
        if not replace:
            return "sealed"
        line["revisions"] = old.get("revisions", []) + [
            {"digest": _digest(old), "origin": old.get("origin"), "status": old.get("status")}]
        res = "revised"
    doc["lines"][key] = line
    p.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    return res


def _annotate_streaks(days: list[dict], members: dict[str, set], hol: dict) -> None:
    """每個候選加 fs（進榜日）、st（連續幾個交易日）。往前一個交易日＝前一個平日且不在休市表；
    那天沒有紀錄（沒跑／無資料）就停——不替未知的日子假設有／沒有，所以連續日數是『已知紀錄內的下限』。"""
    for d in days:
        for c in d.get("c") or []:
            n, fs, cur = 1, d["d"], pd.Timestamp(d["d"])
            while True:
                cur = cur - pd.Timedelta(days=1)
                while cur.weekday() > 4 or cur.date().isoformat() in hol:
                    cur = cur - pd.Timedelta(days=1)
                k = cur.date().isoformat()
                if c["t"] in members.get(k, ()):
                    n, fs = n + 1, k
                else:
                    break
            c["st"], c["fs"] = n, fs


def load_view(key: str, asof: pd.Timestamp, hist_dir: Path | None = None, window: int = WINDOW,
              today: str | None = None) -> dict:
    """某條線近 window 個工作日的檢視模型。state：ok／zero／degraded／recomp（含補算）／holiday／pending／notrun／before／not_retained。"""
    hdir = hist_dir or HIST_DIR
    hp = hdir / "_holidays.json"
    try:
        hol = json.loads(hp.read_text(encoding="utf-8")) if hp.exists() else {}
    except Exception:  # noqa: BLE001   休市表損毀不該讓整個回顧崩潰（最多格子顯示成沒跑）
        hol = {}
    got = {}
    for p in hdir.glob("20??-??-??.json"):
        try:
            ln = json.loads(p.read_text(encoding="utf-8")).get("lines", {}).get(key)
        except Exception:  # noqa: BLE001
            continue
        if ln:
            got[p.stem] = ln
    rc = {}                                          # 補算旁檔：事故日用修好的資料事後重算（不改封存紀錄）
    for p in (hdir / "recomputed").glob("20??-??-??.json"):
        try:
            ln = json.loads(p.read_text(encoding="utf-8")).get("lines", {}).get(key)
        except Exception:  # noqa: BLE001
            continue
        if ln:
            rc[p.stem] = ln
    first_live = min((d for d, ln in got.items() if ln.get("origin") == "live"), default=None)
    start = min(got) if got else asof.date().isoformat()
    days = []
    for d in pd.bdate_range(end=asof, periods=window):
        k = d.date().isoformat()
        row = {"d": k, "wd": "一二三四五"[d.weekday()]}
        ln = got.get(k)
        if ln:
            n = ln.get("n", len(ln.get("candidates", [])))
            state = "ok" if n else ("degraded" if ln["status"] == "degraded" else "zero")
            row.update(state=state, n=n, note=ln.get("note", ""), origin=ln.get("origin"), c=ln["candidates"],
                       deg=(ln.get("status") == "degraded" and n > 0))
            if k in rc:
                live_t = {c["t"] for c in ln["candidates"]}
                nrc = len([c for c in rc[k]["candidates"] if c["t"] not in live_t])   # 同一檔已在當時紀錄就不重複算
                row.update(state="recomp", nrc=nrc, n=n + nrc,
                           c=[dict(c, src="當時") for c in ln["candidates"]]
                           + [dict(c, src="補算") for c in rc[k]["candidates"]])
        elif k in hol:
            row.update(state="holiday", note=hol[k])
        elif today and k == today:
            row.update(state="pending")            # 今天還沒到產出時間，不算沒跑
        elif k in rc:                              # 當時沒有紀錄、但有事後補算（例如短線掃描 10/02 才上線，之前的日子用 bundle 重掃）
            cs = rc[k]["candidates"]
            row.update(state="recomp", n=len(cs), nrc=len(cs), origin="recompute", note=rc[k].get("note", ""),
                       c=[dict(c, src="補算") for c in cs])
        elif k < start:
            row.update(state="before")
        elif first_live and k < first_live:
            row.update(state="not_retained")
        else:
            row.update(state="notrun")
        days.append(row)
    if key in ("swing", "short"):      # long 用檔內追蹤器的 first_seen／streak_days（含 git 歷史，比這裡可靠）
        members = {k: {c["t"] for c in ln.get("candidates", [])} for k, ln in got.items()}
        for k, ln in rc.items():
            members.setdefault(k, set()).update(c["t"] for c in ln["candidates"])
        _annotate_streaks(days, members, hol)
    return {"line": key, "label": LINES[key], "asof": asof.date().isoformat(), "days": days}


def search(views: list[dict], q: str) -> tuple[list[str], bool]:
    """代號／名稱搜尋（全形數字先正規化）。回傳 (命中描述, 範圍內是否含輸入不完整的日子)。"""
    k = q.translate({ord(c): ord(c) - 65248 for c in "０１２３４５６７８９"}).strip().lower()
    hits, deg = [], False
    if not k:
        return hits, deg
    for v in views:
        for d in v["days"]:
            deg = deg or d["state"] == "degraded" or bool(d.get("deg"))
            for c in d.get("c") or []:
                if k in str(c["t"]).lower() or k in str(c.get("nm") or "").lower():
                    hits.append(f"{d['d']}　{v['label']}　{c['t']} {c.get('nm') or ''}")
    return hits, deg
