sql.js-httpvfs 0.8.12（Apache-2.0，https://github.com/phiresky/sql.js-httpvfs）：瀏覽器內 SQLite，以 HTTP Range 只抓需要的頁面。內含 SQLite 3.35（支援 FTS5 trigram）。

本專案修改：sqlite.worker.js 的切片網址多接 `urlSuffix`（切片檔名加 .png）。原因：GitHub Pages 會對 application/octet-stream 等型別做 gzip，Range 讀到的是壓縮後的位元組 → 資料庫讀成亂碼；image/png 不會被壓縮（2026-12-23 實測）。

本專案修改二：一次讀取跨越兩個切片檔時，原版只向第一個檔要超出檔尾的範圍，拿到的位元組不足 → 「database disk image is malformed」。已改為在切片邊界拆成兩次請求再接起來（sqlite.worker.js 的 rangeMapper 多回傳 split、doXHR 遇到跨界就拆）。測試用 1MB 小切片強制大量跨界驗證。

本專案修改三：doXHR 每次讀取都檢查「狀態必須是 206、沒有被壓縮、長度剛好等於要的位元組數」，不對就等一下再重試（最多 6 次，重試網址加 retry 參數避開瀏覽器快取）。原因：GitHub Pages 在大量小請求時偶爾回錯誤或不完整內容，原版直接交給 SQLite → 「malformed」「vtable constructor failed」「Couldn't load」（2026-12-23 線上實測重現）。
若伺服器不理 Range、回 200 整個切片檔（長度涵蓋所要範圍且未壓縮），直接從整檔切出所需位元組，不再重抓（12/23 實測新部署後常見，原本會重試到 84 秒）。
