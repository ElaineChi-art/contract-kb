"""條款出現率（clause_stat）：每種契約類型，CUAD 篩選後 n 份中幾份有律師標註某條款。
只算 n≥10 的類型；數字存成欄位，不寫在句子裡（稽核 B7#5）。"""


def run(kb):
    out = {}
    for tid, label, n in kb.execute('''SELECT t.id, t.label_en, count(*) FROM document d JOIN contract_type t ON t.id=d.contract_type_id
                                        WHERE d.source_id='cuad' AND d.excluded_reason IS NULL GROUP BY t.id ORDER BY t.label_en''').fetchall():
        if n < 10:
            out[label] = f'樣本 {n} 份，不足 10 份，不產生統計'
            continue
        rows = kb.execute('''SELECT c.id, (SELECT count(DISTINCT a.document_id) FROM annotation a JOIN document d ON d.id=a.document_id
                                           WHERE a.clause_type_id=c.id AND d.contract_type_id=? AND d.excluded_reason IS NULL)
                             FROM clause_type c WHERE c.source_id='cuad' ''', (tid,)).fetchall()
        kb.executemany('INSERT INTO clause_stat VALUES (?,?,?,?)', [(tid, cid, n, k) for cid, k in rows])
        out[label] = n
    return out
