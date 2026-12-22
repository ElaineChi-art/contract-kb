# contract-kb 契約知識庫

契約審閱知識庫：把官方與公開的契約資料（SALI LMSS、CUAD、行政院定型化契約範本與應記載事項、全國法規資料庫、Common Paper）
自動抓取 → 清理 → 建成關聯式資料庫 → 品質關卡 → 發布，並用瀏覽器查看。全部在雲端運作（GitHub Actions＋Releases＋Pages，免費）。

**看資料庫：https://elainechi-art.github.io/contract-kb/**（瀏覽器內 SQLite，只抓需要的頁面；手機也能用）

只收公開資料；使用者自己的契約不進這個庫（REQ-21）。

| 文件 | 內容 |
|---|---|
| [docs/01_需求與範圍.md](docs/01_需求與範圍.md) | 使用情境與 21 條需求（REQ） |
| [docs/02_資料字典.md](docs/02_資料字典.md)、[docs/03_ER圖.md](docs/03_ER圖.md) | 由 schema 自動產生 |
| [docs/04_設計決策.md](docs/04_設計決策.md) | 為什麼這樣設計（ADR） |
| [docs/05_測試追蹤矩陣.md](docs/05_測試追蹤矩陣.md) | 每條需求由哪個測試驗證 |
| [docs/06_維運手冊.md](docs/06_維運手冊.md) | 平常怎麼用、出事怎麼處理 |
| [docs/raw_layer.md](docs/raw_layer.md)、[docs/clean_report.md](docs/clean_report.md) | 原始層與清理層說明 |

```
pipeline/fetch/   抓取（原始層：不可改的快照＋清單）
pipeline/clean/   清理與切段（有名字、可重跑的規則）
pipeline/load/    載入正式庫（schema/v2.sql）
pipeline/gates.py 品質關卡    pipeline/state.py 跨版本狀態庫（只增不改）
pipeline/build.py 建庫→關卡→發布
.github/workflows/weekly.yml  雲端每週排程    tools/cloud.sh 還原／發布／退版
tools/web_export.py           輸出雲端瀏覽頁（web/ 為網頁原始碼）
```
正式庫檔案在 [Releases](../../releases)（kb.sqlite.gz），可下載後用任何 SQLite 工具（例如 DB Browser for SQLite）唯讀開啟。
