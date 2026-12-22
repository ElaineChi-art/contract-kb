"""行政院應記載／不得記載事項 → 官方規則（REQ-13）。
每一項＝一條規則；依據＝該項公告原文（section）＋消保法§17。編號用條號（不是流水號），公告增刪一項不會讓其他規則換號。"""
import json
from .common import sha
from pipeline.curation import mappings as M

KIND = {'must': 'M', 'must_not': 'N'}
PAIRS = ('「」', '（）', '()', '『』', '【】')
MAX = 60


def _open(t):
    return any(t.count(a) > t.count(b) for a, b in PAIRS)


def rule_name(title, text):
    """規則名稱（只供顯示；依據引文永遠是全文）：取標題行；括號沒閉合就接下一行；太長在標點處截斷加「…」。"""
    lines = text.split('\n')
    t = title or lines[0]
    i = 1
    while _open(t) and i < len(lines) and len(t) < 200:
        t += lines[i].strip()
        i += 1
    if len(t) > MAX:
        cut = max(t.rfind(p, 0, MAX) for p in '，。；、：')
        t = t[:cut if cut >= 20 else MAX] + '…'
    return t


def run(kb):
    law17 = kb.execute('SELECT text FROM law_article WHERE id=?', (M.LAW17,)).fetchone()
    assert law17, '找不到消保法§17'
    for q in (M.Q_VOID, M.Q_IMPLIED):
        assert q in law17[0], f'消保法§17 引文不在現行條文中：{q}'
    parents = set(M.PARENT.values())
    rows = kb.execute('''SELECT s.id, s.document_id, s.number_int, s.idx, s.title, s.text, s.section_kind, d.contract_type_id, t.label_zh, d.quality_note
                         FROM section s JOIN document d ON d.id=s.document_id JOIN contract_type t ON t.id=d.contract_type_id
                         WHERE d.kind='mandatory_items' AND d.excluded_reason IS NULL AND s.rule_unit=1
                         ORDER BY s.document_id, s.idx''').fetchall()
    used, n, docs = set(), 0, set()
    for sid, did, num, idx, title, text, kind, tid, tname, qnote in rows:
        k = KIND[kind]
        base = f"EY-{did.split(':')[1][:8]}-{k}{(num or 0):03d}"
        rid, i = base, 1
        while rid in used:           # 同一章節條號重複（公告本身編號重複）→ 加 -2、-3，並在備註標示
            i += 1
            rid = f'{base}-{i}'
        used.add(rid)
        name = rule_name(title, text)
        if k == 'M':
            pos = ('契約已記載本項，且內容不低於公告標準', None, '內容違反本項公告（依消保法§17第4項，該條款無效）',
                   '契約未記載本項（依消保法§17第5項，本項仍構成契約內容；應提醒補正）')
            quotes = [M.Q_VOID, M.Q_IMPLIED]
            title_zh = f'應記載：{name}'
        else:
            pos = ('契約未記載本項所列內容', None, '契約記載本項所列內容（依消保法§17第4項，該條款無效）', None)
            quotes = [M.Q_VOID]
            title_zh = f'不得記載：{name}'
        spec = {'mode': 'must_include' if k == 'M' else 'must_not_include', 'source': '行政院核定公告之應記載及不得記載事項',
                'compare': '逐項比對契約條款與公告原文；數字門檻（如「不得少於」）以程式比對，文字以引文佐證'}
        note = '官方公告原文，機械轉換，未經人工逐條複核' + ('；公告本身條號重複' if i > 1 else '')
        status = 'official'
        if qnote:                    # 版面錯亂的文件：不假裝正確，標需重新確認
            status, note = 'needs_recheck', note + '；⚠ ' + qnote
        kb.execute('''INSERT INTO rule (id,title_zh,origin,clause_type_id,check_kind,check_spec,pos_preferred,pos_fallback,pos_unacceptable,
                      escalate_when,severity,status,review_note) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                   (rid, title_zh, 'official', None, 'ai_with_quote', json.dumps(spec, ensure_ascii=False, sort_keys=True), *pos, 'high', status, note))
        kb.execute('INSERT INTO confirm_question VALUES (?,?)', (rid, '契約是否為企業經營者與消費者間之定型化契約（消保法§2）'))
        kb.execute('INSERT INTO rule_scope (rule_id,universal,contract_type_id,jurisdiction,party_role,include_descendants) VALUES (?,?,?,?,?,?)',
                   (rid, 0, tid, 'TW', None, 1 if tname in parents else 0))
        kb.execute('INSERT INTO rule_basis (rule_id,role,section_id,quote,quote_sha256) VALUES (?,?,?,?,?)', (rid, 'governing_law', sid, text, sha(text)))
        for q in quotes:
            kb.execute('INSERT INTO rule_basis (rule_id,role,law_article_id,quote,quote_sha256) VALUES (?,?,?,?,?)', (rid, 'governing_law', M.LAW17, q, sha(q)))
        n += 1
        docs.add(did)
    no_rules = [r[0] for r in kb.execute('''SELECT title FROM document d WHERE kind='mandatory_items' AND excluded_reason IS NULL
                                            AND NOT EXISTS (SELECT 1 FROM section s WHERE s.document_id=d.id AND s.rule_unit=1)''')]
    return {'official_rules': n, 'documents': len(docs), 'docs_without_items': no_rules}
