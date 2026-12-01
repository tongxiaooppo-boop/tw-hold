"""個股頁「AI 分析師報告」下載區：ai6 技能、說明書、brief 與原始數據包的下載按鈕。

只依賴 streamlit 與 app.stock_pack（輕量），不 import streamlit_app。
"""
from __future__ import annotations

from pathlib import Path

import streamlit as st

from app import stock_pack

KIT_DIR = Path(__file__).parent / "ai_kit"
KIT_FILES = {"skill": ("AI 分析技能 ai6", "skill_ai6.md"),
             "guide": ("使用說明書", "guide.md")}

_MIME = "application/octet-stream"   # Streamlit 1.60 對 zip 會丟檔名，已實測


def read_kit(key: str) -> str:
    return (KIT_DIR / KIT_FILES[key][1]).read_text(encoding="utf-8")


def render_kit(code: str, files: dict[str, bytes] | None) -> None:
    st.caption(f"用法：開新對話（要能上網）→ 貼上技能 → 貼上或拖進 brief.md → 輸入「分析 {code}」。先看使用說明書。")

    c1, c2 = st.columns([3, 1])
    with c1:
        show_guide = st.toggle("📖 看使用說明書", key=f"_kit_guide_{code}")
    with c2:
        st.download_button("⬇️ 說明書", read_kit("guide").encode("utf-8"), file_name="ai_report_guide.md",
                           mime=_MIME, key=f"_kit_guide_dl_{code}")
    if show_guide:
        st.markdown(read_kit("guide"))

    if files is None:
        st.info("要下載，先按『準備數據包』。")
    else:
        d1, d2 = st.columns(2)
        with d1:
            st.download_button("⬇️ 下載 brief.md（給 AI）", files.get("brief.md", b""),
                               file_name=stock_pack.brief_name(code), mime=_MIME, key=f"_kit_a_{code}")
        with d2:
            st.download_button("⬇️ 原始數據包 zip（自己查核用，不必給 AI）", stock_pack.to_zip(files),
                               file_name=stock_pack.zip_name(code), mime=_MIME, key=f"_kit_b_{code}")

    s1, s2 = st.columns([3, 1])
    with s1:
        show = st.toggle("看技能", key=f"_kit_skill_{code}")
    with s2:
        st.download_button("⬇️ 技能", read_kit("skill").encode("utf-8"), file_name="skill_ai6.md",
                           mime=_MIME, key=f"_kit_skill_dl_{code}")
    if show:
        st.code(read_kit("skill"), language="markdown")
