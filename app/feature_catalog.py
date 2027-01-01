"""「功能說明」分頁的內容資料（2026-11-30 Opus 定稿；畫面在 app/feature_view.py）。

讀者是一般使用者：白話、台北時間、不寫程式名稱（workflow 檔名只放「技術細節」摺疊區）。
⚠️ 這份會過期——`tests/test_feature_catalog.py` 擋三件事：
  1. app 的 NAV 每一頁都要有一筆 PAGES（新增分頁沒寫說明 → 紅）
  2. Cloudflare 鬧鐘（cloudflare/schedule.js）的時間要跟 JOBS 裡 trigger="鬧鐘" 的 times 一致
  3. tw-hold 每支有 cron 的 workflow 都要在 JOBS 出現；引用的 tw-hold workflow 檔要存在
改排程、加分頁時一起改這份。
"""
from __future__ import annotations

UPDATED = "2027-01-01"      # 這份說明最後核對日期（改內容時一起改）

# 一天的資料接力（白話），畫面最上方顯示
FLOW = [
    "16:07 起抓證交所／櫃買中心當天盤後資料（官方資料，沒到齊會在 23:07、隔天 04:07 再抓）",
    "資料到齊 → 整理成每日資料包 → 掃描短線候選 → 發佈 → 本站重算所有清單",
    "通常收盤當天晚上就更新完成；最晚隔天開盤前（另有 16:17 等多個備援時間）",
    "國際市場隔天清晨（美股收盤後）更新；月營收在每月 1～18 日公布期間一天三次",
]

PAGES = [
    {
        "page": "總經導航",
        "summary": "先看大環境：台股多空、國際市場、資金流向。",
        "items": [
            "台股大盤在 60 日、200 日均線的位置",
            "美股、日股等國際指數與美股重點個股",
            "美債利率、美元、原油等總經指標",
            "台指期夜盤、外資期貨淨空單",
            "三大法人買賣超",
        ],
        "update": "國際資料週二～六 05:17、07:13（美股收盤後）；法人與期貨每個交易日 15:23、16:43",
        "workflows": ["tw-hold/global_macro.yml", "tw-hold/chip_flow_evening.yml", "tw-hold/rebuild.yml"],
    },
    {
        "page": "短線",
        "summary": "幾天到幾週的短線候選股。",
        "items": [
            "每日短線候選清單（附移動停損）",
            "條件掃描名單（含融資券變化）",
            "近 30 個工作日的推薦回顧",
        ],
        "update": "每個交易日盤後資料到齊後更新（通常當晚，最晚隔天開盤前）",
        "workflows": ["tw-swing/daily.yml", "tw-swing/publish_bundle.yml", "tw-hold/rebuild.yml"],
    },
    {
        "page": "長波段",
        "summary": "幾個月的波段策略模擬單：每年 1 月 1 日從 100 萬空手開始。",
        "items": [
            "主策略目前的持股、今日買賣訊號",
            "今年以來的模擬績效，與 0050 對照",
            "參考策略（標示不穩定）",
            "回測說明與近 30 個工作日回顧",
        ],
        "update": "每個交易日盤後重算（當天晚上）",
        "workflows": ["tw-hold/rebuild.yml"],
    },
    {
        "page": "價值",
        "summary": "股價相對公司價值偏低的公司。",
        "items": [
            "價值清單與估值參考",
            "每季換一次名單（3/31、6/1、9/1、12/1）",
            "同一產業最多占四成",
        ],
        "update": "股價每個交易日更新；名單每季換一次",
        "workflows": ["tw-hold/rebuild.yml"],
    },
    {
        "page": "定存",
        "summary": "穩定配息、適合長期領股利的公司。",
        "items": [
            "定存清單與殖利率",
            "歷年填息情況與含息報酬",
            "每季換一次名單（3/31、6/1、9/1、12/1）",
        ],
        "update": "股價每個交易日更新；名單每季換一次",
        "workflows": ["tw-hold/rebuild.yml"],
    },
    {
        "page": "估值排行",
        "summary": "全市場依估值便宜程度排序，另附月營收成長排行。",
        "items": [
            "估值排行（越便宜越前面）",
            "月營收年增排行（前 30 名）",
            "月營收還沒公布完時標示「暫排」",
        ],
        "update": "每個交易日盤後；每月 1～18 日月營收公布期間另外一天三次（18:47、23:23、隔天 07:47）",
        "workflows": ["tw-hold/rebuild.yml", "tw-hold/revenue_watch.yml"],
    },
    {
        "page": "個股查詢",
        "summary": "輸入代號或中文名，看單一公司。",
        "items": [
            "股價、月營收、法人、融資券圖表",
            "估值速覽",
            "週線進場停損與大量區",
            "AI 分析師報告區：下載摘要 brief／原始數據包／ai6 技能／說明書，交給聯網 AI 寫個股報告",
        ],
        "update": "跟清單同一份資料：每個交易日盤後；財報在公司申報後陸續進來",
        "workflows": ["tw-swing/publish_bundle.yml", "tw-swing/fin_fast.yml", "tw-hold/rebuild.yml"],
    },
    {
        "page": "多軌體檢",
        "summary": "用幾套不同的選股標準，逐條檢查同一檔股票。",
        "items": [
            "每一條標準過或不過，並列顯示",
            "不打分數、不加總、不排名",
        ],
        "update": "每個交易日盤後",
        "workflows": ["tw-hold/rebuild.yml"],
    },
    {
        "page": "ETF",
        "summary": "常見台股 ETF 的長期表現。",
        "items": [
            "市值型、高股息（規模前 10 大）、正 2",
            "歷年報酬、定期定額試算、配息",
        ],
        "update": "每個交易日盤後；高股息名單每月初依規模重排",
        "workflows": ["tw-hold/rebuild.yml"],
    },
    {
        "page": "主動式 ETF",
        "summary": "主動式 ETF 經理人每天在買賣什麼。",
        "items": [
            "各檔每日持股增減",
            "多檔一起買進／賣出的股票",
            "規模、淨值、折溢價",
        ],
        "update": "每個交易日傍晚；投信資料晚到時 17:13、19:13 補抓",
        "workflows": ["tw-hold/rebuild.yml", "tw-hold/pcf_retry.yml"],
    },
    {
        "page": "回測報告",
        "summary": "策略研究的完整報告。",
        "items": [
            "0050 跌深加碼研究",
            "個股波段策略比較",
            "每年歸零的策略比較",
        ],
        "update": "不定期：研究完成時更新",
        "workflows": [],
    },
    {
        "page": "功能說明",
        "summary": "就是這一頁：每個分頁做什麼、資料多久更新，最上面有「目前警報」。",
        "items": [],
        "update": f"排程或分頁有變動時更新（最後核對 {UPDATED}）",
        "workflows": [],
    },
]

# 背景排程。trigger：鬧鐘＝Cloudflare 準時觸發（cloudflare/schedule.js，times 必須一致）；
# 排程＝GitHub 排程；接力＝前一步做完自動接著跑；手動＝需要時才跑
JOBS = [
    {"workflow": "tw-hold/openapi_daily.yml", "what": "抓官方當天盤後資料（行情、法人、融資券）",
     "when": "週一～五 16:07、23:07；週二～六 04:07", "trigger": "鬧鐘", "times": ["16:07", "23:07", "04:07"]},
    {"workflow": "tw-hold/selfhost_datapack.yml", "what": "整理成每日資料包",
     "when": "官方資料抓完後", "trigger": "接力", "times": []},
    {"workflow": "tw-swing/daily.yml", "what": "掃描短線候選、更新模擬單",
     "when": "資料包完成後；備援週二～六 01:07、05:32", "trigger": "接力", "times": []},
    {"workflow": "tw-swing/publish_bundle.yml", "what": "發佈資料並通知本站重算",
     "when": "短線掃描後；備援週二～六 06:09、07:09，週一～五 08:38", "trigger": "接力", "times": []},
    {"workflow": "tw-hold/rebuild.yml", "what": "重算所有清單與頁面資料",
     "when": "資料發佈後；備援週一～五 16:17", "trigger": "接力", "times": []},
    {"workflow": "tw-hold/global_macro.yml", "what": "國際市場與總經指標",
     "when": "週二～六 05:17、07:13", "trigger": "鬧鐘", "times": ["05:17", "07:13"]},
    {"workflow": "tw-hold/chip_flow_evening.yml", "what": "三大法人與外資期貨部位",
     "when": "週一～五 15:23、16:43", "trigger": "鬧鐘", "times": ["15:23", "16:43"]},
    {"workflow": "tw-hold/revenue_watch.yml", "what": "月營收公布期間重算排行",
     "when": "每月 1～17 日 18:47、23:23；2～18 日 07:47", "trigger": "鬧鐘", "times": ["18:47", "23:23", "07:47"]},
    {"workflow": "tw-hold/material_news.yml", "what": "收集上市、上櫃公司重大訊息主旨",
     "when": "每天 16:23、23:43（含假日）；備援隔天 09:53", "trigger": "鬧鐘", "times": ["16:23", "23:43"]},
    {"workflow": "tw-hold/heartbeat.yml", "what": "開盤前檢查資料有沒有過期",
     "when": "週一～五 08:23", "trigger": "鬧鐘", "times": ["08:23"]},
    {"workflow": "tw-hold/pcf_retry.yml", "what": "主動式 ETF 持股晚到時補抓",
     "when": "週一～五 17:13、19:13", "trigger": "排程", "times": []},
    {"workflow": "tw-hold/selfhost_collect.yml", "what": "每週整理官方行情與公司事件（除權息、減資）",
     "when": "週一～五 23:58 檢查，週最後一個交易日才收", "trigger": "排程", "times": []},
    {"workflow": "tw-swing/fin_fast.yml", "what": "抓最新官方財報",
     "when": "每天 05:03；財報申報月（3、5、8、11 月）另加 16:47、20:34、22:33", "trigger": "排程", "times": []},
    {"workflow": "tw-swing/fundamentals.yml", "what": "財報、股利、股權分散整理",
     "when": "每週六 10:07", "trigger": "排程", "times": []},
    {"workflow": "tw-swing/probe_valuation.yml", "what": "觀察官方本益比資料公布時間",
     "when": "週一～五 17:25、19:35、21:07；週二～六 06:55", "trigger": "排程", "times": []},
    {"workflow": "tw-hold/pcf_repair.yml", "what": "修補主動式 ETF 快照", "when": "需要時", "trigger": "手動", "times": []},
    {"workflow": "tw-hold/check_secrets.yml", "what": "檢查連線設定", "when": "需要時", "trigger": "手動", "times": []},
    {"workflow": "tw-hold/check_swing_dispatch_pat.yml", "what": "檢查接力權限", "when": "需要時", "trigger": "手動", "times": []},
    {"workflow": "tw-swing/check_data_pat.yml", "what": "檢查資料讀取權限", "when": "需要時", "trigger": "手動", "times": []},
    {"workflow": "tw-swing/recompute_history.yml", "what": "補算指定期間的歷史訊號", "when": "需要時", "trigger": "手動", "times": []},
]
