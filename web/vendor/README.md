sql.js-httpvfs 0.8.12（Apache-2.0，https://github.com/phiresky/sql.js-httpvfs）：瀏覽器內 SQLite，以 HTTP Range 只抓需要的頁面。內含 SQLite 3.35（支援 FTS5 trigram）。

本專案修改：sqlite.worker.js 的切片網址多接 `urlSuffix`（切片檔名加 .png）。原因：GitHub Pages 會對 application/octet-stream 等型別做 gzip，Range 讀到的是壓縮後的位元組 → 資料庫讀成亂碼；image/png 不會被壓縮（2026-12-23 實測）。
