"""個股頁「AI 分析師報告」下載區：技能 A／B、說明書、摘要與完整數據包的下載按鈕。

只依賴 streamlit 與 app.stock_pack（輕量），不 import streamlit_app。
"""
from __future__ import annotations

from pathlib import Path

import streamlit as st

from app import stock_pack

KIT_DIR = Path(__file__).parent / "ai_kit"
KIT_FILES = {"skill_a": ("技能 A（簡易版）", "skill_a.md"),
             "skill_b": ("技能 B（完整版）", "skill_b.md"),
             "guide":   ("使用說明書", "guide.md")}

_MIME = "application/octet-stream"   # Streamlit 1.60 對 zip 會丟檔名，已實測


def read_kit(key: str) -> str:
    return (KIT_DIR / KIT_FILES[key][1]).read_text(encoding="utf-8")


def render_kit(code: str, files: dict[str, bytes] | None) -> None:
    st.caption("簡易版：下載 A＋技能 A（免費 ChatGPT 也可以）。完整版：下載 B＋技能 B，可以接在簡易版同一個對話，也可以單獨開新對話。先看使用說明書。")

    c1, c2 = st.columns([3, 1])
    with c1:
        show_guide = st.toggle("📖 看使用說明書", key=f"_kit_guide_{code}")
    with c2:
        st.download_button("⬇️ 說明書", read_kit("guide").encode("utf-8"), file_name="ai_report_guide.md",
                           mime=_MIME, key=f"_kit_guide_dl_{code}")
    if show_guide:
        st.markdown(read_kit("guide"))

    if files is None:
        st.info("要下載 A／B，先按『準備數據包』。")
    else:
        d1, d2 = st.columns(2)
        with d1:
            st.download_button("⬇️ 下載 A：摘要 brief.md", files.get("brief.md", b""),
                               file_name=stock_pack.brief_name(code), mime=_MIME, key=f"_kit_a_{code}")
        with d2:
            st.download_button("⬇️ 下載 B：完整數據包 zip", stock_pack.to_zip(files),
                               file_name=stock_pack.zip_name(code), mime=_MIME, key=f"_kit_b_{code}")

    for key, tag in (("skill_a", "A"), ("skill_b", "B")):
        s1, s2 = st.columns([3, 1])
        with s1:
            show = st.toggle(f"看技能 {tag}", key=f"_kit_{key}_{code}")
        with s2:
            st.download_button(f"⬇️ 技能 {tag}", read_kit(key).encode("utf-8"), file_name=KIT_FILES[key][1],
                               mime=_MIME, key=f"_kit_{key}_dl_{code}")
        if show:
            st.code(read_kit(key), language="markdown")
