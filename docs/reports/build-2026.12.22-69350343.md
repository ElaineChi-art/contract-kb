# 建庫報告 2026.12.22-69350343

- 結果：✅ 通過
- 依據原文變動：73 處；需重新確認的人工規則：0 條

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
| 中文字間空白（清理後，不含條號與標題間） | ✅ | 0 | 0 | 擋 |
| 中文硬斷行殘留的文件數（表格類可白名單） | ✅ | 179 | 僅提示，逐份看 | 提示 |
| 私用區／相容字殘留 | ✅ | 0 | 0 | 擋 |
| 規則引文夾頁碼行 | ✅ | 0 | 0 | 擋 |
| 規則名稱以「或／及／之／規定」開頭（切錯） | ✅ | 0 | 0 | 擋 |
| 全文相同但未排除的文件組 | ✅ | 0 | 0 | 擋 |
| 抽不到字的文件都有記錄原因 | ✅ | 0 | 0 | 擋 |
| document 筆數（上一版 706） | ✅ | 706 | 不得比上一版少 5% 以上 | 擋 |
| section 筆數（上一版 10479） | ✅ | 10499 | 不得比上一版少 5% 以上 | 擋 |
| annotation 筆數（上一版 13823） | ✅ | 13823 | 不得比上一版少 5% 以上 | 擋 |
| law_article 筆數（上一版 222235） | ✅ | 222235 | 不得比上一版少 5% 以上 | 擋 |
| rule 筆數（上一版 2036） | ✅ | 1972 | 不得比上一版少 5% 以上 | 擋 |
| rule_basis 筆數（上一版 5403） | ✅ | 5253 | 不得比上一版少 5% 以上 | 擋 |
| contract_type 筆數（上一版 348） | ✅ | 348 | 不得比上一版少 5% 以上 | 擋 |
| clause_type 筆數（上一版 819） | ✅ | 819 | 不得比上一版少 5% 以上 | 擋 |

## 各步驟
| 步驟 | 秒 | 結果 |
|---|---|---|
| 來源登記 | 0.0 | {"sources": 6, "curation_files": 3} |
| SALI 分類 | 0.4 | {"contract_type": 222, "clause_type": 778} |
| CUAD 真實合約 | 0.7 | {"clause_types": 41, "contracts": 510, "annotations": 13823, "duplicate_answers_skipped": 0, "folder_unmapped": []} |
| 全國法規 | 3.2 | {"law": {"laws": 1351, "articles": 47385, "update_date": "2026/12/11 上午 12:00:00"}, "order": {"laws": 10462, "articles": 174850, "update_date": "2026/12/11 上午 12:00:00"}} |
| 行政院範本與公告 | 1.4 | {"documents": 184, "sections": 9785, "rule_units": 1941, "no_text": ["高雄市市區汽車旅客運送契約", "零售業等依商品(服務)禮券應記載事項之同業同級公司履約保障基準"], "superseded_format": ["郵輪船票服務定型化契約應記載及不得記載事項", "交友媒合服務定型化契約應記載及不得記載事項", "國內線航空乘客運送定型化契約應記載及不得記載事項", "骨灰(骸)存放單位使用權買賣定型化契約應記載及不得記載事項", "犬、貓美容服務定型化契約應記載及不得記載事項", "家用天然氣供氣定型化契約應記載及不得記載事項", "住宅轉租定型化契約應記載及不得記載事項"], "annex_items_skipped": 78, "rule_units_without_kind": ["海外留學定型化契約應記載及 |
| Common Paper | 0.0 | {"documents": 12, "sections": 714, "heading_labeled": 180, "heading_unmatched": 212, "unmatched_top": ["Exclusions", "Effect of Termination", "Exceptions", "Required Disclosures", "Permitted Disclosures", "General Terms", "Modifications, Severability, and Waiver", "Signature", "Personal Data", "Cover Page", "Taxes", "Defining Variables", "Feedback and Usage Data", "Payment & Taxes", "Payment"]} |
| 人工整理 | 0.0 | {"relations": 6, "cross_checks": 13, "clause_map": 8, "clause_map_missing": [], "cuad_typed": 496, "excluded_manual": 14, "excluded_duplicates": 1} |
| 條款出現率 | 0.0 | {"Affiliate Agreement": 10, "Agency Agreement": "樣本 2 份，不足 10 份，不產生統計", "Co-Branding Agreement": 22, "Collaboration Agreement": 26, "Consulting Agreement": 10, "Development Agreement": 29, "Distributor Agreement": 30, "Endorsement Agreement": 24, "Franchise Agreement": 15, "Hosting Agreement": 20, "Intellectual Property Agreement": 17, "Joint Venture Agreement": "樣本 9 份，不足 10 份，不產生統計", "License (A |
| 官方規則 | 0.1 | {"official_rules": 1941, "documents": 80, "docs_without_items": []} |
| 經銷代理規則（草稿） | 0.0 | {"rules": 31, "signals": 13, "stat_basis_skipped": 0} |
| 檢視與搜尋 | 14.2 | {"views": 7, "fts_rows": {"section_fts": 10499, "rule_fts": 1972, "law_fts": 222235}} |

## 依據原文變動（與上一版比）
| 種類 | 依據 | 受影響規則 |
|---|---|---|
| changed | ey:06ce023c1e5b#parti22>item16 | EY-06ce023c-N016 |
| removed | ey:06ce023c1e5b#parti22>item1~2 |  |
| removed | ey:06ce023c1e5b#parti22>item2~2 |  |
| removed | ey:06ce023c1e5b#parti22>item2~3 |  |
| removed | ey:06ce023c1e5b#parti22>item3~2 |  |
| removed | ey:06ce023c1e5b#parti22>item3~3 |  |
| removed | ey:06ce023c1e5b#parti22>item4~2 |  |
| changed | ey:61a0aadde0c7#parti18>item16 | EY-61a0aadd-N016 |
| removed | ey:61a0aadde0c7#parti18>item1~2 |  |
| removed | ey:61a0aadde0c7#parti18>item2~2 |  |
| removed | ey:61a0aadde0c7#parti18>item3~2 |  |
| removed | ey:6cd02023e008#parti0>item1~2 |  |
| removed | ey:6cd02023e008#parti0>item2~2 |  |
| changed | ey:6cd02023e008#parti0>item7 | EY-6cd02023-M007 |
| removed | ey:a15a811757f2#part2>item10 |  |
| removed | ey:a15a811757f2#part2>item11 |  |
| removed | ey:a15a811757f2#part2>item12 |  |
| removed | ey:a15a811757f2#part2>item1~2 |  |
| removed | ey:a15a811757f2#part2>item1~3 |  |
| removed | ey:a15a811757f2#part2>item2~2 |  |
| removed | ey:a15a811757f2#part2>item2~3 |  |
| changed | ey:a15a811757f2#part2>item3 | EY-a15a8117-N003 |
| removed | ey:a15a811757f2#part2>item3~2 |  |
| removed | ey:a15a811757f2#part2>item3~3 |  |
| removed | ey:a15a811757f2#part2>item4 |  |
| removed | ey:a15a811757f2#part2>item4~2 |  |
| removed | ey:a15a811757f2#part2>item5 |  |
| removed | ey:a15a811757f2#part2>item5~2 |  |
| removed | ey:a15a811757f2#part2>item6 |  |
| removed | ey:a15a811757f2#part2>item6~2 |  |
| removed | ey:a15a811757f2#part2>item7 |  |
| removed | ey:a15a811757f2#part2>item7~2 |  |
| removed | ey:a15a811757f2#part2>item8 |  |
| removed | ey:a15a811757f2#part2>item8~2 |  |
| removed | ey:a15a811757f2#part2>item9 |  |
| removed | ey:a15a811757f2#part2>item9~2 |  |
| removed | ey:cac4ae37544c#part2>item1~2 |  |
| removed | ey:cac4ae37544c#part2>item2~2 |  |
| removed | ey:cac4ae37544c#part2>item3~2 |  |
| removed | ey:cac4ae37544c#part2>item4~2 |  |
| removed | ey:cac4ae37544c#part2>item5~2 |  |
| removed | ey:cac4ae37544c#part2>item6~2 |  |
| removed | ey:cac4ae37544c#part2>item7~2 |  |
| changed | ey:cac4ae37544c#part2>item8 | EY-cac4ae37-N008 |
| changed | ey:ce35758275aa#parti0>item11 | EY-ce357582-M011 |
| removed | ey:ce35758275aa#parti0>item1~2 |  |
| removed | ey:ce35758275aa#parti0>item1~3 |  |
| removed | ey:ce35758275aa#parti0>item1~4 |  |
| removed | ey:ce35758275aa#parti0>item1~5 |  |
| removed | ey:ce35758275aa#parti0>item1~6 |  |
| removed | ey:ce35758275aa#parti0>item2~2 |  |
| removed | ey:ce35758275aa#parti0>item2~3 |  |
| removed | ey:ce35758275aa#parti0>item2~4 |  |
| removed | ey:ce35758275aa#parti0>item2~5 |  |
| removed | ey:ce35758275aa#parti0>item2~6 |  |
| removed | ey:ce35758275aa#parti0>item3~2 |  |
| removed | ey:ce35758275aa#parti0>item3~3 |  |
| removed | ey:ce35758275aa#parti0>item3~4 |  |
| removed | ey:ce35758275aa#parti0>item3~5 |  |
| removed | ey:ce35758275aa#parti0>item4~2 |  |
| removed | ey:ce35758275aa#parti0>item4~3 |  |
| removed | ey:ce35758275aa#parti0>item5~2 |  |
| removed | ey:ce35758275aa#parti0>item5~3 |  |
| removed | ey:ce35758275aa#parti0>item6~2 |  |
| removed | ey:ce35758275aa#parti0>item7~2 |  |
| changed | ey:ce35758275aa#parti0>item9 | EY-ce357582-M009 |
| removed | ey:eb9574dbe594#part2>item1~2 |  |
| removed | ey:eb9574dbe594#part2>item2~2 |  |
| removed | ey:eb9574dbe594#part2>item3~2 |  |
| changed | ey:eb9574dbe594#part2>item7 | EY-eb9574db-N007 |
| removed | ey:f27d7b13f1aa#part2>item1~2 |  |
| removed | ey:f27d7b13f1aa#part2>item2~2 |  |
| changed | ey:f27d7b13f1aa#part2>item8 | EY-f27d7b13-N008 |
