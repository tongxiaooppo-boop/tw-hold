# from-sonnet-clobber（階段 C，任務書 v2026-12-06a）
- 完成項：一 #1–9 全改 release_put.py put（#4/#5 用 `|| exit 1`；#6 留在 FB=0 的 if 同行；#7 兩行各一 put；#8/#9 for 迴圈、_meta.json 仍最後）；二 recover 已加（rebuild 三處、selfhost_collect、fundamentals、publish_bundle）；三 tw-swing 複製 release_put.py（兩份 docstring 皆加同步註記）與測試前半＋兩個新 test_全部workflow上傳不用clobber；四 daily.yml 過時註解／echo／step name 已改（含第 17 行；154 行 step name 無測試引用，一併改成「漏抓當天不自動補，有備援」）。
- PROOF：grep 兩個數字皆 0；tw-hold 四組 pytest 29 passed 0 failed；tw-swing 三組 20 passed 0 failed；tw-hold 全套 1950 passed, 4 skipped（rc=0，--timeout 選項本機沒裝 pytest-timeout，改去掉該旗標）；tw-swing 全套 1224 passed（rc=0）。
- recover 寫法：selfhost_collect 那處已在 `if gh release view selfhost-data` 內，直接一行；rebuild #1 與 multiples 步驟在 view/create 之後直接一行；rebuild #2、fundamentals、publish_bundle 用 `if gh release view ... then recover` 形式（Release 可能尚未存在）。
- 需要決定的事：無（rebuild 倍數步驟 recover 放在 put 之前同一步）。
