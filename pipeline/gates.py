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
    for q, law, sec, rul in kb.execute('''SELECT b.quote, a.text, s.text, g.text_clean FROM rule_basis b
                                     LEFT JOIN law_article a ON a.id=b.law_article_id LEFT JOIN section s ON s.id=b.section_id
                                     LEFT JOIN ruling g ON g.id=b.ruling_id
                                     WHERE b.stat_clause_type_id IS NULL'''):
        src = law if law is not None else (sec if sec is not None else rul)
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
    for t in ('section_fts', 'rule_fts', 'law_fts', 'ruling_fts'):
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
    tables = ['document', 'section', 'annotation', 'law_article', 'rule', 'rule_basis', 'contract_type', 'clause_type',
              'nli_label', 'nli_span', 'acord_pair', 'acord_clause', 'maud_example', 'maud_text', 'ruling', 'ledgar_provision']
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


def basis_validity(kb):
    """依據效力（類似 KeyCite，ADR-16）：法規廢止、條文刪除、函釋廢止。"""
    out = []
    n = _q(kb, """SELECT count(*) FROM basis_status bs JOIN rule r ON r.id=bs.rule_id JOIN rule_basis b ON b.id=bs.rule_basis_id
                  WHERE r.status IN ('official','reviewed') AND b.role='governing_law' AND bs.status<>'current'""")
    out.append(('官方／已審規則的適用法律依據必須現行（不得是已廢止法規、已刪除條文、已廢止函釋）', n == 0, n, '0', BLOCK))
    n = _q(kb, "SELECT count(*) FROM basis_status bs JOIN rule r ON r.id=bs.rule_id WHERE r.status NOT IN ('official','reviewed') AND bs.status<>'current'")
    out.append(('草稿規則引用已失效的依據（⑧ 依據效力會標示）', True, n, '僅提示', WARN))
    n = _q(kb, "SELECT count(*) FROM basis_status WHERE status NOT IN ('current','repealed','deleted') OR (status<>'current' AND reason IS NULL)")
    out.append(('依據效力只有現行／已廢止／已刪除且失效都有原因', n == 0, n, '0', BLOCK))
    return out


def new_sources(kb):
    """2026-12-23 新增來源的關卡：ContractNLI、ACORD、MAUD、行政函釋、LEDGAR、授權狀態。"""
    out = []
    # 授權
    n = _q(kb, """SELECT count(*) FROM rule_basis b LEFT JOIN section s ON s.id=b.section_id LEFT JOIN document d ON d.id=s.document_id
                  LEFT JOIN ruling g ON g.id=b.ruling_id JOIN source o ON o.id=coalesce(d.source_id, g.source_id)
                  WHERE o.use_scope<>'review' OR o.license_status<>'confirmed'""")
    out.append(('授權待確認／僅供訓練評測的來源不得當規則依據', n == 0, n, '0', BLOCK))
    n = _q(kb, "SELECT count(*) FROM source WHERE attribution IS NULL OR attribution=''")
    out.append(('每個來源都有出處註記（CC BY／政府開放資料要求）', n == 0, n, '0', BLOCK))
    n = _q(kb, "SELECT count(*) FROM source WHERE id='ledgar' AND (license_status<>'unconfirmed' OR use_scope<>'training_eval_only')")
    out.append(('LEDGAR 標示授權待確認、僅供訓練評測', n == 0, n, '0', BLOCK))
    # ContractNLI
    h = _q(kb, 'SELECT count(*) FROM nli_hypothesis')
    n = _q(kb, 'SELECT count(*) FROM nli_document d WHERE (SELECT count(*) FROM nli_label l WHERE l.document_id=d.document_id) <> ?', h)
    out.append((f'ContractNLI 每份契約 {h} 個假設都有判定', n == 0 and h > 0, n, '0', BLOCK))
    n = _q(kb, """SELECT count(*) FROM nli_label l WHERE (l.choice='NotMentioned') =
                  EXISTS (SELECT 1 FROM nli_evidence e WHERE e.document_id=l.document_id AND e.hypothesis_id=l.hypothesis_id)""")
    out.append(('ContractNLI 蘊含／矛盾必有證據段落、未提及不得有證據', n == 0, n, '0', BLOCK))
    n = _q(kb, 'SELECT count(*) FROM nli_span p JOIN document_text t ON t.document_id=p.document_id WHERE p.char_end > length(t.text_raw)')
    out.append(('ContractNLI 證據段落位置都在原文範圍內', n == 0, n, '0', BLOCK))
    n = _q(kb, """SELECT count(*) FROM nli_document n JOIN document d ON d.id=n.document_id JOIN contract_type t ON t.id=d.contract_type_id
                  WHERE t.label_en<>'Nondisclosure Agreement' OR d.source_id<>'contractnli'""")
    out.append(('ContractNLI 文件都是保密契約類型', n == 0, n, '0', BLOCK))
    # ACORD
    n = _q(kb, 'SELECT count(*) FROM acord_pair p JOIN acord_query q ON q.id=p.query_id WHERE p.split<>q.split')
    out.append(('ACORD 配對的資料分割與查詢一致（不得洩漏測試集）', n == 0, n, '0', BLOCK))
    n = _q(kb, 'SELECT count(*) FROM acord_query q WHERE NOT EXISTS (SELECT 1 FROM acord_pair p WHERE p.query_id=q.id AND p.score>=3)')
    out.append(('ACORD 每個查詢至少有一條 4 星以上條款', n == 0, n, '0', BLOCK))
    # MAUD
    n = _q(kb, 'SELECT count(*) FROM maud_text WHERE id <> sha256(text)')
    out.append(('MAUD 原文代碼＝原文指紋', n == 0, n, '0', BLOCK))
    n = _q(kb, 'SELECT count(*) FROM maud_question q WHERE NOT EXISTS (SELECT 1 FROM maud_example e WHERE e.question_id=q.id)')
    out.append(('MAUD 每題都有例題', n == 0, n, '0', BLOCK))
    n = _q(kb, "SELECT count(*) FROM maud_example WHERE split='test' AND data_type='rare_answers'")
    out.append(('MAUD 測試集不含律師改寫的罕見答案例（與官方說明一致）', n == 0, n, '0', BLOCK))
    # 行政函釋
    n = _q(kb, "SELECT count(*) FROM ruling WHERE (repeal_note_raw IS NOT NULL) <> (repeal_source='upstream_note' AND repealed=1)")
    out.append(('函釋：上游有廢止註記 ⇔ 標為已廢止', n == 0, n, '0', BLOCK))
    n = _q(kb, "SELECT count(*) FROM ruling WHERE issued_on IS NULL OR (source_id='fscbank' AND (doc_no IS NULL OR doc_no=''))")
    out.append(('函釋都有發文日期；銀行局函釋都有文號', n == 0, n, '0', BLOCK))
    n = _q(kb, "SELECT count(*) FROM ruling WHERE source_id='fsc' AND doc_no IS NULL")
    out.append(('金管會 RSS 中沒有文號的公告（例：下架公告、補助公告，非函釋本身）', True, n, '僅提示', WARN))
    n = _q(kb, "SELECT count(*) FROM ruling WHERE doc_no IS NOT NULL AND doc_no NOT GLOB '*[0-9]*'")
    out.append(('文號都含數字', n == 0, n, '0', BLOCK))
    n = _q(kb, "SELECT count(*) FROM ruling WHERE text_clean GLOB '*<[a-zA-Z/]*>*' OR text_clean GLOB '*&[a-z]*;*'")
    out.append(('函釋清理後不殘留 HTML 標籤或實體', n == 0, n, '0', BLOCK))
    n = _q(kb, "SELECT count(*) FROM source_snapshot WHERE source_id='fsc'")
    out.append(('金管會最新法令函釋 RSS 有快照（0＝從未抓成功，本版不含）', True, n, '僅提示', WARN))
    n = _q(kb, "SELECT count(*) FROM ruling WHERE text_clean=''")
    out.append(('函釋全文空白（上游沒有全文）', True, n, '僅提示', WARN))
    n = _q(kb, "SELECT count(*) FROM ruling_repeal WHERE target_ruling_id IS NULL")
    out.append(('廢止公告引用的文號本庫未收錄（無法標記）', True, n, '僅提示', WARN))
    # LEDGAR
    n = _q(kb, 'SELECT count(*) FROM ledgar_label l WHERE NOT EXISTS (SELECT 1 FROM ledgar_provision p WHERE p.label_id=l.id)')
    out.append(('LEDGAR 每個標籤都有條款', n == 0 and _q(kb, 'SELECT count(*) FROM ledgar_label') > 0, n, '0', BLOCK))
    return out


def run_all(kb, prev):
    res = integrity(kb) + cleanliness(kb) + basis_validity(kb) + new_sources(kb) + drift(kb, prev)
    rows = [{'name': n, 'pass': bool(ok), 'value': v, 'threshold': th, 'level': lv} for n, ok, v, th, lv in res]
    blocked = [r for r in rows if r['level'] == BLOCK and not r['pass']]
    return rows, blocked


def report_md(rows):
    lines = ['| 檢查 | 結果 | 實際值 | 門檻 | 等級 |', '|---|---|---|---|---|']
    for r in rows:
        mark = '✅' if r['pass'] else ('❌' if r['level'] == BLOCK else '⚠️')
        lines.append(f"| {r['name']} | {mark} | {r['value']} | {r['threshold']} | {'擋' if r['level'] == BLOCK else '提示'} |")
    return '\n'.join(lines)
