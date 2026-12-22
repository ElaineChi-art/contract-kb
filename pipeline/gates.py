"""品質關卡（REQ-11/14/18）：任何一項「擋」失敗，就不發布，舊庫照常可用。
每項回傳 (名稱, 通過?, 實際值, 門檻說明)。"""
import json, re

BLOCK, WARN = 'block', 'warn'


def _q(c, sql, *a):
    return c.execute(sql, a).fetchone()[0]


def integrity(kb):
    out = []
    fk = kb.execute('PRAGMA foreign_key_check').fetchall()
    out.append(('外鍵全部對得上', not fk, len(fk), '0', BLOCK))
    ic = kb.execute('PRAGMA integrity_check').fetchone()[0]
    out.append(('SQLite 完整性檢查', ic == 'ok', ic, 'ok', BLOCK))
    n = _q(kb, 'SELECT count(*) FROM rule r WHERE NOT EXISTS (SELECT 1 FROM rule_scope s WHERE s.rule_id=r.id)')
    out.append(('每條規則都有適用範圍', n == 0, n, '0', BLOCK))
    n = _q(kb, 'SELECT count(*) FROM rule r WHERE NOT EXISTS (SELECT 1 FROM rule_basis b WHERE b.rule_id=r.id)')
    out.append(('每條規則都有依據', n == 0, n, '0', BLOCK))
    n = _q(kb, """SELECT count(*) FROM rule r WHERE status IN ('reviewed','official') AND NOT EXISTS
                  (SELECT 1 FROM rule_basis b WHERE b.rule_id=r.id AND b.role<>'reference')""")
    out.append(('已審核／官方規則不得只靠「參考」依據', n == 0, n, '0', BLOCK))
    n = _q(kb, "SELECT count(*) FROM rule r WHERE status='draft' AND NOT EXISTS (SELECT 1 FROM rule_basis b WHERE b.rule_id=r.id AND b.role<>'reference')")
    out.append(('草稿規則只靠參考依據（需人工補依據）', True, n, '僅提示', WARN))
    # 引文逐字存在
    bad = 0
    for q, law, sec in kb.execute('''SELECT b.quote, a.text, s.text FROM rule_basis b
                                     LEFT JOIN law_article a ON a.id=b.law_article_id LEFT JOIN section s ON s.id=b.section_id
                                     WHERE b.stat_clause_type_id IS NULL'''):
        src = law if law is not None else sec
        bad += src is None or q not in src
    out.append(('規則引文逐字存在於依據原文', bad == 0, bad, '0', BLOCK))
    n = _q(kb, 'SELECT count(*) FROM rule_basis WHERE quote_sha256 <> sha256(quote)')
    out.append(('引文指紋正確', n == 0, n, '0', BLOCK))
    # governing_law 的法條：範圍準據法必須等於法條所屬法域
    n = _q(kb, '''SELECT count(*) FROM rule_basis b JOIN law_article a ON a.id=b.law_article_id JOIN law l ON l.id=a.law_id
                  JOIN rule_scope s ON s.rule_id=b.rule_id
                  WHERE b.role='governing_law' AND s.universal=0 AND (s.jurisdiction IS NULL OR s.jurisdiction<>l.jurisdiction)''')
    out.append(('準據法依據只用在同一法域的範圍', n == 0, n, '0', BLOCK))
    n = _q(kb, 'SELECT count(*) FROM section WHERE text <> substr((SELECT text_clean FROM document_text t WHERE t.document_id=section.document_id), char_start+1, char_end-char_start)')
    out.append(('段落文字＝清理後全文的對應位置', n == 0, n, '0', BLOCK))
    n = _q(kb, 'SELECT count(*) FROM annotation WHERE text <> substr((SELECT text_raw FROM document_text t WHERE t.document_id=annotation.document_id), char_start+1, char_end-char_start)')
    out.append(('律師標註逐字對得上原文', n == 0, n, '0', BLOCK))
    n = _q(kb, "SELECT count(*) FROM document WHERE published_on IS NOT NULL AND date(published_on) IS NOT published_on")
    out.append(('日期全是 ISO-8601', n == 0, n, '0', BLOCK))
    n = _q(kb, "SELECT count(*) FROM type_signal WHERE substr(pattern,1,2)='(?'")
    out.append(('辨識特徵不內嵌旗標', n == 0, n, '0', BLOCK))
    # 全文索引與內容表逐筆一致（rank=1 會連內容表一起比；外部內容索引在 rowid 被重編時會默默對錯條文）
    bad = []
    for t in ('section_fts', 'rule_fts', 'law_fts'):
        try:
            kb.execute(f"INSERT INTO {t}({t}, rank) VALUES('integrity-check', 1)")
        except Exception as e:      # 不一致時 SQLite 回報 malformed
            bad.append(f'{t}: {e}')
    out.append(('全文索引與原文一致', not bad, '; '.join(bad) or 0, '0', BLOCK))
    n = _q(kb, 'SELECT count(*) FROM document WHERE contract_type_id IS NULL')
    out.append(('每份文件都有契約類型', n == 0, n, '0', BLOCK))
    n = _q(kb, "SELECT (SELECT count(*) FROM contract_type WHERE label_zh IS NULL OR label_zh='') + (SELECT count(*) FROM clause_type WHERE label_zh IS NULL OR label_zh='')")
    out.append(('每個類型都有中文名', n == 0, n, '0', BLOCK))
    return out


def _has_sha(kb):
    try:
        kb.execute("SELECT sha256('x')").fetchone()
        return True
    except Exception:
        return False


_CJK_SP = re.compile(r'(?<![ \u3000])[\u4e00-\u9fff] [\u4e00-\u9fff](?! )')
_HEAD_SP = re.compile(r'(第[一二三四五六七八九十百零〇]+[條點](之[一二三四五六七八九十]+)?|[壹貳參肆伍陸柒捌玖拾]+、?|附件[一二三四五六七八九十]*|附表[一二三四五六七八九十]*) $')


def cleanliness(kb):
    """清理殘留（cleaning.md §3.4）。只檢查清理後文字；原文保留不動。"""
    out = []
    zh = "document_id IN (SELECT id FROM document WHERE source_id='ey')"
    # 單一空白夾在兩個中文字間＝PDF 抽字殘留；但「第五條 乙方之義務」條號與標題間的空白是原文格式，不算
    n = 0
    for (t,) in kb.execute(f"SELECT text FROM section WHERE {zh}"):
        for m in _CJK_SP.finditer(t):
            if not _HEAD_SP.search(t[t.rfind('\n', 0, m.start()) + 1:m.start() + 2]):
                n += 1
    out.append(('中文字間空白（清理後，不含條號與標題間）', n == 0, n, '0', BLOCK))
    n = _q(kb, f"SELECT count(*) FROM document_text WHERE {zh} AND text_clean GLOB '*[一-龥]\n[一-龥]*'")
    out.append(('中文硬斷行殘留的文件數（表格類可白名單）', True, n, '僅提示，逐份看', WARN))
    n = 0
    for (t,) in kb.execute(f"SELECT text FROM section WHERE {zh}"):
        n += bool(re.search(r'[\ue000-\uf8ff\uf900-\ufaff]', t))
    out.append(('私用區／相容字殘留', n == 0, n, '0', BLOCK))
    n = _q(kb, "SELECT count(*) FROM rule_basis b JOIN section s ON s.id=b.section_id WHERE b.quote GLOB '*\n[0-9]\n*' OR b.quote GLOB '*\n[0-9][0-9]\n*'")
    out.append(('規則引文夾頁碼行', n == 0, n, '0', BLOCK))
    n = _q(kb, "SELECT count(*) FROM rule WHERE origin='official' AND (title_zh GLOB '或*' OR title_zh GLOB '及*' OR title_zh GLOB '之*' OR title_zh GLOB '規定*')")
    out.append(('規則名稱以「或／及／之／規定」開頭（切錯）', n == 0, n, '0', BLOCK))
    n = _q(kb, """SELECT count(*) FROM (SELECT d.source_id, t.raw_sha256 FROM document d JOIN document_text t ON t.document_id=d.id
                  WHERE d.excluded_reason IS NULL GROUP BY 1,2 HAVING count(*)>1)""")
    out.append(('全文相同但未排除的文件組', n == 0, n, '0', BLOCK))
    n = _q(kb, "SELECT count(*) FROM document WHERE extract_status<>'ok' AND excluded_reason IS NULL")
    out.append(('抽不到字的文件都有記錄原因', n == 0, n, '0', BLOCK))
    return out


def drift(kb, prev):
    """與上一版比較數量（REQ-18）。prev 是上一版正式庫的連線；第一次發布時為 None。"""
    out = []
    tables = ['document', 'section', 'annotation', 'law_article', 'rule', 'rule_basis', 'contract_type', 'clause_type']
    for t in tables:
        n = _q(kb, f'SELECT count(*) FROM {t}')
        if prev is None:
            out.append((f'{t} 筆數', n > 0, n, '> 0（第一次發布）', BLOCK))
            continue
        try:
            p = _q(prev, f'SELECT count(*) FROM {t}')
        except Exception:
            p = None
        if not p:
            out.append((f'{t} 筆數', n > 0, n, '上一版無此表', WARN))
            continue
        ratio = n / p
        out.append((f'{t} 筆數（上一版 {p}）', ratio >= 0.95, n, '不得比上一版少 5% 以上', BLOCK))
        if ratio > 1.2:
            out.append((f'{t} 大增', True, n, f'比上一版多 {ratio - 1:.0%}，請確認', WARN))
    return out


def run_all(kb, prev):
    res = integrity(kb) + cleanliness(kb) + drift(kb, prev)
    rows = [{'name': n, 'pass': bool(ok), 'value': v, 'threshold': th, 'level': lv} for n, ok, v, th, lv in res]
    blocked = [r for r in rows if r['level'] == BLOCK and not r['pass']]
    return rows, blocked


def report_md(rows):
    lines = ['| 檢查 | 結果 | 實際值 | 門檻 | 等級 |', '|---|---|---|---|---|']
    for r in rows:
        mark = '✅' if r['pass'] else ('❌' if r['level'] == BLOCK else '⚠️')
        lines.append(f"| {r['name']} | {mark} | {r['value']} | {r['threshold']} | {'擋' if r['level'] == BLOCK else '提示'} |")
    return '\n'.join(lines)
