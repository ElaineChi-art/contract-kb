"""給人看的一層（gold／展示層）：中文檢視表＋全文搜尋（FTS5 trigram，中文三字以上可搜）。不改任何資料表。"""

VIEWS = {
    '01_資料來源': """
SELECT s.id AS 來源, s.publisher AS 發布者, s.title AS 名稱, s.license AS 授權, s.update_frequency AS 更新頻率,
       n.snapshot_id AS 快照, n.fetched_at AS 取得時間, n.upstream_version AS 上游版本, n.provenance AS 取得方式,
       (SELECT count(*) FROM raw_file f WHERE f.snapshot_id=n.id) AS 原始檔數, s.homepage_url AS 官方網址
FROM source s LEFT JOIN source_snapshot n ON n.source_id=s.id""",
    '02_契約類型': """
SELECT t.id AS 類型代碼, t.label_zh AS 中文名稱, t.label_en AS 英文名稱, p.label_zh AS 上位類型,
       cs.playbook_status AS 規則狀態, t.label_zh_source AS 中文名來源,
       (SELECT count(*) FROM rule_scope s WHERE s.contract_type_id=t.id) AS 規則數,
       (SELECT count(*) FROM document d WHERE d.contract_type_id=t.id) AS 文件數
FROM contract_type t LEFT JOIN contract_type p ON p.id=t.parent_id JOIN contract_type_status cs ON cs.contract_type_id=t.id""",
    '03_文件': """
SELECT d.id AS 文件代碼, d.title AS 標題, d.kind AS 種類, t.label_zh AS 契約類型, d.source_id AS 來源, d.published_on AS 公告日期,
       d.extract_status AS 抽字狀態, d.excluded_reason AS 排除原因, d.quality_note AS 版面問題, d.url AS 原始網址,
       (SELECT count(*) FROM section s WHERE s.document_id=d.id) AS 段落數,
       (SELECT group_concat(rule_name || '×' || hits, '、') FROM clean_hit h WHERE h.document_id=d.id AND hits>0) AS 清理紀錄
FROM document d LEFT JOIN contract_type t ON t.id=d.contract_type_id""",
    '04_規則': """
SELECT r.id AS 規則編號, group_concat(DISTINCT t.label_zh) AS 適用類型, r.title_zh AS 規則, r.origin AS 來源, r.status AS 狀態,
       r.severity AS 嚴重度, group_concat(DISTINCT s.jurisdiction) AS 準據法, group_concat(DISTINCT s.party_role) AS 立場,
       r.pos_preferred AS 可接受, r.pos_fallback AS 退讓底線, r.pos_unacceptable AS 不可接受, r.escalate_when AS 需升級,
       (SELECT group_concat(question, '；') FROM confirm_question q WHERE q.rule_id=r.id) AS 套用前先確認, r.review_note AS 備註
FROM rule r LEFT JOIN rule_scope s ON s.rule_id=r.id LEFT JOIN contract_type t ON t.id=s.contract_type_id
GROUP BY r.id""",
    '05_規則依據': """
SELECT b.rule_id AS 規則編號, r.title_zh AS 規則, b.role AS 依據性質,
       CASE WHEN b.law_article_id IS NOT NULL THEN '法條' WHEN b.section_id IS NOT NULL THEN '公告／範本段落' ELSE '統計' END AS 依據種類,
       coalesce(b.law_article_id, d.title, b.stat_contract_type_id || ' / ' || b.stat_clause_type_id) AS 出處, b.quote AS 逐字引文
FROM rule_basis b JOIN rule r ON r.id=b.rule_id LEFT JOIN section s ON s.id=b.section_id LEFT JOIN document d ON d.id=s.document_id""",
    '06_條款出現率': """
SELECT t.label_zh AS 契約類型, c.label_en AS 條款, s.k_with_clause AS 有此條款份數, s.n_docs AS 樣本份數,
       round(100.0 * s.k_with_clause / s.n_docs, 1) AS 百分比
FROM clause_stat s JOIN contract_type t ON t.id=s.contract_type_id JOIN clause_type c ON c.id=s.clause_type_id""",
    '07_範本與應記載事項對照': """
SELECT t.label_zh AS 契約類型,
       (SELECT group_concat(title, '／') FROM document d WHERE d.contract_type_id=t.id AND d.kind='template') AS 範本,
       (SELECT group_concat(title, '／') FROM document d WHERE d.contract_type_id=t.id AND d.kind='mandatory_items') AS 應記載及不得記載事項,
       (SELECT count(*) FROM rule_scope s JOIN rule r ON r.id=s.rule_id WHERE s.contract_type_id=t.id AND r.id GLOB 'EY-*-M*') AS 應記載項數,
       (SELECT count(*) FROM rule_scope s JOIN rule r ON r.id=s.rule_id WHERE s.contract_type_id=t.id AND r.id GLOB 'EY-*-N*') AS 不得記載項數,
       (SELECT group_concat(excluded_reason, '；') FROM document d WHERE d.contract_type_id=t.id AND d.excluded_reason IS NOT NULL) AS 未產生規則原因
FROM contract_type t WHERE t.id GLOB 'tw:*' AND t.id <> 'tw:消費者定型化契約'""",
}


def run(kb):
    for name, sql in VIEWS.items():
        kb.execute(f'CREATE VIEW "{name}" AS {sql}')
    kb.execute("CREATE VIRTUAL TABLE section_fts USING fts5(text, title, content='section', content_rowid='id', tokenize='trigram')")
    kb.execute("INSERT INTO section_fts(rowid, text, title) SELECT id, text, title FROM section")
    kb.execute("CREATE VIRTUAL TABLE rule_fts USING fts5(id UNINDEXED, title_zh, pos_unacceptable, tokenize='trigram')")
    kb.execute("INSERT INTO rule_fts(id, title_zh, pos_unacceptable) SELECT id, title_zh, coalesce(pos_unacceptable,'') FROM rule")
    # 外部內容表：索引不另存一份條文（省約 110MB）；已刪除條文不進索引
    kb.execute("CREATE VIRTUAL TABLE law_fts USING fts5(id UNINDEXED, text, content='law_article', tokenize='trigram')")
    # 全部條文都進索引（含「（刪除）」），索引才會和內容表逐筆一致、能被品質關卡驗證；查詢時再排除已刪除條文
    kb.execute("INSERT INTO law_fts(rowid, id, text) SELECT rowid, id, text FROM law_article")
    n = {t: kb.execute(f'SELECT count(*) FROM {t}').fetchone()[0] for t in ('section_fts', 'rule_fts', 'law_fts')}
    return {'views': len(VIEWS), 'fts_rows': n}
