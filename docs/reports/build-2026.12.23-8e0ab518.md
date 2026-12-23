# 建庫報告 2026.12.23-8e0ab518

- 結果：✅ 通過
- 依據原文變動：0 處；需重新確認的人工規則：0 條

## 品質關卡
| 檢查 | 結果 | 實際值 | 門檻 | 等級 |
|---|---|---|---|---|
| 外鍵全部對得上 | ✅ | 0 | 0 | 擋 |
| SQLite 完整性檢查 | ✅ | ok | ok | 擋 |
| 每條規則都有適用範圍 | ✅ | 0 | 0 | 擋 |
| 每條規則都有依據 | ✅ | 0 | 0 | 擋 |
| 已審核／官方規則不得只靠「參考」依據 | ✅ | 0 | 0 | 擋 |
| 草稿規則只靠參考依據（需人工補依據） | ✅ | 24 | 僅提示 | 提示 |
| 規則引文逐字存在於依據原文 | ✅ | 0 | 0 | 擋 |
| 引文指紋正確 | ✅ | 0 | 0 | 擋 |
| 準據法依據只用在同一法域的範圍 | ✅ | 0 | 0 | 擋 |
| 段落文字＝清理後全文的對應位置 | ✅ | 0 | 0 | 擋 |
| 律師標註逐字對得上原文 | ✅ | 0 | 0 | 擋 |
| 日期全是 ISO-8601 | ✅ | 0 | 0 | 擋 |
| 辨識特徵不內嵌旗標 | ✅ | 0 | 0 | 擋 |
| 全文索引與原文一致 | ✅ | 0 | 0 | 擋 |
| 每份文件都有契約類型 | ✅ | 0 | 0 | 擋 |
| 每個類型都有中文名 | ✅ | 0 | 0 | 擋 |
| 中文字間空白（清理後，不含條號與標題間） | ✅ | 0 | 0 | 擋 |
| 中文硬斷行殘留的文件數（表格類可白名單） | ✅ | 179 | 僅提示，逐份看 | 提示 |
| 私用區／相容字殘留 | ✅ | 0 | 0 | 擋 |
| 規則引文夾頁碼行 | ✅ | 0 | 0 | 擋 |
| 規則名稱以「或／及／之／規定」開頭（切錯） | ✅ | 0 | 0 | 擋 |
| 全文相同但未排除的文件組 | ✅ | 0 | 0 | 擋 |
| 抽不到字的文件都有記錄原因 | ✅ | 0 | 0 | 擋 |
| 官方／已審規則的適用法律依據必須現行（不得是已廢止法規、已刪除條文、已廢止函釋） | ✅ | 0 | 0 | 擋 |
| 草稿規則引用已失效的依據（⑧ 依據效力會標示） | ✅ | 0 | 僅提示 | 提示 |
| 依據效力只有現行／已廢止／已刪除且失效都有原因 | ✅ | 0 | 0 | 擋 |
| 授權待確認／僅供訓練評測的來源不得當規則依據 | ✅ | 0 | 0 | 擋 |
| 每個來源都有出處註記（CC BY／政府開放資料要求） | ✅ | 0 | 0 | 擋 |
| LEDGAR 標示授權待確認、僅供訓練評測 | ✅ | 0 | 0 | 擋 |
| ContractNLI 每份契約 17 個假設都有判定 | ✅ | 0 | 0 | 擋 |
| ContractNLI 蘊含／矛盾必有證據段落、未提及不得有證據 | ✅ | 0 | 0 | 擋 |
| ContractNLI 證據段落位置都在原文範圍內 | ✅ | 0 | 0 | 擋 |
| ContractNLI 文件都是保密契約類型 | ✅ | 0 | 0 | 擋 |
| ACORD 配對的資料分割與查詢一致（不得洩漏測試集） | ✅ | 0 | 0 | 擋 |
| ACORD 每個查詢至少有一條 4 星以上條款 | ✅ | 0 | 0 | 擋 |
| MAUD 原文代碼＝原文指紋 | ✅ | 0 | 0 | 擋 |
| MAUD 每題都有例題 | ✅ | 0 | 0 | 擋 |
| MAUD 測試集不含律師改寫的罕見答案例（與官方說明一致） | ✅ | 0 | 0 | 擋 |
| 函釋：上游有廢止註記 ⇔ 標為已廢止 | ✅ | 0 | 0 | 擋 |
| 函釋都有發文日期；銀行局函釋都有文號 | ✅ | 0 | 0 | 擋 |
| 金管會 RSS 中沒有文號的公告（例：下架公告、補助公告，非函釋本身） | ✅ | 2 | 僅提示 | 提示 |
| 文號都含數字 | ✅ | 0 | 0 | 擋 |
| 函釋清理後不殘留 HTML 標籤或實體 | ✅ | 0 | 0 | 擋 |
| 函釋全文空白（上游沒有全文） | ✅ | 10 | 僅提示 | 提示 |
| 廢止公告引用的文號本庫未收錄（無法標記） | ✅ | 2 | 僅提示 | 提示 |
| LEDGAR 每個標籤都有條款 | ✅ | 0 | 0 | 擋 |
| document 筆數（上一版 1313） | ✅ | 1313 | 不得比上一版少 5% 以上 | 擋 |
| section 筆數（上一版 10499） | ✅ | 10499 | 不得比上一版少 5% 以上 | 擋 |
| annotation 筆數（上一版 13823） | ✅ | 13823 | 不得比上一版少 5% 以上 | 擋 |
| law_article 筆數（上一版 222235） | ✅ | 222235 | 不得比上一版少 5% 以上 | 擋 |
| rule 筆數（上一版 1972） | ✅ | 1972 | 不得比上一版少 5% 以上 | 擋 |
| rule_basis 筆數（上一版 5253） | ✅ | 5253 | 不得比上一版少 5% 以上 | 擋 |
| contract_type 筆數（上一版 348） | ✅ | 348 | 不得比上一版少 5% 以上 | 擋 |
| clause_type 筆數（上一版 819） | ✅ | 819 | 不得比上一版少 5% 以上 | 擋 |
| nli_label 筆數（上一版 10319） | ✅ | 10319 | 不得比上一版少 5% 以上 | 擋 |
| nli_span 筆數（上一版 48058） | ✅ | 48058 | 不得比上一版少 5% 以上 | 擋 |
| acord_pair 筆數（上一版 126659） | ✅ | 126659 | 不得比上一版少 5% 以上 | 擋 |
| acord_clause 筆數（上一版 3931） | ✅ | 3931 | 不得比上一版少 5% 以上 | 擋 |
| maud_example 筆數（上一版 39231） | ✅ | 39231 | 不得比上一版少 5% 以上 | 擋 |
| maud_text 筆數（上一版 8226） | ✅ | 8226 | 不得比上一版少 5% 以上 | 擋 |
| ruling 筆數（上一版 1448） | ✅ | 1448 | 不得比上一版少 5% 以上 | 擋 |
| ledgar_provision 筆數（上一版 80000） | ✅ | 80000 | 不得比上一版少 5% 以上 | 擋 |

## 各步驟
| 步驟 | 秒 | 結果 |
|---|---|---|
| 來源登記 | 0.0 | {"sources": 12, "curation_files": 4} |
| SALI 分類 | 0.5 | {"contract_type": 222, "clause_type": 778} |
| CUAD 真實合約 | 0.7 | {"clause_types": 41, "contracts": 510, "annotations": 13823, "duplicate_answers_skipped": 0, "folder_unmapped": []} |
| 全國法規 | 2.8 | {"law": {"laws": 1351, "articles": 47385, "update_date": "2026/12/11 上午 12:00:00"}, "order": {"laws": 10462, "articles": 174850, "update_date": "2026/12/11 上午 12:00:00"}} |
| 行政院範本與公告 | 1.3 | {"documents": 184, "sections": 9785, "rule_units": 1941, "no_text": ["高雄市市區汽車旅客運送契約", "零售業等依商品(服務)禮券應記載事項之同業同級公司履約保障基準"], "superseded_format": ["郵輪船票服務定型化契約應記載及不得記載事項", "交友媒合服務定型化契約應記載及不得記載事項", "國內線航空乘客運送定型化契約應記載及不得記載事項", "骨灰(骸)存放單位使用權買賣定型化契約應記載及不得記載事項", "犬、貓美容服務定型化契約應記載及不得記載事項", "家用天然氣供氣定型化契約應記載及不得記載事項", "住宅轉租定型化契約應記載及不得記載事項"], "annex_items_skipped": 78, "rule_units_without_kind": ["海外留學定型化契約應記載及 |
| Common Paper | 0.0 | {"documents": 12, "sections": 714, "heading_labeled": 180, "heading_unmatched": 212, "unmatched_top": ["Exclusions", "Effect of Termination", "Exceptions", "Required Disclosures", "Permitted Disclosures", "General Terms", "Modifications, Severability, and Waiver", "Signature", "Personal Data", "Cover Page", "Taxes", "Defining Variables", "Feedback and Usage Data", "Payment & Taxes", "Payment"]} |
| ContractNLI 保密契約 | 0.3 | {"documents": 607, "spans": 48058, "labels": 10319, "evidence": 11973, "hypotheses": 17} |
| ACORD 條款檢索 | 0.9 | {"queries": 114, "clauses": 3931, "pairs": 126659} |
| MAUD 併購問答 | 1.4 | {"questions": 144, "answers": 1713, "texts": 8226, "examples": 39231} |
| 金管會行政函釋 | 0.1 | {"fscbank": {"rulings": 1428, "upstream_duplicates_skipped": 1, "repealed_upstream_note": 210, "UpdateDate": "20261216"}, "fsc": {"snapshots": 1, "rulings": 20, "repeal_notices_cited": 2, "matched_in_kb": 0}, "clean_hits": {"R-FSC-REPEAL-TITLE": 2, "R-RUL-BLANK": 39, "R-RUL-HTML": 351, "R-RUL-INDENT": 30572, "R-RUL-PREFIX": 437, "R-RUL-WRAP": 19724}} |
| LEDGAR（僅供訓練評測） | 2.1 | {"labels": 100, "provisions": {"train": 60000, "validation": 10000, "test": 10000}} |
| 人工整理 | 1.0 | {"relations": 6, "cross_checks": 13, "clause_map": 8, "clause_map_missing": [], "cuad_typed": 510, "excluded_manual": 14, "excluded_duplicates": 2} |
| 條款出現率 | 0.2 | {"Affiliate Agreement": 10, "Agency Agreement": "樣本 2 份，不足 10 份，不產生統計", "Co-Branding Agreement": 22, "Collaboration Agreement": 26, "Consulting Agreement": 10, "Development Agreement": 29, "Distributor Agreement": 30, "Endorsement Agreement": 24, "Franchise Agreement": 15, "Hosting Agreement": 20, "Intellectual Property Agreement": 17, "Joint Filing Agreement": 12, "Joint Venture Agreement": 11, " |
| 官方規則 | 0.2 | {"official_rules": 1941, "documents": 80, "docs_without_items": []} |
| 經銷代理規則（草稿） | 0.0 | {"rules": 31, "signals": 13, "stat_basis_skipped": 0} |
| 檢視與搜尋 | 14.9 | {"views": 13, "fts_rows": {"section_fts": 10499, "rule_fts": 1972, "law_fts": 222235, "ruling_fts": 1448}} |
