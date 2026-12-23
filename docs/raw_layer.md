# 原始層（raw / bronze）說明

> 給非工程師看的版本。一句話：**每次從官方網站抓資料，都原封不動存成一份「快照」，附上一張「清單」記錄每個檔案從哪來、指紋是什麼；抓失敗就整批不算，絕不悄悄少一份。**

---

## 一、結論先講

- 十一個資料來源，各有一支下載程式，都可以重跑（2026-12-23 新增 6 個，見第三節最後）。
- 每跑一次產生一個新資料夾（快照），舊的不覆蓋、不刪。
- 每個來源有一個 `LATEST` 檔，寫著「目前最新的成功快照」是哪一個。
- 只要有任何一個檔案抓失敗，這一批就整個作廢，`LATEST` 不動，程式最後印出失敗清單。

---

## 二、資料放在哪裡

```
data/raw/<來源>/
├── LATEST                        ← 一行字：最新成功快照的名稱
├── 20261222T093000Z/             ← 一次快照（名稱＝抓取開始的世界標準時間）
│   ├── manifest.json             ← 清單：每個檔的網址、指紋、大小、時間、上游版本
│   └── …實際檔案…
├── legacy-20261222T091806Z/      ← 舊的手動下載檔，第一次匯入成快照
└── _failed/<快照名稱>.json        ← 失敗紀錄：哪些檔、什麼錯
```

- 快照裡的檔案設成**唯讀**，不會被不小心改掉。
- 和上一次一模一樣的檔案（指紋相同）用「硬連結」共用，**不會重複佔硬碟**。
- `data/raw/<來源>/` 底下原本手動下載的舊檔仍保留，沒有刪。

---

## 三、五個來源

| 來源代號 | 內容 | 官方網址 | 授權 | 怎麼鎖定版本 |
|---|---|---|---|---|
| `sali` | SALI 法律服務分類（LMSS） | https://github.com/sali-legal/LMSS | MIT | GitHub commit 編號 |
| `cuad` | CUAD v1 英文契約條款標註資料集 | https://huggingface.co/datasets/theatticusproject/cuad | CC BY 4.0 | Hugging Face 版本編號（revision） |
| `ey` | 行政院定型化契約範本（190）、應記載及不得記載事項（192）＋附件 | https://www.ey.gov.tw/opendata/BF42D887A7B414E2/190 ；資料網址 https://www.ey.gov.tw/NewOpenData/json/190 、https://www.ey.gov.tw/NewOpenData/json/192 | 政府資料開放授權條款－第1版 | 每筆的「上版日期」 |
| `moj` | 法務部全國法規資料庫：中文法律、中文命令 | https://law.moj.gov.tw/ ；資料網址 https://law.moj.gov.tw/api/Ch/Law/JSON 、https://law.moj.gov.tw/api/Ch/Order/JSON | 政府資料開放授權條款－第1版 | 壓縮檔內 JSON 的 `UpdateDate` 欄 |
| `commonpaper` | Common Paper 11 份標準契約（.md） | https://github.com/CommonPaper | CC BY 4.0 | 每個 repo 的 GitHub commit 編號 |

政府資料開放授權條款全文：https://data.gov.tw/license

### 各來源細節

**sali**
- 抓 `LMSS.owl`、`LMSS.csv`、`LICENSE` 三個檔。
- 先問 GitHub「現在最新的 commit 是哪一個」，再指定那個 commit 下載，避免抓到一半上游剛好更新。
- 下載後用 GitHub 公布的檔案指紋（git blob）比對，確認沒有截斷。
- `LICENSE` 若不再是 MIT，整批失敗，等人確認。

**cuad**
- 抓 `CUAD_v1/CUAD_v1.json`（約 40MB）和資料集說明 `hf_tree.json`。
- 先查版本編號，再用該版本下載；若 Hugging Face 有公布檔案的 sha256，會逐位元組比對。
- 資料集卡片上的授權若不是 `cc-by-4.0`，整批失敗。
- 注意：`hf_tree.json` 含下載次數等會變動的欄位，所以每次快照它幾乎都會「有變」，這是正常的。
- commonpaper 的 `*.tree.json` 舊檔是排版過的 JSON、新抓的是緊湊格式，內容相同但指紋不同，第一次比對會顯示「有變」。

**ey（行政院）**
- 先抓兩份 JSON 清單，再依每筆「相關檔案」欄位抓附件（約 246 個，PDF 或 ODT）。
- 每次請求間隔 1 秒，避免造成對方負擔；全部抓完約 5–10 分鐘。
- 增量：附件網址和上一份快照相同的，直接沿用，不重抓；加 `--full` 就全部重抓。
  - 待確認：行政院同一個附件網址的內容會不會被替換。若擔心，定期用 `--full`。
- 清單裡會記錄「和上一份比，新增／刪除／上版日期變動的公告標題」（`changes_vs_previous`）。

**moj（法務部）**
- 抓兩個壓縮檔（法律約 6MB、命令約 26MB；解開後命令約 110MB）。
- 下載後會檢查壓縮檔沒有損毀、裡面有對應的 JSON，並讀出資料更新日 `UpdateDate`。
- 注意：壓縮檔重新封裝時，即使內容沒變，壓縮檔本身的指紋也可能不同。清單另記每個內層檔的 `inner_crc32`，內層 CRC 相同＝內容沒變。

**commonpaper**
- 11 個 repo：AI-Addendum、BAA、CSA、DPA、Design-Partner-Agreement、Mutual-NDA、PSA、Partnership-Agreement、Pilot-Agreement、SLA、Software-License-Agreement。
- 抓每個 repo 根目錄所有 `.md`（條款本文＋README），另存目錄清單 `<repo>.tree.json`。
- 和 sali 一樣：鎖定 commit、用 git 指紋比對。
- 授權 CC BY 4.0（依專案既有紀錄）；各 repo README 的授權文字是否一致：待確認。

### 2026-12-23 新增的 6 個來源

| 來源代號 | 內容 | 官方網址 | 授權（以實際下載內容為準） | 怎麼鎖定版本 |
|---|---|---|---|---|
| `contractnli` | ContractNLI：`contract-nli.zip`（train/dev/test JSON＋原始 PDF 等 608 檔） | https://stanfordnlp.github.io/contract-nli/ | CC BY 4.0（zip 內 LICENSE 全文、TERMS） | HTTP ETag＋Last-Modified（官方沒有版本號），另存 zip sha256 |
| `acord` | ACORD：`ACORD Dataset & ReadMe.zip`＋README | https://huggingface.co/datasets/theatticusproject/acord | CC BY 4.0（卡片＋README） | HF revision |
| `maud` | MAUD v1：train/dev/test 三個 CSV＋README PDF（不抓 152 份合約全文） | https://huggingface.co/datasets/theatticusproject/maud | CC BY 4.0（卡片） | HF revision |
| `fsc` | 金管會最新法令函釋 RSS（最新 20 則）＋平臺詮釋資料 | https://data.gov.tw/dataset/10294 | 政府資料開放授權條款－第1版（平臺授權代碼 1） | RSS 最新一則日期；**每個快照都保留** |
| `fscbank` | 銀行局行政函釋全文資料集 XML＋平臺詮釋資料 | https://data.gov.tw/dataset/135272 | 政府資料開放授權條款－第1版（平臺授權代碼 1） | XML 根節點 `UpdateDate` |
| `ledgar` | LexGLUE ledgar 三個 parquet＋README | https://huggingface.co/datasets/coastalcph/lex_glue | **待確認**：卡片 YAML 寫 cc-by-4.0，但 Licensing Information 寫 More Information Needed | HF revision |

- HF 三個來源：授權欄不是 `cc-by-4.0`（ACORD、MAUD）或資料集變成需要登入 → 整批失敗；LEDGAR 不擋授權，但把卡片寫什麼記進清單（`card_license_yaml`、`card_licensing_information`、`license_status: unconfirmed`）。
- HF 檔案網址含 revision：上游沒改版時直接沿用上一快照，不重抓（`--full` 才重抓）。
- 政府開放資料：平臺上的授權代碼不是 1、或下載網址換了 → 整批失敗，等人確認。
- 銀行局 XML 的欄位順序（發文機關、發文日期、發文文號、廢止註記、全文內容、附件、更新日期）一變就整批失敗。
- 2026-12-23 第一次抓取：ContractNLI 62.3MB、ACORD 3.0MB、MAUD 117.4MB、fsc 49KB、fscbank 3.5MB、LEDGAR 26.4MB。

---

## 四、多久更新一次

上游實際更新頻率（官方是否有公告）：**待確認**。目前觀察到的現象：

| 來源 | 觀察 | 建議重跑頻率（本文建議） |
|---|---|---|
| sali、commonpaper | 不定期有新 commit | 每月一次 |
| cuad | 資料集最後修改 2023-01-02，近乎不動 | 每季一次 |
| ey | 每筆公告各自有「上版日期」，不定期 | 每週一次 |
| moj | 2026-12-22 觀察：壓縮檔內檔案時間是當天 00:00，看起來每天重新封裝（待確認）；內容更新日看 `UpdateDate` | 每週一次 |

---

## 五、怎麼跑

在專案資料夾 `contract-kb` 打開終端機：

```bash
python3 -m pipeline.fetch_all                   # 全部來源抓一次
python3 -m pipeline.fetch_all --only ey         # 只抓行政院
python3 -m pipeline.fetch_all --only ey,moj     # 抓兩個
python3 -m pipeline.fetch_all --full            # 不沿用，全部重抓
python3 -m pipeline.fetch_all --status          # 看目前各來源最新快照
python3 -m pipeline.fetch_all --offline-import  # （只需一次）把舊檔匯入成第一個快照
```

- 程式只用 Python 內建功能，不需要另外安裝套件。
- GitHub 未登入時每小時只能查 60 次；全部跑一次約用 23 次。程式開始前會先檢查額度，不夠就直接停，不會抓到一半。
  - 若設定環境變數 `GITHUB_TOKEN`，會改用登入額度（選用）。
- 下載時標示的身分是 `contract-kb/1.0 (personal legal research)`，不含任何個人資料。

### 其他程式要讀資料時

```python
from pipeline import raw
raw.latest('ey')                  # 最新快照資料夾的路徑
raw.manifest('ey')                # 最新快照的清單
raw.list_snapshots('ey')          # 全部快照（舊→新）
raw.diff('ey', '舊快照', '新快照')  # 新增／刪除／變更的檔案
raw.verify('ey')                  # 重算指紋，確認檔案沒被動過（空清單＝正常）
```

---

## 六、失敗怎麼辦

**什麼算失敗**
- 連不上、逾時、伺服器忙（429、5xx）：自動重試，最多 4 次，每次等更久（1、2、4、8 秒左右）。
- 找不到、被拒絕（404、403 等 4xx）：不重試，直接算失敗。
- 伺服器說成功，但內容是空的、太小、是 HTML 錯誤頁、JSON 或壓縮檔壞掉：算失敗。
- 版本對不上、指紋對不上、授權變了：算失敗。

**失敗之後**
1. 這個來源這一批全部作廢，`LATEST` 仍指向上一次成功的快照，下游照常可用。
2. 程式最後印出「失敗清單」，退出碼不是 0（排程系統會知道失敗了）。
3. 詳細紀錄在 `data/raw/<來源>/_failed/<快照名稱>.json`。
4. 處理方式：
   - 對方網站暫時掛掉 → 晚點用 `--only <來源>` 重跑。
   - 404（檔案被下架）→ 到官方網站確認，必要時調整程式。
   - GitHub 額度用完 → 等訊息上寫的重設時間後再跑。
   - 授權變了 → 先人工確認新授權能不能用，再決定。
5. 行政院若連續失敗達 20 個，會提早中止，不再一直重試。

---

## 七、舊檔匯入（legacy）

- 2026-12-22 以前手動下載的檔案，匯入成 `legacy-<舊檔最舊修改時間>` 快照，清單標 `"provenance": "legacy-manual-download"`。
- 舊檔的實際下載時間、上游版本已不可考，清單中以「待確認」或 `null` 表示，不推測。
- 舊的 `ey/files/*.meta.json`（網址、檔案類型）已併入清單，不另存。
- 原本 `data/raw/<來源>/` 底下的舊檔沒有刪除，之後由主程式決定是否清理。
