"""回測報告分頁（2026-11-28 使用者要求）：上面放研究報告，下面放 app 其他分頁的回測報告。

- 研究報告：`app/reports/*.md` 靜態檔，`REPORTS` 決定順序。
- 其他回測報告：直接讀 `streamlit_app.BACKTEST_NOTES` 的 "backtest" 欄（原頁面照舊顯示，這裡不複製文字）。
- 每份報告都放展開區，點開才看得到全部（之後還會加報告）。
"""
from __future__ import annotations

import json
import re
from html import escape as _esc
from pathlib import Path

REPORT_DIR = Path(__file__).resolve().parent / "reports"

#: (標題, 檔名, 一行說明)；順序即顯示順序
REPORTS: list[tuple[str, str, str]] = [
    ("市值型 ETF 加碼①：找策略（每段大跌一份預算）", "etf_addon_1_search.md",
     "0050，59 個方案比「什麼時候加碼比較不傷」，兩組比例重新排名、換起點；含逐段明細、指標與均線統計。2026-11-29 統一口徑"),
    ("市值型 ETF 加碼②：每年年初一筆錢的帳戶回測", "etf_addon_2_account.md",
     "0050，三個策略＋年初全買，兩組比例 × 全期／2010／2013／2017 起；另計 -20%＋國安基金；含每一筆買進。2026-11-29 統一口徑"),
    ("市值型 ETF 加碼③：比例、時機、0050 不漲的話", "etf_addon_3_weights.md",
     "0050，依行情怎麼選（模擬＋真實歷史分段）；兩組比例與其他比例對照；每級觸發幾年；隨機日期測試；把長期漲勢拿掉重跑。2026-11-29"),
    ("個股波段回測（20 多條規則對 0050）", "swing_stock_v6.md",
     "v6。細寫 S5、三條件 S2／S3、L1＋MA60：淨值圖、逐年、拿掉最好一年、敏感度、2025 起重新 100 萬；其他規則只列結果。2026-11-28"),
    ("個股波段：每年歸零比較（五條 × 兩種買法 × 5／10 檔）", "swing_yearly_reset.md",
     "每年 1/1 空手 100 萬跑到年底；比較期 2018–24（算術平均＋複利年化），2025–26 驗證；含 11/29 前的舊長波段。2026-11-29"),
]

#: 頁首「目前建議」：(狀態燈號 sev, 燈號文字, 一句話, [(數字, 說明)])；None＝不顯示
VERDICT: tuple[str, str, str, list[tuple[str, str]]] | None = (
    "good", "結論",
    "多頭→年初全買；盤整→S1 你的做法；空頭→S2 月線乖離（都用 0/20/30/50）。行情事後才知道：相信 0050 長期會漲就年初全買，分批是買保險。",
    [("+41.6% vs +28.6%", "多頭 2023–26：全買 vs S1"), ("-22.7% vs -7.2%", "盤整 11–15 回撤：全買 vs S1"),
     ("-21.3% vs +1.5%", "空頭 2022：全買 vs S2")],
)

#: 每份研究報告的重點卡（key＝檔名）：(燈號 sev, 燈號文字, 大數字, 大數字說明, 一句結論, [(數字, 說明)])
#: 數字照抄報告本文，改報告時一起改（test_回測報告分頁 會檢查每份報告都有卡）。
CARDS: dict[str, tuple[str, str, str, str, str, list[tuple[str, str]]]] = {
    "etf_addon_1_search.md": (
        "neutral", "找候選", "10 個", "四項都贏你的做法（兩組比例同一批）",
        "9 個是跌幅＋確認、1 個月線乖離，但幾乎全靠 2008：起點改成 2010／2013／2017，只剩 0～1 個。",
        [("第 20／第 24", "你的做法名次（兩組比例）"), ("0～1 個", "2010 起四項都贏你"), ("-18.2% / -0.1%", "你的做法最差一段：全期／2010 起")]),
    "etf_addon_2_account.md": (
        "neutral", "帳戶回測", "+16.2%", "年初全買・年化（全期）",
        "四個起點、兩組比例，年初全買年化都最高；三個策略少賺一點、換大跌時少虧，主要是 2008。S1 跟 S3 差不多。",
        [("+15.9% / +15.8%", "S1 年化（兩組比例）"), ("-47.2% / -55.2%", "全期回撤：S1／全買"), ("-30.3% / -33.1%", "2010 起回撤：S1／全買")]),
    "etf_addon_3_weights.md": (
        "good", "比例與時機", "0/20/30/50", "要分批就用這組",
        "兩組比例年化差不到 0.5 個百分點。時機能多賺、不能少虧。0050 不漲時結論反過來：分批贏全買。",
        [("100%", "年化勝過隨機日"), ("7～98%", "回撤勝過隨機日（沒有一致方向）"), ("+5.0% vs +6.7%", "不漲：全買 vs S2")]),
    "swing_stock_v6.md": (
        "warn", "沒有可用的", "0 條", "穩定贏 0050 的策略",
        "四條都過了及格線其中一項，但拿掉最好一年後全部輸 0050。S5 最平均、回撤淺，2025 起重新跑卻只賺 11%。",
        [("+16.0% / -28%", "S5 年化／回撤"), ("+12.5% vs +14.1%", "S5 拿掉 2021"),
         ("+172.6% vs +96.7%", "2025 起 S3／0050")]),
    "swing_yearly_reset.md": (
        "warn", "沒有可用的", "+17.1%", "0050 複利年化（2018–24，每年歸零）",
        "S3＋MA60 跟 0050 打平、最差一年最淺；S2 平均最高但靠 2023。舊長波段（已換掉）最差，年化只有 +1.5%。",
        [("+23.1% / 3 年", "S2＋MA60 年化／贏 0050"), ("+17.1% / -12.5%", "S3＋MA60 年化／最差一年"),
         ("+1.5% / -35.5%", "舊長波段 年化／2018")]),
}


def _chips(items: list[tuple[str, str]]) -> str:
    return "".join(f'<span class="thc-chip">{_esc(c)} <b>{_esc(v)}</b></span>' for v, c in items)


def verdict_html(v=VERDICT) -> str:
    if not v:
        return ""
    sev, pill, text, items = v
    return (f'<div class="thc-card thc-{sev} rp-verdict"><div class="thc-stripe"></div><div class="thc-body">'
            f'<div class="thc-head"><span class="rp-eyebrow">目前建議</span>'
            f'<span class="thc-pill thc-{sev}">{_esc(pill)}</span></div>'
            f'<div class="rp-line">{_esc(text)}</div><div class="thc-chips">{_chips(items)}</div></div></div>')


def card_html(title: str, fname: str) -> str:
    c = CARDS.get(fname)
    if not c:
        return ""
    sev, pill, big, cap, line, items = c
    short = title.split("：", 1)[-1]
    num = title.split("：", 1)[0][-1] if "：" in title else ""
    if num not in "①②③④⑤⑥⑦⑧⑨":
        num = ""
    return (f'<div class="thc-card thc-{sev} rp-card"><div class="thc-stripe"></div><div class="thc-body">'
            f'<div class="thc-head"><span class="rp-no">{_esc(num)}</span><span class="thc-cn">{_esc(short)}</span>'
            f'<span class="thc-pill thc-{sev}">{_esc(pill)}</span></div>'
            f'<div class="thc-hero"><span class="thc-big">{_esc(big)}</span><span class="thc-cap">{_esc(cap)}</span></div>'
            f'<div class="rp-line">{_esc(line)}</div><div class="thc-chips">{_chips(items)}</div></div></div>')

#: BACKTEST_NOTES 的 key → 顯示名稱（順序即顯示順序）；沒有 "backtest" 欄的自動略過
APP_BACKTESTS: list[tuple[str, str]] = [
    ("short", "短線"),
    ("swing", "長波段"),
    ("value", "價值"),
    ("deposit", "定存"),
]


def read_report(fname: str) -> str:
    p = REPORT_DIR / fname
    return p.read_text(encoding="utf-8") if p.exists() else f"（找不到報告檔 `{fname}`）"


#: md 裡的圖表標記 `<!-- chart:key -->`，資料在同名 `<stem>_charts.json`
_CHART_RE = re.compile(r"^<!-- chart:(\w+) -->$", re.M)
#: 淨值圖配色：0050 灰虛線，其他依序輪替（跟 stockcharts 同一組色）
_LINE_COLORS = ["#4A86C5", "#C9863A", "#C2669A", "#8C79C9", "#5E9488"]


def read_charts(fname: str) -> dict:
    p = REPORT_DIR / (Path(fname).stem + "_charts.json")
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def split_report(md: str) -> list[tuple[str, str]]:
    """把 md 依圖表標記切段：[("md", 文字), ("chart", key), ...]。"""
    out, pos = [], 0
    for m in _CHART_RE.finditer(md):
        if md[pos:m.start()].strip():
            out.append(("md", md[pos:m.start()]))
        out.append(("chart", m.group(1)))
        pos = m.end()
    if md[pos:].strip():
        out.append(("md", md[pos:]))
    return out


#: 產生器在「重點」之後放這個標記；之後每個 `####` 節各收成一個展開區（2026-11-29，使用者嫌數據太多）
FOLD = "<!-- fold -->"
_H4_RE = re.compile(r"^#### (.+)$", re.M)


def fold_report(md: str) -> tuple[str, list[tuple[str, str]]]:
    """回傳 (直接顯示的上半段, [(節標題, 節內容)])；沒有標記＝整份直接顯示、沒有收合節。"""
    if FOLD not in md:
        return md, []
    top, rest = md.split(FOLD, 1)
    heads = list(_H4_RE.finditer(rest))
    secs = []
    if heads and rest[:heads[0].start()].strip():
        secs.append(("其他", rest[:heads[0].start()]))
    for i, m in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(rest)
        secs.append((m.group(1).strip(), rest[m.end():end]))
    return top, secs


def _render_md(st, text: str, charts: dict) -> None:
    for kind, val in split_report(text):
        if kind == "md":
            st.markdown(val)
        elif val in charts:
            st.plotly_chart(nav_figure(charts[val]), use_container_width=True,
                            config={"scrollZoom": False, "displayModeBar": False, "doubleClick": False})


def nav_figure(spec: dict):
    """淨值折線圖（萬元）。spec＝{title, log, names: {欄: 顯示名}, data: {d: [日期], 欄: [值]}}。"""
    import plotly.graph_objects as go
    from app.stockcharts import _LAYOUT
    d = spec["data"]
    fig = go.Figure()
    i = 0
    for k, name in spec["names"].items():
        if k not in d:
            continue
        base = k == "0050"
        fig.add_trace(go.Scatter(
            x=d["d"], y=d[k], name=name, mode="lines",
            line=dict(color="#7D8A96" if base else _LINE_COLORS[i % len(_LINE_COLORS)],
                      width=2.2 if base else 1.6),
            hovertemplate="%{y:,.0f} 萬"))
        i += 0 if base else 1
    fig.update_layout(**_LAYOUT, title=dict(text=spec.get("title", ""), font=dict(size=14)),
                      hovermode="x unified", height=420)
    if spec.get("log"):
        fig.update_yaxes(type="log", tickvals=[50, 100, 200, 400, 800, 1600],
                         ticktext=[f"{v}萬" for v in (50, 100, 200, 400, 800, 1600)])
    else:
        fig.update_yaxes(ticksuffix="萬")
    return fig


def app_backtests(notes: dict) -> list[tuple[str, str]]:
    """回傳 [(顯示名稱, markdown)]，只收有回測內容的分頁。"""
    return [(label, notes[k]["backtest"]) for k, label in APP_BACKTESTS
            if k in notes and notes[k].get("backtest")]


def render(st, notes: dict) -> None:
    with st.container(key="report_page"):
        st.subheader("回測報告")
        st.caption("每份報告點開看全部。數字是研究當時的結果，不會每天重算。")
        if VERDICT:
            st.markdown(verdict_html(), unsafe_allow_html=True)
        st.markdown("#### 研究報告")
        for title, fname, desc in REPORTS:
            st.markdown(card_html(title, fname), unsafe_allow_html=True)
            # 外層用開關不用展開區：裡面的細節節要用展開區，Streamlit 展開區不能巢狀
            stem = fname.split('.')[0]
            if st.toggle(f"看全文：{title}", key=f"rp_open_{stem}"):
                st.caption(desc)
                with st.container(key=f"rp_md_{stem}"):
                    charts = read_charts(fname)
                    top, secs = fold_report(read_report(fname))
                    _render_md(st, top, charts)
                    if secs:
                        st.caption("下面每一節點開看細節。")
                    for head, body in secs:
                        with st.expander(head):
                            _render_md(st, body, charts)
        bts = app_backtests(notes)
        if bts:
            st.markdown("#### 各分頁的回測報告")
            st.caption("跟各分頁頁尾「回測報告」展開區是同一份內容。")
            for label, md in bts:
                with st.expander(f"📊 {label}"):
                    st.markdown(md)
