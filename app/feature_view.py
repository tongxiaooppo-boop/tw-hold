"""「功能說明」分頁畫面（2026-11-30 Opus 框架；內容在 app/feature_catalog.py，這裡只負責畫）。

版面（由上到下）：
  1. 標題＋一行說明＋「最後核對 {UPDATED}」
  2. 「一天的資料接力」：FLOW 每條一行（有序清單）
  3. 各分頁卡片：PAGES 每頁一張（page 標題、summary、items 條列、「更新：」update）；
     手機一欄、寬螢幕兩欄。跳過 page == "功能說明" 那筆的 items（空的），但仍顯示它的 update。
  4. 摺疊區「技術細節：背景排程」（預設收合）：JOBS 表格，欄＝做什麼｜時間（台北）｜觸發方式｜程式；
     依 trigger 分組排序：鬧鐘 → 接力 → 排程 → 手動。觸發方式白話：
     鬧鐘＝準時觸發、接力＝前一步做完接著跑、排程＝GitHub 排程（可能延遲數小時）、手動＝需要時才跑。
顏色一律走 `_CSS` 既有變數／class（tests/test_theme_tokens.py 擋寫死色），不新增顏色。
"""
from __future__ import annotations

from html import escape as _esc

from app import feature_catalog as fc


TRIGGER_ORDER = ["鬧鐘", "接力", "排程", "手動"]
TRIGGER_TEXT = {
    "鬧鐘": "準時觸發",
    "接力": "前一步做完接著跑",
    "排程": "GitHub 排程（可能延遲數小時）",
    "手動": "需要時才跑",
}


def page_card_html(p: dict) -> str:
    """一張分頁卡片的 HTML（所有文字要 html.escape）。"""
    items = p.get("items") or []
    lis = "".join(f"<li>{_esc(i)}</li>" for i in items)
    ul = f'<ul class="thc-feat-items">{lis}</ul>' if lis else ""
    return (f'<div class="thc-feat-card"><div class="thc-feat-title">{_esc(p["page"])}</div>'
            f'<div class="thc-feat-sum">{_esc(p["summary"])}</div>{ul}'
            f'<div class="thc-feat-upd"><b>更新：</b>{_esc(p["update"])}</div></div>')


def alerts_html(alerts: list[dict], checked: str) -> str:
    """「目前警報」區塊 HTML。alerts 空 → 一行「目前沒有警報」；否則每筆一塊：title（粗）、meaning、「怎麼查：」action。
    最後一行小字：檢查時間 {checked}。{alert_text.NOTE}。全部文字 html.escape。"""
    from reference import alert_text  # noqa: PLC0415

    mark = "⚠️ " if alerts else ""
    head = f'<div class="thc-feat-title">{mark}目前警報</div>'
    if alerts:
        body = "".join(f'<div class="thc-feat-sum"><b>{_esc(a["title"])}</b><br>{_esc(a["meaning"])}'
                       f'<br>怎麼查：{_esc(a["action"])}</div>' for a in alerts)
    else:
        body = '<div class="thc-feat-sum">目前沒有警報</div>'
    foot = f'<div class="thc-feat-upd">檢查時間 {_esc(checked)}。{_esc(alert_text.NOTE)}</div>'
    return f'<div class="thc-feat-flow">{head}{body}{foot}</div>'


def jobs_rows(jobs: list[dict]) -> list[dict]:
    """JOBS → 表格列 [{"做什麼","時間（台北）","觸發方式","程式"}]，依 TRIGGER_ORDER 排序（同組保持原順序）；
    觸發方式用 TRIGGER_TEXT；程式欄＝workflow 原字串。"""
    rank = {t: i for i, t in enumerate(TRIGGER_ORDER)}
    ordered = sorted(jobs, key=lambda j: rank.get(j["trigger"], len(rank)))  # sorted 穩定，同組保持原順序
    return [{"做什麼": j["what"], "時間（台北）": j["when"],
             "觸發方式": TRIGGER_TEXT.get(j["trigger"], j["trigger"]), "程式": j["workflow"]}
            for j in ordered]


def render(st) -> None:
    """畫整頁（見檔頭版面）。"""
    import pandas as pd

    st.markdown(f'<div class="thc-feat-head"><h3>功能說明</h3>'
                f'<div class="thc-feat-sub">每個分頁做什麼、資料多久更新一次。最後核對 {_esc(fc.UPDATED)}</div></div>',
                unsafe_allow_html=True)
    try:
        from datetime import datetime  # noqa: PLC0415
        from zoneinfo import ZoneInfo  # noqa: PLC0415

        from reference import alert_text, freshness, global_macro  # noqa: PLC0415
        alerts = alert_text.interpret(freshness.run(), alert_text.load_rebuilt_at(), global_macro.load_stale_map())
        checked = datetime.now(ZoneInfo("Asia/Taipei")).strftime("%m/%d %H:%M")
        st.markdown(alerts_html(alerts, checked), unsafe_allow_html=True)
    except Exception:  # noqa: BLE001 — 警報區壞了不擋整頁
        st.markdown('<div class="thc-feat-flow">警報檢查暫時讀不到</div>', unsafe_allow_html=True)
    flow = "".join(f"<li>{_esc(t)}</li>" for t in fc.FLOW)
    st.markdown(f'<div class="thc-feat-flow"><div class="thc-feat-title">一天的資料接力</div><ol>{flow}</ol></div>',
                unsafe_allow_html=True)
    cards = "".join(page_card_html(p) for p in fc.PAGES)
    st.markdown(f'<div class="thc-feat-grid">{cards}</div>', unsafe_allow_html=True)
    with st.expander("技術細節：背景排程", expanded=False):
        st.dataframe(pd.DataFrame(jobs_rows(fc.JOBS)), hide_index=True, use_container_width=True)
