"""經銷／代理審閱規則（草稿）→ rule / rule_scope / rule_basis / confirm_question / rule_cross_check / type_signal / confusable_pair。"""
import json, re
from .common import sha
from pipeline.curation import playbook_da as P

ROLE_SUFFIX = {'supplier': '（供應商立場）', 'distributor': '（經銷商立場）', 'principal': '（本人立場）', 'agent': '（代理人立場）'}


def _type(kb, label):
    r = kb.execute("SELECT id FROM contract_type WHERE source_id='sali' AND label_en=?", (label,)).fetchone()
    assert r, label
    return r[0]


def run(kb):
    tid = {t: _type(kb, t) for t in (P.D, P.A, P.R)}
    for t, kind, pat, w, lang, note in P.SIGNALS:
        kb.execute('INSERT INTO type_signal (contract_type_id,kind,pattern,flags,lang,weight,note,source_id) VALUES (?,?,?,?,?,?,?,?)',
                   (tid[t], kind, pat, 'i', lang, w, note, 'curation'))
    multi = ('多因素判斷：以誰的名義締約、為誰計算、誰承擔庫存與價格風險、所有權何時移轉、是否只招攬不締約。'
             '以本人名義＝代理（民法§103）；買進再轉售＝買賣（§345）；以自己名義為他人計算＝行紀（§576）；只報告訂約機會或媒介＝居間（§565）')
    pairs = [(tid[P.A], tid[P.D], multi), (tid[P.A], tid[P.R], multi),
             (tid[P.D], tid[P.R], 'SALI 將 Reseller 列為 Distributor 之子類型；本庫規則不自動繼承，逐條指定適用類型')]
    for a, b, test in pairs:
        a, b = sorted((a, b))
        kb.execute('INSERT INTO confusable_pair VALUES (?,?,?,?)', (a, b, test, 'curation'))
    n = skipped = 0
    for rid, title, cat, kind, spec, sev, basis, variants, prereq in P.RULES:
        spec = dict(spec)
        xc = spec.pop('cross_check', None)
        xids, xnote = [], None
        if xc:
            m = re.match(r'(X-[A-Z-]+)(.*)', xc)
            if m:
                xids = [m.group(1)]
                xnote = m.group(2).strip('（）() ') or None
            else:
                xnote = xc
        if xnote:
            spec['cross_note'] = xnote
        rows = []
        for k, ref, q, role in basis:
            if k == 'law':
                aid = 'TW:' + ref.split(':', 1)[1] if ref.startswith('TW:') else ref
                rows.append(('law', aid, None, None, q, role))
            else:   # 統計：clause_stat 有該列（n≥10、k>0）才引用，否則略過
                ctype, ccat = ref.split(':', 2)[2], q[1]
                st = kb.execute('''SELECT s.contract_type_id, s.clause_type_id, s.n_docs, s.k_with_clause FROM clause_stat s
                                   JOIN contract_type t ON t.id=s.contract_type_id WHERE t.label_en=? AND s.clause_type_id=?''',
                                (ctype, 'cuad:' + ccat)).fetchone()
                if not st or st[2] < 10 or st[3] == 0:
                    skipped += 1
                    continue
                quote = f'CUAD 篩選後 {st[2]} 份「{ctype}」中 {st[3]} 份有律師標註「{ccat}」'
                rows.append(('stat', None, st[0], st[1], quote, 'reference'))
        assert rows, f'{rid} 沒有任何可用依據'
        for suf, role, types, jur, pos in variants:
            vid = rid + suf
            kb.execute('''INSERT INTO rule (id,title_zh,origin,clause_type_id,check_kind,check_spec,pos_preferred,pos_fallback,pos_unacceptable,
                          escalate_when,severity,status) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)''',
                       (vid, title + ROLE_SUFFIX.get(role, ''), 'playbook', ('cuad:' + cat) if cat else None, kind,
                        json.dumps(spec, ensure_ascii=False, sort_keys=True), pos['pref'], pos['fb'], pos['bad'], pos['esc'], sev, 'draft'))
            if prereq:
                kb.execute('INSERT INTO confirm_question VALUES (?,?)', (vid, prereq))
            for x in xids:
                kb.execute('INSERT INTO rule_cross_check VALUES (?,?)', (vid, x))
            for t in types:
                kb.execute('INSERT INTO rule_scope (rule_id,universal,contract_type_id,jurisdiction,party_role,include_descendants) VALUES (?,?,?,?,?,0)',
                           (vid, 0, tid[t], jur, role))
            for k, aid, sct, scl, q, brole in rows:
                kb.execute('''INSERT INTO rule_basis (rule_id,role,law_article_id,section_id,stat_contract_type_id,stat_clause_type_id,quote,quote_sha256)
                              VALUES (?,?,?,?,?,?,?,?)''', (vid, brole, aid, None, sct, scl, q, sha(q)))
            n += 1
    return {'rules': n, 'signals': len(P.SIGNALS), 'stat_basis_skipped': skipped}
