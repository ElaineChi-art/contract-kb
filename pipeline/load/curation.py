"""人工整理：多約關係、交叉檢查、條款對照、CUAD 資料夾→契約類型、排除清單（含自動偵測的重複收錄）。"""
import json, collections
from pipeline.curation import mappings as M


def run(kb):
    kb.executemany('INSERT INTO relation_type VALUES (?,?,?)', M.RELATIONS)
    for cid, rel, title, cats, kind, sev, spec in M.CROSS:
        kb.execute('INSERT INTO cross_check VALUES (?,?,?,?,?,?)', (cid, rel, title, kind, json.dumps(spec, ensure_ascii=False, sort_keys=True), sev))
        for c in cats:
            kb.execute('INSERT INTO cross_check_clause VALUES (?,?)', (cid, 'cuad:' + c))
    lab = lambda t, l: (kb.execute(f"SELECT id FROM {t} WHERE source_id='sali' AND label_en=?", (l,)).fetchone() or [None])[0]
    mapped, missing = 0, []
    for c, (s, rel) in M.CUAD_SALI.items():
        sid = lab('clause_type', s)
        if not sid:
            missing.append(s)
            continue
        kb.execute('INSERT INTO clause_type_map VALUES (?,?,?)', ('cuad:' + c, sid, rel))
        mapped += 1
    typed = 0
    for folder, sali in M.CUAD_FOLDER_SALI.items():
        tid = lab('contract_type', sali)
        assert tid, sali
        ids = [r[0] for r in kb.execute("SELECT document_id FROM gold WHERE task='type_classify' AND answer=?", (json.dumps(folder),))]
        kb.executemany('UPDATE document SET contract_type_id=? WHERE id=?', [(tid, i) for i in ids])
        typed += len(ids)
    for folder, rules in M.CUAD_MIXED_FOLDER.items():
        for did, head in kb.execute("""SELECT g.document_id, substr(t.text_clean,1,400) FROM gold g JOIN document_text t ON t.document_id=g.document_id
                                       WHERE g.task='type_classify' AND g.answer=?""", (json.dumps(folder),)).fetchall():
            hit = [s for k, s in rules if k in head.upper()]
            assert len(hit) == 1, (did, hit)   # 每份只能命中一條，否則停下來人工看
            tid = lab('contract_type', hit[0])
            assert tid, hit[0]
            kb.execute('UPDATE document SET contract_type_id=? WHERE id=?', (tid, did))
            typed += 1
    for did, why in M.EXCLUDE.items():
        assert kb.execute('UPDATE document SET excluded_reason=? WHERE id=?', (why, did)).rowcount == 1, did
    # 重複收錄：同一來源、原文指紋相同 → 保留 id 最小的一份，其餘標排除（只標記、不刪除）
    groups = collections.defaultdict(list)
    for did, src, h in kb.execute('''SELECT d.id, d.source_id, t.raw_sha256 FROM document d JOIN document_text t ON t.document_id=d.id
                                      WHERE d.excluded_reason IS NULL ORDER BY d.id'''):
        groups[(src, h)].append(did)
    dups = 0
    for ids in groups.values():
        for did in ids[1:]:
            kb.execute('UPDATE document SET excluded_reason=? WHERE id=?', (f'{M.DUP_REASON}（同 {ids[0]}）', did))
            dups += 1
    return {'relations': len(M.RELATIONS), 'cross_checks': len(M.CROSS), 'clause_map': mapped, 'clause_map_missing': missing,
            'cuad_typed': typed, 'excluded_manual': len(M.EXCLUDE), 'excluded_duplicates': dups}
