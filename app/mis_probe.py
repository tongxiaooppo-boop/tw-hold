"""暫時的連線測試（2026-12-08）：從 Streamlit Cloud 連證交所盤中報價連不連得到。

網址帶 `?probe=mis` 才會跑，測完整支刪掉（連同 streamlit_app._route 裡的那兩行、app/certs/）。
"""
from __future__ import annotations

import time
from pathlib import Path

import streamlit as st

_CA = Path(__file__).resolve().parent / "certs" / "twca_chain.pem"
_URL = ("https://mis.twse.com.tw/stock/api/getStockInfo.jsp"
        "?ex_ch=tse_2330.tw|otc_6111.tw&json=1&delay=0")
_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
_KEYS = ("c", "n", "z", "y", "d", "t")


@st.cache_data(ttl=30, show_spinner=False)
def _run() -> list[str]:
    import requests

    out = [f"測試時間（UTC）{time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime())}"]
    for name, verify in (("TWCA 憑證鏈", str(_CA)), ("系統預設憑證", True)):
        t0 = time.time()
        try:
            r = requests.get(_URL, headers={"User-Agent": _UA}, timeout=15, verify=verify)
            rows = r.json().get("msgArray", [])
            out.append(f"[{name}] HTTP {r.status_code}、{time.time() - t0:.1f} 秒、{len(rows)} 檔")
            out += ["  " + str({k: x.get(k) for k in _KEYS}) for x in rows]
        except Exception as e:  # noqa: BLE001 — 測試就是要看到任何失敗
            out.append(f"[{name}] 失敗 {time.time() - t0:.1f} 秒：{type(e).__name__}: {str(e)[:200]}")
    return out


def render() -> None:
    st.code("\n".join(_run()), language=None)
