# contract-kb 契約知識庫

契約審閱知識庫：把官方與公開的契約資料（SALI LMSS、CUAD、行政院定型化契約範本與應記載事項、全國法規資料庫、Common Paper、
ContractNLI、ACORD、MAUD、金管會與銀行局行政函釋、LEDGAR）自動抓取 → 清理 → 建成關聯式資料庫 → 品質關卡 → 發布，並用瀏覽器查看。
全部在雲端運作（GitHub Actions＋Releases＋Pages，免費）。

每條規則依據都標示效力（現行／已廢止／已刪除，類似 KeyCite）；授權待確認的資料（LEDGAR）標「僅供訓練評測」，不當審閱依據。

## 資料來源與授權（出處註記）
| 來源 | 授權 | 出處 |
|---|---|---|
| SALI LMSS | MIT | SALI Alliance, https://github.com/sali-legal/LMSS |
| CUAD v1 | CC BY 4.0 | The Atticus Project, https://www.atticusprojectai.org/cuad |
| 行政院定型化契約範本、應記載及不得記載事項 | 政府資料開放授權條款－第1版 | 行政院消費者保護會 |
| 全國法規資料庫 | 政府資料開放授權條款－第1版 | 法務部 |
| Common Paper | CC BY 4.0 | https://github.com/CommonPaper |
| ContractNLI | CC BY 4.0 | Koreeda & Manning (2021), Findings of EMNLP; Hitachi America, Ltd.; https://stanfordnlp.github.io/contract-nli/ |
| ACORD | CC BY 4.0 | The Atticus Project, https://huggingface.co/datasets/theatticusproject/acord |
| MAUD v1 | CC BY 4.0 | The Atticus Project, https://huggingface.co/datasets/theatticusproject/maud |
| 金管會最新法令函釋 | 政府資料開放授權條款－第1版 | 金融監督管理委員會，https://data.gov.tw/dataset/10294 |
| 銀行局行政函釋全文資料集 | 政府資料開放授權條款－第1版 | 金融監督管理委員會銀行局，https://data.gov.tw/dataset/135272 |
| LEDGAR（LexGLUE） | **待確認**（僅供訓練評測） | Tuggener et al. (2020)；Chalkidis et al. (2022) LexGLUE，https://huggingface.co/datasets/coastalcph/lex_glue |

**看資料庫：https://elainechi-art.github.io/contract-kb/**（瀏覽器內 SQLite，只抓需要的頁面；手機也能用）

只收公開資料；使用者自己的契約不進這個庫（REQ-21）。

| 文件 | 內容 |
|---|---|
| [docs/01_需求與範圍.md](docs/01_需求與範圍.md) | 使用情境與 23 條需求（REQ）、資料來源 |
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
