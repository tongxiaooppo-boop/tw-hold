"""個股查詢的 plotly 圖（M4，PRD §4.2）。

八類：K 線 / 月營收 / 季 EPS / 三率 / 現金流 / 股利 / 本益比河流圖 / F-Score 9 分項。
月營收：bundle `revenue.parquet` 是長表（2015~），柱＝月營收、線＝YoY%。舊單月快照
schema 也吃（只有一列 → 不畫）。
⚠️ F-Score 9 分項：**打勾表，不加總、不給 verdict**（PRD §4.1）。
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go

#: 圖表色（淺／深兩種底色都看得到，不在圖表裡依主題分支；2026-11-16）。
CHART_COLORS = {
    "up": "#D2574A",         # 台股慣例：紅漲
    "down": "#3E9A86",       # 綠跌
    "ink_line": "#7D8A96",   # 中性線（收盤、三大累計）
    "warn": "#B07A5E",       # 暖褐（年增、負債比）
    "accent": "#5E9488",     # 靜謐綠（流動比、殖利率）
    # 沒指定顏色的線（均線、河流圖各帶、法人別）用的輪替色——plotly 預設色在深底太暗（2026-11-16 Opus）
    "s_blue": "#4A86C5", "s_orange": "#C9863A", "s_pink": "#C2669A", "s_purple": "#8C79C9",
}
_COLORWAY = [CHART_COLORS[k] for k in ("s_blue", "s_orange", "s_pink", "s_purple", "accent", "ink_line")]

#: 均線集合——依顯示區間切換（短區間看短均線，長區間看長均線）。
_MA_SHORT = [("MA5", 5), ("MA20", 20), ("季線", 60)]
_MA_LONG = [("MA20", 20), ("季線", 60), ("年線", 240)]

#: 季度圖固定回溯視窗——2026-09-24 統一成同一個數字（之前 quarterly_eps 用
#: 20、其餘用 24，沒有理由不一致，使用者說看起來很怪）。這幾張圖不跟「顯示
#: 區間」選擇器連動（季度資料本身粒度低，不需要像日線圖那樣可調），改用固定
#: 視窗。
#:
#: 一度改成 5 年，理由是「長波段/價值/定存篩選邏輯最長只用到5年」——這個
#: 前提被 Opus 審核推翻：定存軌「連續配息 ≥ 7 年」（`app/checklist.py`）、
#: `div_cut_5y` 實際要 6 年、`normalized_eps`（價值軌便宜門檻用的「5年均
#: EPS」）實際吃 22 季，都超過 5 年。使用者 2026-09-24 確認改回原本的
#: 24 季（6 年）。
QUARTERS_LOOKBACK = 24
#: 股利圖固定回溯年數（逐年資料，不是逐季）。2026-09-24 Opus 審核抓到：改成
#: 5 年會讓「連續配息≥7年」判準看不到完整佐證資料，且 `div_cut_5y` 本身要
#: 6 年、bundle 股利歷史實測最長剛好 13 年（`div_years` 分佈 max=13）——
#: 改回 13 年，這是修正一個真的退步，不是設計選擇。
DIVIDEND_YEARS_LOOKBACK = 13

#: 淺／深雙主題共用：不指定 template／字色，交給 Streamlit 主題決定字色與格線（2026-11-16）。圖例橫排放在**圖下方**——
#: 放上方會跟標題重疊、手機放右邊會吃掉半個繪圖區。
_LAYOUT = dict(
    paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
    colorway=_COLORWAY,
    legend=dict(orientation="h", yanchor="top", y=-0.16, xanchor="left", x=0),
    margin=dict(t=48, b=76, l=10, r=10),
    # 手機上單指拖曳會被 plotly 吃掉當平移／縮放，害頁面滑不動——關掉拖曳，
    # 保留 hover 點值；雙指縮放要兩指、不會誤觸。
    dragmode=False,
)


def _right_pad(dates: pd.Series) -> pd.Timedelta:
    """柱狀/K棒圖右側留白——2026-09-26 使用者發現最右邊那根柱子常常「變細」：
    `update_xaxes(range=[..., d["date"].max()])` 把畫布右邊界設在最後一根
    的中心點，等於只畫得出它的左半邊。留半個資料間距（月營收留半個月、
    日線/籌碼留半天）當緩衝，讓最後一根完整畫出來。"""
    diffs = pd.to_datetime(dates).sort_values().diff().dropna()
    gap = diffs.median() if len(diffs) else pd.Timedelta(days=1)
    return gap / 2


#: 短區間（個股查詢的「3月」「今年至資料日期」、多軌體檢的 12W…）下，圖「最少要看到幾筆」。
#: 2026-10-20 與 Opus 討論：月營收選 3月 只剩 1–2 根柱、1 月選「今年至資料日期」整張空圖，很突兀。
#: 月營收 13 根＝12 個 YoY 點正好一整個季節循環，也跟 app「滿 13 個月才畫 YoY」的門檻一致；
#: 日線 20 根約一個月（實務上只有年初的「今年至資料日期」會觸發）。
MIN_POINTS_MONTHLY = 13
MIN_POINTS_DAILY = 20
#: 河流圖、殖利率是長期尺度：殖利率一年配息一次，估值區間也要看滿一輪，3 個月沒有意義。
#: 約一年交易日；選「1年」時本來就夠，不會被放寬。2026-12-06 由 240 統一為 250（T43，與全站「一年＝250 交易日」一致）。
MIN_POINTS_YEAR = 250


def _min_start(dates: pd.Series, start, min_points: int) -> tuple[pd.Timestamp | None, bool]:
    """把 x 軸起點 `start` 往前放寬到「至少看得到 min_points 筆資料」為止。

    回 (實際起點, 是否放寬)。規則：
    - start 是 None（＝全部）→ (None, False)。
    - 先夾到資料最早那天（同原本的 `max(start, dates.min())`）。
    - 夾完可見筆數 ≥ min_points → 照 start，不放寬（1年／2年／全部的結果完全不變）。
    - 不夠 → 起點改成「倒數第 min_points 筆」的日期；資料本身不足就退回最早那天。
    筆數按實際有資料的列數算、不按曆月推算（有缺月的公司才不會拿錯筆數）。"""
    if start is None:
        return None, False
    d = pd.to_datetime(pd.Series(dates)).dropna().sort_values().drop_duplicates().reset_index(drop=True)
    if d.empty:
        return pd.Timestamp(start), False
    eff = max(pd.Timestamp(start), d.iloc[0])
    if int((d >= eff).sum()) >= min_points:
        return eff, False
    return (d.iloc[-min_points] if len(d) >= min_points else d.iloc[0]), True


def _style(fig: go.Figure, title: str, height: int) -> go.Figure:
    fig.update_layout(
        title=dict(text=title, x=0.01, xanchor="left", font=dict(size=14)),
        height=height, **_LAYOUT)
    return fig


def kline(px: pd.DataFrame, name: str, start=None, ma: list | None = None) -> go.Figure:
    """`start`：只顯示這天以後（均線仍用完整歷史算，左緣才不缺）。
    `ma`：均線集合 [(label, window)]；None → 依有沒有給 start 猜短/長。"""
    d = px.copy().sort_values("date")
    d["date"] = pd.to_datetime(d["date"])
    x = d["date"].tolist()
    close = d["close"].astype(float)
    fig = go.Figure()
    fig.add_trace(go.Candlestick(
        x=x, open=d["open"].astype(float).tolist(), high=d["high"].astype(float).tolist(),
        low=d["low"].astype(float).tolist(), close=close.tolist(),
        name="還原K線",
        increasing=dict(line=dict(color=CHART_COLORS["up"])),      # 台股慣例：紅漲綠跌
        decreasing=dict(line=dict(color=CHART_COLORS["down"]))))
    ma = ma or (_MA_SHORT if start is not None else _MA_LONG)
    for i, (label, w) in enumerate(ma):
        if len(d) >= w:
            fig.add_trace(go.Scatter(
                x=x, y=close.rolling(w).mean().tolist(), name=label,
                line=dict(width=1 if i == 0 else 1.4)))
    fig.update_layout(xaxis_rangeslider_visible=False)
    if start is not None:
        # 2026-09-24 修：新上市股票的價量歷史可能比選的區間短（比如選「1年」但
        # 掛牌才 3 個月），直接用選到的 start 設 x 軸範圍會在左側留一大塊空白。
        # 夾到資料實際最早那天，不要求資料生不出來的日期。
        eff_start, _ = _min_start(d["date"], start, MIN_POINTS_DAILY)
        fig.update_xaxes(range=[eff_start, d["date"].max() + _right_pad(d["date"])])
        vis = close[d["date"] >= eff_start]
        if len(vis):
            pad = (vis.max() - vis.min()) * 0.06 or 1
            fig.update_yaxes(range=[vis.min() - pad, vis.max() + pad])
    return _style(fig, f"{name} 還原日K + 均線", 440)


def monthly_revenue(rev: pd.DataFrame, name: str, start=None) -> go.Figure:
    """月營收：柱＝月營收（億元），線＝YoY%（右軸）。`start` 只裁 x 軸，YoY 用完整歷史算。"""
    d = rev.copy().sort_values("month")
    d["month"] = pd.to_datetime(d["month"])
    # YoY 對齊曆月，不是位移 12 列——有缺月的公司用 shift(12) 會拿錯月份比而且不報錯
    # （canonical 版見 screener.candidate_pool.monthly_yoy，2026-09-11）。
    _ly = d[["month", "revenue"]].assign(month=lambda x: x["month"] + pd.DateOffset(years=1))
    d = d.merge(_ly.rename(columns={"revenue": "_ly"}), on="month", how="left")
    d["yoy"] = d["revenue"] / d["_ly"] - 1.0
    fig = go.Figure([
        go.Bar(x=d["month"], y=d["revenue"] / 1e8, name="月營收（億）",
               marker_line_width=0),
        go.Scatter(x=d["month"], y=d["yoy"] * 100, name="月營收年增 %", yaxis="y2",
                   line=dict(width=2, color=CHART_COLORS["warn"])),
    ])
    fig.update_layout(
        yaxis2=dict(overlaying="y", side="right", showgrid=False, ticksuffix="%",
                    zeroline=True, zerolinecolor="rgba(176,122,94,.35)"))
    title = f"{name} 月營收與年增率"
    if start is not None:
        eff_start, widened = _min_start(d["month"], start, MIN_POINTS_MONTHLY)   # 夾到資料起點＋至少 13 根
        fig.update_xaxes(range=[eff_start, d["month"].max() + _right_pad(d["month"])])
        if widened:
            title += f"（區間太短，顯示近 {int((d['month'] >= eff_start).sum())} 個月）"
    return _style(fig, title, 360)


def institutional_net(chips: pd.DataFrame, name: str, start=None) -> go.Figure:
    """法人買賣超：外資／投信／自營柱狀（張，堆疊）+ 三大合計 20 日累計線（右軸）。
    `start` 只裁 x 軸，累計線用完整歷史算。"""
    d = chips.copy().sort_values("date")
    d["date"] = pd.to_datetime(d["date"])
    d["cum20"] = (d["foreign"] + d["trust"] + d["dealer"]).rolling(20).sum()
    fig = go.Figure([
        go.Bar(x=d["date"], y=d["foreign"], name="外資", marker_line_width=0),
        go.Bar(x=d["date"], y=d["trust"], name="投信", marker_line_width=0),
        go.Bar(x=d["date"], y=d["dealer"], name="自營", marker_line_width=0),
        go.Scatter(x=d["date"], y=d["cum20"], name="三大合計20日累計", yaxis="y2",
                   line=dict(width=2, color=CHART_COLORS["ink_line"])),
    ])
    fig.update_layout(barmode="relative",
                      yaxis2=dict(overlaying="y", side="right", showgrid=False,
                                  zeroline=True, zerolinecolor="rgba(125,138,150,.45)"))
    if start is not None:
        eff_start, _ = _min_start(d["date"], start, MIN_POINTS_DAILY)
        fig.update_xaxes(range=[eff_start, d["date"].max() + _right_pad(d["date"])])
    return _style(fig, f"{name} 法人買賣超（張）", 360)


def _span_years(dates: pd.Series) -> str:
    """實際資料涵蓋的年數（不是請求視窗的上限）——2026-09-24 使用者要求：
    新股資料不夠長時，標題不該還照樣寫「近N年」誤導人。用最早跟最新日期
    的實際差距算，不是「筆數/4」（財報中間缺季的話，筆數/4 會低估實際
    橫跨的年數；反過來拿全部歷史時筆數也不等於請求視窗長度）。"""
    if dates.empty:
        return "0"
    span = (pd.Timestamp(dates.max()) - pd.Timestamp(dates.min())).days / 365.25
    return f"{span:.0f}" if abs(span - round(span)) < 0.1 else f"{span:.1f}"


def quarterly_eps(qf: pd.DataFrame, name: str) -> go.Figure:
    d = qf.tail(QUARTERS_LOOKBACK)
    fig = go.Figure([
        go.Bar(x=d["period_end"], y=d["eps"], name="單季 EPS"),
        go.Scatter(x=d["period_end"], y=d["ttm_eps"], name="TTM EPS", yaxis="y2",
                   line=dict(width=2)),
    ])
    fig.update_layout(yaxis2=dict(overlaying="y", side="right", showgrid=False))
    return _style(fig, f"{name} 季 EPS（近{_span_years(d['period_end'])}年）", 360)


def margins(qf: pd.DataFrame, name: str) -> go.Figure:
    """三率（毛利率/營益率/稅後淨利率）——2026-09-24 Opus 審核抓到既有 bug：
    `qf["gross_margin"]` 其實是 TTM（`factors.py` 算的 `ttm_gross_profit/ttm_revenue`），
    但 `op_margin`／`net_margin` 這裡是單季算的，三條線口徑不一致、同張圖上會
    誤導（實測單季/TTM 毛利率最大可以差 13.5pp）。改成三條都用單季，口徑一致。"""
    d = qf.tail(QUARTERS_LOOKBACK).copy()
    d["gross_margin_q"] = d["gross_profit"] / d["revenue"]
    d["op_margin"] = d["op_income"] / d["revenue"]
    d["net_margin"] = d["net_income"] / d["revenue"]
    fig = go.Figure()
    for col, label in [("gross_margin_q", "毛利率"), ("op_margin", "營益率"),
                       ("net_margin", "稅後淨利率")]:
        fig.add_trace(go.Scatter(x=d["period_end"], y=d[col] * 100, name=label))
    return _style(fig, f"{name} 三率（%，近{_span_years(d['period_end'])}年）", 360)


def cashflow(qf: pd.DataFrame, name: str, financial: bool = False) -> go.Figure:
    d = qf.tail(QUARTERS_LOOKBACK).copy()
    d["fcf"] = d["ocf_net"].fillna(d["ocf"]) - d["capex"].abs()
    traces = [
        go.Bar(x=d["period_end"], y=d["ocf_net"].fillna(d["ocf"]) / 1e8, name="營運現金流"),
        go.Bar(x=d["period_end"], y=-d["capex"].abs() / 1e8, name="資本支出"),
    ]
    if not financial:
        traces.append(go.Scatter(x=d["period_end"], y=d["fcf"] / 1e8, name="自由現金流", line=dict(width=2)))
    fig = go.Figure(traces)
    fig.update_layout(barmode="relative")
    tail = "；金融業不看自由現金流" if financial else ""
    return _style(fig, f"{name} 現金流（億元，近{_span_years(d['period_end'])}年{tail}）", 360)


def dividends_chart(div: pd.DataFrame, name: str) -> go.Figure:
    d = (div[div["year"] >= div["year"].max() - (DIVIDEND_YEARS_LOOKBACK - 1)]
         if not div.empty else div)
    # 一年多次配息（季配／半年配）→ 每筆各自一段疊在同一年的柱子上。給每段描邊，
    # 段跟段之間才看得出「今年配了幾次、各配多少」。按實際配息日排序讓疊放依時序。
    if "pay_date" in d.columns:
        d = d.sort_values(["year", "pay_date"])
    edge = dict(marker_line_color="rgba(125,138,150,.5)", marker_line_width=1)
    fig = go.Figure([
        go.Bar(x=d["year"], y=d["CashEarningsDistribution"], name="現金股利", **edge),
        go.Bar(x=d["year"], y=d["StockEarningsDistribution"], name="股票股利", **edge),
    ])
    fig.update_layout(barmode="stack")
    # 標實際涵蓋的年份數（可能有缺年），不是請求視窗的上限（2026-09-24）
    n_years = int(d["year"].nunique()) if not d.empty else 0
    return _style(fig, f"{name} 逐年股利（元/股，近{n_years}年，"
                       "同年多段＝分次配息）", 340)


def pe_river(rf: dict, name: str, start=None) -> go.Figure:
    """只畫 river_frame 提供的股價與三條河道，不在圖表端重算估值。"""
    frame = rf["frame"]
    title = f"{name} {'股價淨值比' if rf['metric'] == 'pb' else '本益比'}河流圖"
    if rf.get("reason"):
        title += f"（{rf['reason']}）"
    fig = go.Figure()
    if not frame.empty:
        if rf.get("mults") is not None:
            for column, label in (("p20", "20%"), ("p50", "50%"), ("p80", "80%")):
                fig.add_trace(go.Scatter(x=frame["date"], y=frame[column], name=label,
                                         legendgroup="river", legendgrouptitle_text=rf["legend"],
                                         line=dict(width=1)))
        fig.add_trace(go.Scatter(x=frame["date"], y=frame["price"], name="收盤",
                                 line=dict(color=CHART_COLORS["ink_line"], width=1.6)))
        if start is not None:
            eff_start, _ = _min_start(frame["date"], start, MIN_POINTS_YEAR)
            fig.update_xaxes(range=[eff_start, frame["date"].max()])
    return _style(fig, title, 440)



def roe_trend(qf: pd.DataFrame, name: str, quarters: int = QUARTERS_LOOKBACK) -> go.Figure:
    """ROE / ROA（TTM，%）逐季——價值軌「獲利品質」的走勢版（三率圖沒有 ROE）。"""
    d = qf.tail(quarters)
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=d["period_end"], y=d["roe"] * 100, name="近 4 季 ROE",
                             line=dict(width=2)))
    if "roa" in d.columns:
        fig.add_trace(go.Scatter(x=d["period_end"], y=d["roa"] * 100, name="近 4 季 ROA",
                                 line=dict(width=1.4)))
    return _style(fig, f"{name} ROE / ROA（%，近 4 季，近{_span_years(d['period_end'])}年）", 340)


def balance_health(qf: pd.DataFrame, name: str,
                   quarters: int = QUARTERS_LOOKBACK) -> go.Figure:
    """負債比（左軸 %）+ 流動比（右軸，倍）逐季——價值/定存軌「財務安全」的走勢版。"""
    d = qf.tail(quarters)
    fig = go.Figure([
        go.Scatter(x=d["period_end"], y=d["debt_ratio"] * 100, name="負債比 %",
                   line=dict(width=2, color=CHART_COLORS["warn"])),
        go.Scatter(x=d["period_end"], y=d["current_ratio"], name="流動比（倍）", yaxis="y2",
                   line=dict(width=1.6, color=CHART_COLORS["accent"])),
    ])
    fig.update_layout(yaxis=dict(ticksuffix="%"),
                      yaxis2=dict(overlaying="y", side="right", showgrid=False))
    return _style(fig, f"{name} 負債比 / 流動比（近{_span_years(d['period_end'])}年）", 340)


def yield_trend(per: pd.DataFrame, name: str, start=None) -> go.Figure:
    """現金殖利率走勢（%）——定存軌用；per.parquet 的 dividend_yield 已是百分比單位。"""
    d = per.copy().sort_values("date")
    d = d[pd.to_numeric(d["dividend_yield"], errors="coerce") > 0]
    if d.empty:
        return _style(go.Figure(), f"{name} 現金殖利率走勢（無資料）", 320)
    fig = go.Figure([go.Scatter(x=d["date"], y=d["dividend_yield"], name="現金殖利率",
                                line=dict(width=2, color=CHART_COLORS["accent"]))])
    fig.update_layout(yaxis=dict(ticksuffix="%"))
    if start is not None:
        eff_start, _ = _min_start(d["date"], start, MIN_POINTS_YEAR)
        fig.update_xaxes(range=[eff_start, pd.to_datetime(d["date"]).max()])
    return _style(fig, f"{name} 現金殖利率走勢（%）", 320)


F_LABELS = {
    "f_roa": "ROA 為正", "f_ocf": "營運現金流為正", "f_droa": "ROA 較去年提升",
    "f_accrual": "營運現金流 > 淨利", "f_leverage": "長期負債比未升高",
    "f_liquidity": "流動比未惡化", "f_noissue": "去年未增資",
    "f_margin": "毛利率較去年提升", "f_turnover": "資產週轉率較去年提升",
}


def fscore_table(qf: pd.DataFrame) -> pd.DataFrame:
    """Piotroski F-Score 9 分項——**打勾，不加總、不給 verdict**（PRD §4.1）。"""
    last = qf.iloc[-1]
    rows = [{"項目": lab, "狀態": "✅ 成立" if last.get(k) else "⬜ 未達"}
            for k, lab in F_LABELS.items()]
    return pd.DataFrame(rows)
