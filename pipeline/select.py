"""規則選擇（三道關卡的第三道）：只回傳適用範圍完全符合的規則，並列出被排除規則的「全部」原因。"""
import re

# 準據法代碼正規化（輸入常見寫法 → 代碼）
JUR_ALIASES = {
    'TW': ['tw', 'twn', 'taiwan', 'roc', 'republic of china', 'r.o.c.', '中華民國', '台灣', '臺灣', 'taiwan, r.o.c.'],
    'SG': ['sg', 'sgp', 'singapore', '新加坡'],
    'MY': ['my', 'mys', 'malaysia', '馬來西亞'],
    'HK': ['hk', 'hong kong', '香港'],
    'CN': ['cn', 'prc', "people's republic of china", '中國', '中華人民共和國'],
    'JP': ['jp', 'japan', '日本'],
    'GB-ENG': ['england', 'england and wales', 'english law'],
    'US-NY': ['new york', 'state of new york', 'ny'],
    'US-CA': ['california', 'state of california', 'ca'],
    'US-DE': ['delaware', 'state of delaware', 'de'],
}
_ALIAS = {a: k for k, v in JUR_ALIASES.items() for a in v + [k.lower()]}


def norm_jur(j):
    if not j:
        return None
    k = re.sub(r'\s+', ' ', j.strip().lower()).rstrip('.')
    k = re.sub(r'^(the )?laws? of (the )?', '', k)
    k = re.sub(r'\s*\((.*?)\)\s*', r' \1 ', k).strip()   # 「Republic of China (Taiwan)」→ 兩段都比
    if k in _ALIAS:
        return _ALIAS[k]
    hits = {c for a, c in _ALIAS.items() if len(a) > 3 and re.search(r'(?<![a-z])' + re.escape(a) + r'(?![a-z])', k)}
    return hits.pop() if len(hits) == 1 else j.strip().upper()


def select_rules(con, contract_type_id, jurisdiction=None, party_role=None, on_date=None, type_confirmed=False, mode='draft'):
    """只回傳適用範圍完全符合的規則；排除的規則列出「全部」原因。
    mode='production'：只用已審核（reviewed）規則；mode='draft'：草稿也套用，但標示 draft。
    類型未確認時只允許 universal 規則；子類型不繼承上位規則，除非該範圍明示 include_descendants。"""
    jurisdiction = norm_jur(jurisdiction)
    statuses = ('official', 'reviewed') if mode == 'production' else ('official', 'reviewed', 'draft')
    applied, excluded = [], []
    for rid, title, status, prereq in con.execute(
            f"SELECT id,title_zh,status,(SELECT group_concat(question,'；') FROM confirm_question q WHERE q.rule_id=rule.id) FROM rule WHERE status IN ({','.join('?' * len(statuses))}) ORDER BY id", statuses).fetchall():
        reasons, ok = [], False
        for uni, ct, jur, role, vf, vt, desc in con.execute(
                'SELECT universal,contract_type_id,jurisdiction,party_role,valid_from,valid_to,include_descendants FROM rule_scope WHERE rule_id=?', (rid,)):
            if uni:
                ok = True; break
            if not type_confirmed:
                reasons.append('契約類型尚未確認，只套用通用規則'); continue
            if ct != contract_type_id and not (desc and _is_ancestor(con, ct, contract_type_id)):
                reasons.append(f'適用類型不符（限 {_label(con, ct)}）'); continue
            if jur and jur != jurisdiction:
                reasons.append(f'準據法不符（限 {jur}，本約 {jurisdiction or "未知"}）'); continue
            if role and role != party_role:
                reasons.append(f'立場不符或未選立場（此版本限 {role}）' if party_role else f'需先選擇我方立場（此版本限 {role}）'); continue
            if on_date and ((vf and on_date < vf) or (vt and on_date > vt)):
                reasons.append('不在規則有效期間'); continue
            ok = True; break
        item = {'rule': rid, 'title': title, 'status': status}
        if ok:
            if prereq:
                item['prerequisite'] = prereq
            applied.append(item)
        else:
            excluded.append({**item, 'reasons': sorted(set(reasons)) or ['無適用範圍']})
    return applied, excluded


def _label(con, ct):
    r = con.execute('SELECT label_en FROM contract_type WHERE id=?', (ct,)).fetchone()
    return r[0] if r else ct


def _is_ancestor(con, anc, node):
    seen = 0
    while node and seen < 50:
        r = con.execute('SELECT parent_id FROM contract_type WHERE id=?', (node,)).fetchone()
        node = r[0] if r else None
        if node == anc:
            return True
        seen += 1
    return False


