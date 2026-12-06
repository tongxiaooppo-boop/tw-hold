# from-sonnet-cd2（C-D2 成交量扣鉅額）
完成項：新增 scripts/selfhost_block.py、tests/test_selfhost_block.py（12 測試）；selfhost_to_datapack.py 加 subtract_block＋--block／--block-status／--manifest；selfhost_datapack.yml 加鉅額步驟、skip 條件、zip／發佈接線。
PROOF：pytest 24 passed（退出碼 0）；實跑 10/6–10/9：「鉅額 3 天 78 列；empty 2；失敗 0」，狀態表 8 列（6 ok、10/9 兩市場 empty），3709 2026-10-08 TWO block_volume=6000000。
需要決定的事（自行採用）：
1. 任務書說 stats 寫進「zip 的 manifest」，zip 內無 manifest；改為新增 --manifest PATH，把 volume_ex_block／volume_basis 寫進 merge_manifest.json（workflow 的產 zip 步驟有傳）。若要改放 zip 內請告知。
2. 鉅額檔放 workflow 新 env B=data/selfhost/_block。
3. 抓取結果與舊檔完全相同時不改寫 parquet（避免雜湊誤變動使 block_changed 恆為 true）。
4. 鉅額市場以 raw_prices 同日的 market 欄併入 adj 後比對；無成交補列沒有 market，不扣。
