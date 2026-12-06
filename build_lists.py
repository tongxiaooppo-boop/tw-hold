"""screen 結果 → `data/derived/*_list.json`（Streamlit app 只讀這裡）。

M0.5 + M2。價值 / 定存兩清單來自 `build_factors.screen_all()`；長波段是 M1，這裡空。

## 季表 + 候補（PRD §6.1「月看季換」/ §3.2）

**成分每季凍結**——只在換股日（PRD §6.1：3/31、6/1、9/1、12/1（2026-12-01 起；之前 5/15、8/14、11/14），財報公告後）
重算 `holdings`（前 15、單一產業 ≤ 40%）。換股日輸出正式「新進 / 移除 + 原因 +
換手率」。期間內每次 rebuild：`holdings` 的**代號不動**，只用當下資料刷新每檔的
現價 / verdict / 買價；另外算 `candidates`——「若今天重選誰會進 / 誰會出」，
這是提示、**不進正式變動表**。

用法：
    python build_lists.py
"""
from __future__ import annotations

import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd

from build_factors import DERIVED, _read_bundle_ohlc, screen_all
from screener.swing_paper import build as build_swing_paper
from screener.swing_stops import update_stops

#: 舊長波段出場觀察表＋模擬單開關（2026-11-29 停算，見 main 內註解）
OLD_SWING_STOPS_ON = False

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

N = 15                                        # 成分檔數（使用者裁決 2026-09-08）
INDUSTRY_CAP = 0.40                            # 單一產業上限（PRD §6.1 / §7.4）
#: 換股日（2026-12-01 起，使用者 2026-11-22 拍板）：季報換股日挪到**金控**法定期限＋1 天
#: （金控 Q1/Q2/Q3 期限 5/31、8/31、11/30；一般股 5/15、8/14、11/14 早已到齊），全市場同一天換。
#: 年報 3/31 不變（金控年報期限 3/16 比一般股早，3/31 時早已到齊）。
REBALANCE_MD = [(3, 31), (6, 1), (9, 1), (12, 1)]
#: 舊換股日（asof < SCHEDULE_SWITCH 一律用這組，讓 2026-11-14 期維持凍結到 12/1）。
REBALANCE_MD_OLD = [(3, 31), (5, 15), (8, 14), (11, 14)]
SCHEDULE_SWITCH = date(2026, 12, 1)
#: 金控 13 家（產業別只有「金融保險業」，分不出金控，所以寫死）。新設／合併金控要手動改這裡。
from reference.corporate_actions import HOLDCO  # noqa: E402  金控名單唯一來源
from reference.tpe_time import taipei_date  # noqa: E402
#: 換股日後金控新季財報還沒到齊 → 最多等幾天；滿了照換，缺的金控標「沿用舊季」。
HOLDCO_WAIT_DAYS = 14

#: 每個清單在 holdings / candidates 裡揭露的欄位（存在才帶）。
VALUE_COLS = ["name", "close", "market_cap", "verdict", "value_score", "f_score", "roe", "norm_pe",
              "norm_ey", "fcf_yield", "ev_ebit", "net_cash_to_mktcap", "gross_margin",
              "industry", "cheap_threshold", "valuation_ceiling", "upside_pct",
              "cyclical_peak_flag", "eps_basis_suspect", "industry_headwind",
              "industry_ret_6m", "pe_p30", "pe_p70", "pe_market",
              "peer_metric_median", "peer_rank", "peer_n",
              "buy_low", "buy_high", "buy_note", "reject_reason"]
DEPOSIT_COLS = ["name", "close", "market_cap", "verdict", "safety_score", "cur_yield", "yield_floor",
                "est_buy_price", "buy_low", "buy_high", "buy_note", "industry",
                "fill_rate", "ret3y_incl", "avg_yield_3y", "avg_yield_5y",
                "yield_pctile_5y", "div_years", "last_cash_dividend", "fcf_yield",
                "ann_vol", "roe", "payout_ratio_ttm", "cyclical_penalty",
                "debt_ratio", "industry_headwind", "industry_ret_6m", "reject_reason"]


def current_rebalance(asof: date) -> date:
    """asof 當下所屬期間的換股日（<= asof 的最近一個換股日）。

    asof < SCHEDULE_SWITCH → 只看 REBALANCE_MD_OLD；asof ≥ SCHEDULE_SWITCH → 只看 REBALANCE_MD
    中 ≥ SCHEDULE_SWITCH 的日期，沒有就退回舊表（實際上 asof ≥ 12/1 一定有 2026-12-01）。
    例：2026-11-22→2026-11-14、2026-12-01→2026-12-01、2027-03-30→2026-12-01、2027-05-20→2027-03-31、
    2027-08-31→2027-06-01。"""
    if asof < SCHEDULE_SWITCH:
        table = REBALANCE_MD_OLD
        cands = [date(y, m, d) for y in (asof.year - 1, asof.year) for m, d in table]
        return max(c for c in cands if c <= asof)
    cands = [date(y, m, d) for y in (asof.year - 1, asof.year) for m, d in REBALANCE_MD]
    cands = [c for c in cands if SCHEDULE_SWITCH <= c <= asof]
    if cands:
        return max(cands)
    cands = [date(y, m, d) for y in (asof.year - 1, asof.year) for m, d in REBALANCE_MD_OLD]
    return max(c for c in cands if c <= asof)


def target_quarter_end(rb: date) -> date:
    """換股日要用的財報季末。新表：3/31→前一年 12/31、6/1→3/31、9/1→6/30、12/1→9/30；
    舊表：5/15→3/31、8/14→6/30、11/14→9/30（3/31 同新表）。不在兩表的日期 → ValueError。"""
    if (rb.month, rb.day) == (3, 31):
        return date(rb.year - 1, 12, 31)
    new = {(6, 1): date(rb.year, 3, 31), (9, 1): date(rb.year, 6, 30), (12, 1): date(rb.year, 9, 30)}
    old = {(5, 15): date(rb.year, 3, 31), (8, 14): date(rb.year, 6, 30), (11, 14): date(rb.year, 9, 30)}
    key = (rb.month, rb.day)
    if key in new and rb >= SCHEDULE_SWITCH:
        return new[key]
    if key in old and rb < SCHEDULE_SWITCH:
        return old[key]
    raise ValueError(f"不是換股日：{rb}")


def holdco_missing(holdco_latest: dict[str, str | None], rb: date) -> list[str]:
    """換股日 rb 時，新季財報還沒到的金控（排序後的代號清單）。

    holdco_latest：{金控代號: 該檔最新一季「eps 或 net_income 有值」的季末 ISO 日期，或 None}
    （由 build_factors.screen_all 的 context["holdco_latest"] 提供；只含 HOLDCO 內的代號）。
    判定：tq = target_quarter_end(rb)，prev = tq 的上一季季末；
    - 最新季 ≥ tq → 已到；
    - 最新季 == prev → 缺（列入）；
    - 最新季 < prev 或 None → 不算（已下市／合併、或本來就沒資料，例 2888 新光金），不擋換股。"""
    tq = target_quarter_end(rb)
    pm = tq.month - 3 if tq.month > 3 else 12
    py = tq.year if tq.month > 3 else tq.year - 1
    prev = date(py, pm, 31 if pm in (3, 12) else 30)
    out = []
    for tk, latest in holdco_latest.items():
        if not latest:
            continue
        ld = date.fromisoformat(str(latest)[:10])
        if ld >= tq:
            continue
        if ld == prev:
            out.append(tk)
    return sorted(out)


def rebalance_status(asof: date, held: set[date] | None = None,
                     holdco_latest: dict[str, str | None] | None = None) -> dict:
    """實際生效的換股日＋金控等待狀態。回傳 {"period": date, "waiting": [代號], "stale": [代號]}。

    從 period = current_rebalance(asof) 開始，迴圈：
    1. period 在 held（rebalance_hold.txt）→ period = current_rebalance(period − 1 天)，繼續；
    2. holdco_latest 不是 None 且 period ≥ SCHEDULE_SWITCH：miss = holdco_missing(holdco_latest, period)；
       - miss 非空且 asof < period + HOLDCO_WAIT_DAYS 天 → waiting = miss，period 往前退一期，繼續
         （退回的那一期不再檢查金控，直接停在那裡——它當時已經換過了）；
       - miss 非空且 asof ≥ period + HOLDCO_WAIT_DAYS 天 → stale = miss，停；
    3. 其他 → 停。
    holdco_latest 為 None（測試／舊 context）＝不做金控檢查。waiting／stale 預設空清單。"""
    held = set() if held is None else held
    period = current_rebalance(asof)
    waiting: list[str] = []
    stale: list[str] = []
    skip_holdco = False
    for _ in range(50):
        if period in held:
            period = current_rebalance(period - timedelta(days=1))
            continue
        if holdco_latest is not None and not skip_holdco and period >= SCHEDULE_SWITCH:
            miss = holdco_missing(holdco_latest, period)
            if miss:
                if asof < period + timedelta(days=HOLDCO_WAIT_DAYS):
                    waiting = miss
                    period = current_rebalance(period - timedelta(days=1))
                    skip_holdco = True
                    continue
                stale = miss
        break
    return {"period": period, "waiting": waiting, "stale": stale}


#: 暫緩換股：檔內列出的換股日（每行一個 ISO 日期，# 開頭為註解）先不換，沿用上一期成分。
#: 用途：官方財報還沒補齊（例 2026Q3 金控缺），等人工確認後刪掉該行再 rebuild 才重算。
HOLD_FILE = Path(__file__).resolve().parent / "rebalance_hold.txt"


def _held_periods(path: Path | None = None) -> set[date]:
    p = path or HOLD_FILE
    if not p.exists():
        return set()
    out = set()
    for line in p.read_text(encoding="utf-8").splitlines():
        s = line.split("#", 1)[0].strip()
        if s:
            out.add(date.fromisoformat(s))
    return out


def effective_rebalance(asof: date, held: set[date] | None = None,
                        holdco_latest: dict[str, str | None] | None = None) -> date:
    """實際生效的換股日（rebalance_status 的 period）。held 為 None → 讀 HOLD_FILE。"""
    held = _held_periods() if held is None else held
    return rebalance_status(asof, held, holdco_latest)["period"]


def select_composition(df: pd.DataFrame, score: str, has_industry: bool) -> list[str]:
    """過門檻 & 在宇宙內的，按 `score` 由高到低取前 N；單一產業滿 40%（N×0.4）就跳過。"""
    ok = df[df["passes"] & df["in_top500"]].sort_values(score, ascending=False)
    max_per_ind = int(N * INDUSTRY_CAP)        # 15 × 0.4 = 6
    picked: list[str] = []
    ind_n: dict[str, int] = {}
    for _, r in ok.iterrows():
        if len(picked) >= N:
            break
        ind = r.get("industry") or "未分類"
        if has_industry and ind_n.get(ind, 0) >= max_per_ind:
            continue
        picked.append(str(r["ticker"]))
        ind_n[ind] = ind_n.get(ind, 0) + 1
    return picked


def _cell(v):
    if v is None:
        return None
    if not isinstance(v, str):
        try:
            if pd.isna(v):
                return None
        except (TypeError, ValueError):
            pass
    if hasattr(v, "item"):                     # numpy 純量 → Python 原生型別
        v = v.item()
    if isinstance(v, bool):
        return v
    if isinstance(v, float):
        return round(v, 4)
    return v


def _rows_for(df: pd.DataFrame, tickers: list[str], score: str,
              cols: list[str]) -> list[dict]:
    """取指定 tickers 的列（用當下資料），按 `score` 由高到低。清單裡沒有的 ticker
    給一個 stub（下季會被移除）。"""
    di = df.set_index(df["ticker"].astype(str))
    keep = [c for c in cols if c in df.columns]
    out = []
    for tk in tickers:
        if tk not in di.index:
            out.append({"ticker": tk, "verdict": "已不在清單資料中（下季移除）"})
            continue
        r = di.loc[tk]
        out.append({"ticker": tk, **{c: _cell(r[c]) for c in keep}})
    out.sort(key=lambda d: (d.get(score) is None, -(d.get(score) or 0)))
    return out


def _rebalance_changes(new_tks: list[str], prev_tks: list[str],
                       df: pd.DataFrame) -> dict:
    """換股日的正式變動：新進 / 移除（每檔原因）/ 換手率。"""
    added = sorted(t for t in new_tks if t not in prev_tks)
    removed = sorted(t for t in prev_tks if t not in new_tks)
    di = df.set_index(df["ticker"].astype(str))
    rem = []
    for t in removed:
        if t not in di.index:
            why = "掉出可投資宇宙或資料缺"
        elif not bool(di.loc[t, "passes"]):
            why = f"觸發硬門檻：{di.loc[t, 'reject_reason']}"
        else:
            why = f"分數掉出前 {N}"
        rem.append({"ticker": t, "reason": why})
    turnover = (len(added) + len(removed)) / (2 * N) if prev_tks else 1.0
    return {"added": added, "removed": rem, "turnover_pct": round(turnover, 3)}


def _candidates(df: pd.DataFrame, score: str, holding_tks: list[str],
                has_industry: bool) -> dict:
    """若今天就換股，誰會進 / 誰會出（提示，不進正式變動表）。"""
    today = select_composition(df, score, has_industry)
    di = df.set_index(df["ticker"].astype(str))
    out = []
    for t in holding_tks:
        if t in today:
            continue
        if t not in di.index or not bool(di.loc[t, "passes"]):
            why = "已觸發硬門檻" if t in di.index else "資料缺"
        else:
            why = "分數掉出前 15"
        out.append({"ticker": t, "reason": why})
    return {
        "likely_in": sorted(t for t in today if t not in holding_tks),
        "likely_out": out,
        "as_if_rebalanced_today": today,
    }


def _diff_simple(name: str, current: list[dict]) -> dict:
    prev_p = DERIVED / f"{name}_list.json"
    prev_tk: set[str] = set()
    if prev_p.exists():
        try:
            prev_tk = {h["ticker"] for h in
                       json.loads(prev_p.read_text(encoding="utf-8")).get("holdings", [])}
        except Exception:
            pass
    cur_tk = {h["ticker"] for h in current}
    return {"added": sorted(cur_tk - prev_tk), "removed": sorted(prev_tk - cur_tk)}


def _load_prev(name: str) -> dict:
    p = DERIVED / f"{name}_list.json"
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _update_swing_history(pool: list[dict], asof: date, pool_note: str | None) -> None:
    """維護 `data/derived/swing_history.json`（首次進榜日／目前連續入選天數）。

    2026-09-24 上線當天 Opus 審核抓到三個邏輯漏洞，這版是修正後的設計：

    1. **不倒退**：檔案存一個 `_asof`，新的 `asof` 早於它就整個跳過（不寫檔、
       也不更新卡片欄位，直接把現有紀錄原樣帶出去）——本機用舊 bundle 重跑
       一次就會把連續天數污染掉，這是實際發生過的事故。
    2. **連續性只看檔案自己存的『上一個交易日的池子＋連續天數快照』
       （`_prev_pool`/`_prev_tickers`）**，不是呼叫端傳進來的 `pool_prev`
       （那個其實是「上一次重算」，可能跟「上一個交易日」不同步）。同一天
       重跑一律拿 `_prev_pool`/`_prev_tickers` 當基準重算，**不是拿上次同一天
       重跑寫出來的 `tickers`**——這兩者不一樣：如果第一次跑漏了某檔（比如
       候選池暫時性抓不到某檔資料），`tickers` 那次就不會有它，第二次重跑
       補回來時如果去查 `tickers` 會查不到、streak 被腰斬成 1；查
       `_prev_tickers`（前一個交易日的快照，同一天不管重跑幾次都不變）就不會
       有這個問題。`_prev_pool`/`_prev_tickers` 只在**真的前進到新的一天**
       時才更新（見下面 `carry_*` 那段），同一天重跑不會覆寫它們。
    3. **候選池因缺資料回空時整段跳過**（`pool_note` 開頭是「候選池缺料」）——
       資料問題不該讓所有連續紀錄歸零；大盤空頭週真的回空（`pool_note` 正常
       開頭「候選池 0 檔」）則正常处理（歸零合理，那是策略判斷不是資料問題）。

    只保留目前還在候選池的 ticker，退出的不留（重新進榜語意 = 這一輪的連續
    天數，不是「史上第幾次入選」）。歷史起點 2026-09-07 由
    `scripts/backfill_swing_history.py` 一次性回填，這裡只做逐日累加。"""
    if (pool_note or "").startswith("候選池缺料"):
        return  # 資料缺，不動連續紀錄（卡片這次就不顯示徽章，见 app 端 .get 防呆）

    hist_p = DERIVED / "swing_history.json"
    state: dict = {}
    if hist_p.exists():
        try:
            state = json.loads(hist_p.read_text(encoding="utf-8"))
        except Exception:
            state = {}

    asof_s = asof.isoformat()
    prev_asof = state.get("_asof")
    prev_pool = set(state.get("_pool", []))
    prev_tickers = state.get("tickers", {})
    prev_prev_pool = set(state.get("_prev_pool", []))
    prev_prev_tickers = state.get("_prev_tickers", {})

    if prev_asof is not None and asof_s < prev_asof:
        for c in pool:                              # 倒退：不更新，原樣帶出舊紀錄
            h = prev_tickers.get(c["ticker"], {"first_seen": asof_s, "streak_days": 1})
            c["first_seen"] = h["first_seen"]
            c["streak_days"] = h["streak_days"]
        print(f"  ⚠ swing_history 略過更新（asof {asof_s} 早於已記錄的 {prev_asof}）")
        return

    same_day = prev_asof == asof_s
    base_pool = prev_prev_pool if same_day else prev_pool
    base_tickers = prev_prev_tickers if same_day else prev_tickers
    # 只有真的前進到新的一天，「今天」才變成下次要用的「昨天基準」——同一天
    # 重跑要一直沿用同一組基準，不能被這次重跑的（可能不完整的）結果覆蓋。
    carry_prev_pool = prev_prev_pool if same_day else prev_pool
    carry_prev_tickers = prev_prev_tickers if same_day else prev_tickers

    new_tickers = {}
    for c in pool:
        tk = c["ticker"]
        ph = base_tickers.get(tk)
        if tk in base_pool and ph:
            streak = int(ph["streak_days"]) + 1
            first_seen = ph["first_seen"]
        else:
            streak, first_seen = 1, asof_s
        new_tickers[tk] = {"first_seen": first_seen, "streak_days": streak}
        c["first_seen"] = first_seen
        c["streak_days"] = streak

    new_state = {
        "_asof": asof_s,
        "_pool": sorted(new_tickers),
        "_prev_pool": sorted(carry_prev_pool),
        "_prev_tickers": carry_prev_tickers,
        "tickers": new_tickers,
    }
    hist_p.write_text(json.dumps(new_state, ensure_ascii=False, indent=2), encoding="utf-8")


def _write(name: str, payload: dict) -> None:
    (DERIVED / f"{name}_list.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    n = len(payload.get("holdings") or payload.get("candidates_pool") or [])
    tag = ("，本期凍結" if payload.get("_meta", {}).get("frozen")
           else "，候補池" if "candidates_pool" in payload else "，換股日重算")
    print(f"  → data/derived/{name}_list.json　({n} 檔{tag})")


def _build(name: str, df: pd.DataFrame, score: str, cols: list[str],
           meta: dict, has_industry: bool, asof: date,
           status: dict | None = None) -> dict:
    prev = _load_prev(name)
    status = status or rebalance_status(asof, _held_periods())
    period = status["period"].isoformat()
    prev_period = prev.get("_meta", {}).get("period")
    prev_tks = [h["ticker"] for h in prev.get("holdings", [])]

    frozen = bool(prev_period == period and prev_tks)
    if frozen:
        holding_tks = prev_tks
        changes = prev.get("changes", {"added": [], "removed": [], "turnover_pct": 0.0})
    else:
        holding_tks = select_composition(df, score, has_industry)
        # 舊清單存在、但沒有 period 欄（M2 前的 30 檔版）→ 格式轉換，不算換股變動
        if prev and prev_period is None:
            changes = {"added": [], "removed": [], "turnover_pct": 0.0,
                       "note": "季表格式轉換——非換股變動"}
        else:
            changes = _rebalance_changes(holding_tks, prev_tks, df)

    return {
        "_meta": {**meta, "period": period, "frozen": frozen,
                  "n_target": N, "industry_cap": INDUSTRY_CAP,
                  "holdco_waiting": list(status.get("waiting", [])),
                  "holdco_stale": list(status.get("stale", []))},
        "holdings": _rows_for(df, holding_tks, score, cols),
        "candidates": _candidates(df, score, holding_tks, has_industry),
        "changes": changes,
    }


def main() -> int:
    import sys
    from reference.corporate_actions import EVENTS_OK, EVENTS_ERROR
    if not EVENTS_OK:
        print(f"警告：股數事件表讀取失敗：{EVENTS_ERROR}", file=sys.stderr)
    r = screen_all()
    ctx = r["context"]
    asof = date.fromisoformat(ctx["trading_date"]) if ctx.get("trading_date") \
        else taipei_date()
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    has_ind = ctx.get("has_industry", False)
    meta = {
        "trading_date": ctx["trading_date"],
        "rebuilt_at": now,
        "bundle_schema": ctx["bundle_schema"],
        "universe_filtered": ctx["universe_filtered"],
        "note": ctx["universe_note"],
        "u1b_pending": not ctx["has_prices"],
        "has_pe_bands": ctx.get("has_pe_bands", False),
        "has_fill_rate": ctx.get("has_fill_rate", False),
        "has_industry": has_ind,
        "g2_note": ctx.get("g2_note"),
    }
    DERIVED.mkdir(parents=True, exist_ok=True)

    status = rebalance_status(asof, _held_periods(), ctx.get("holdco_latest"))
    if status["waiting"]:
        wait_until = current_rebalance(asof) + timedelta(days=HOLDCO_WAIT_DAYS)
        print(f"  金控新季未到齊（{'、'.join(status['waiting'])}），換股延後，最晚 {wait_until.isoformat()}")
    if status["stale"]:
        print(f"  已滿 {HOLDCO_WAIT_DAYS} 天照換，沿用舊季：{'、'.join(status['stale'])}")

    # 逐檔因子表——三軌體檢頁要用（gitignore、由 rebuild.yml 推 derived-latest release）。
    r["value"].to_parquet(DERIVED / "factors_value.parquet", index=False)
    r["deposit"].to_parquet(DERIVED / "factors_deposit.parquet", index=False)

    # 族群動向——原本只有 build_factors.py 的 main() 會寫，rebuild.yml 每天只跑
    # build_lists.py，導致這個檔案卡在上次手動跑的那天不會更新（2026-09-16 修）。
    rot_out = DERIVED / "industry_rotation.json"
    rot_out.write_text(json.dumps(
        {"asof": r["industry_rotation_asof"], "industries": r["industry_rotation"]},
        ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  → {rot_out}（{len(r['industry_rotation'])} 個產業）")

    from build_factors import check_adjusted_jumps, detect_unhandled_splits
    split_warn = detect_unhandled_splits() + check_adjusted_jumps()
    for w in split_warn:
        print(f"  ⚠ 疑似未還原分割：{w}")
    if split_warn:
        meta["split_warning"] = "；".join(split_warn)

    _write("value", _build("value", r["value"], "value_score", VALUE_COLS,
                           meta, has_ind, asof, status))
    _write("deposit", _build("deposit", r["deposit"], "safety_score", DEPOSIT_COLS,
                             {**meta, "warning":
                              "定存線已知偏誤：(1) 金控/金融股被『EPS 近4季非全正』刷掉"
                              "——FinMind 對金融業報不同 XBRL type、EPS/淨利是 NaN"
                              "（PRD §7 / 實驗 B）；(2) 填息率只涵蓋有未還原股價的 ~500 檔。"},
                             has_ind, asof, status))
    pool = r.get("pool", [])
    pool_prev = {c["ticker"] for c in _load_prev("swing").get("candidates_pool", [])}
    pool_cur = {c["ticker"] for c in pool}
    _update_swing_history(pool, asof, ctx.get("pool_note"))
    _write("swing", {
        "_meta": {**meta, "pool_note": ctx.get("pool_note"),
                  "disclaimer": "🟡 候選池篩選規則本身已有回測驗證（次日開盤買得到口徑、"
                                "資金天花板約束）——這裡顯示的停損位/可買上限是風控算術，"
                                "不是驗證過的買點，不回答「這個進場點會不會賺」。"
                                "候選池 = 狀態成立的標的 + 支持/反對證據，**不是推薦清單**，"
                                "不給 verdict、不給總分排名，買賣由你決定。每日重算。"},
        "holdings": [],
        "candidates_pool": pool,
        "changes": {"added": sorted(pool_cur - pool_prev),
                    "removed": sorted(pool_prev - pool_cur)},
    })

    # 舊長波段出場觀察表＋模擬單（swing_stops／swing_paper）2026-11-29 停算：長波段分頁已換 v2
    # （screener/swing_v2，隔日開盤成交），這兩份沒有畫面在讀；且停損遇跳空用停損價成交（體檢 #2，
    # 79 筆有 17 筆偏樂觀）不再修。程式與舊 json 保留（停在 2026-11-27），要恢復改 True。
    ohlc = _read_bundle_ohlc() if OLD_SWING_STOPS_ON else None
    if not OLD_SWING_STOPS_ON:
        print("  · 舊長波段出場觀察／模擬單已停算（OLD_SWING_STOPS_ON=False）")
    elif ohlc is not None:
        prev_stops: dict = {}
        stops_p = DERIVED / "swing_stops.json"
        if stops_p.exists():
            try:
                prev_stops = json.loads(stops_p.read_text(encoding="utf-8"))
            except Exception:
                prev_stops = {}
        stops = update_stops(prev_stops, pool, ohlc, pd.Timestamp(asof))
        stops_p.write_text(json.dumps(stops, ensure_ascii=False, indent=2), encoding="utf-8")
        n_active = sum(1 for r in stops["tracked"].values() if r["status"] != "stopped_out")
        print(f"  → data/derived/swing_stops.json　（{n_active} 檔追蹤中，"
             f"{len(stops['tracked']) - n_active} 檔已出場）")

        # 模擬單（輕量版，見 screener/swing_paper.py）——用出場觀察表這次判定
        # stopped_out 的瞬間記一筆「已實現」，不受之後同一檔重新達標蓋掉舊資訊
        # 影響（那是 tracked 本身的行為，見 swing_stops.py docstring）。
        paper_p = DERIVED / "swing_paper.json"
        prev_paper = {}
        if paper_p.exists():
            try:
                prev_paper = json.loads(paper_p.read_text(encoding="utf-8"))
            except Exception:
                prev_paper = {}
        paper = build_swing_paper(prev_paper, prev_stops.get("tracked", {}), stops["tracked"])
        paper_p.write_text(json.dumps(paper, ensure_ascii=False, indent=2), encoding="utf-8")
        st = paper["stats"]
        print(f"  → data/derived/swing_paper.json　（累積 {st['n']} 筆已結算"
             f"{'' if st['n'] >= 10 else '，< 10 筆待驗'}）")
    else:
        print("  ⚠ 出場觀察表未算：缺 prices_adj.parquet")

    (DERIVED / "_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  → data/derived/_meta.json　trading_date {meta['trading_date']}"
          f"　本期換股日 {status['period'].isoformat()}"
          + ("（金控未到齊，延後中）" if status["waiting"]
             else "（暫緩中：rebalance_hold.txt）" if status["period"] != current_rebalance(asof) else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
