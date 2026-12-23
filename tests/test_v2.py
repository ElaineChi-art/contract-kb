"""正式庫驗收（schema v2）：python3 -m pytest -q tests/test_v2.py
每個測試標註對應需求（REQ-xx，見 docs/01_需求與範圍.md）；docs/05_測試追蹤矩陣.md 由 tools/trace.py 依此產生。"""
import hashlib, json, re, sqlite3
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parent.parent
KB = ROOT / 'data' / 'build' / 'kb.sqlite'
STATE = ROOT / 'data' / 'state' / 'state.sqlite'
import sys
sys.path.insert(0, str(ROOT))
from pipeline import select


def _conn(p, **kw):
    c = sqlite3.connect(p, **kw)
    c.execute('PRAGMA foreign_keys=ON')
    c.create_function('sha256', 1, lambda s: hashlib.sha256(s.encode()).hexdigest() if s is not None else None)
    return c


@pytest.fixture(scope='module')
def kb():
    c = _conn(f'file:{KB}?mode=ro', uri=True)
    yield c
    c.close()


@pytest.fixture()
def scratch():
    """可寫的測試連線：所有修改都在同一筆交易內，測完一律 ROLLBACK，正式庫不會被改到（不複製 400MB 檔案）。"""
    c = _conn(KB, isolation_level=None)
    c.execute('BEGIN')
    yield c
    c.execute('ROLLBACK')
    c.close()


q1 = lambda c, sql, *a: c.execute(sql, a).fetchone()[0]


# ── 原始層 ──
def test_REQ02_每筆文件都追得到原始快照(kb):
    assert q1(kb, "SELECT count(*) FROM document WHERE source_id IN ('ey','cuad','commonpaper') AND raw_file_id IS NULL") == 0
    # 金管會 RSS 可能被對方擋（雲端 403，ADR-13）而從未有快照：該來源只提示，不算追不到
    assert q1(kb, "SELECT count(*) FROM source s WHERE s.id<>'fsc' AND NOT EXISTS (SELECT 1 FROM source_snapshot n WHERE n.source_id=s.id)") == 0


def test_REQ02_匯入來源全部進正式庫且數量齊全(kb):
    # 使用者要求「所有匯入的來源都要建成系統資料庫」：數量以上游為準，少一份就失敗
    want = {('ey', 'template'): 96, ('ey', 'mandatory_items'): 88, ('cuad', 'real_contract'): 510, ('commonpaper', 'template'): 12,
            ('contractnli', 'real_contract'): 607}
    got = {(a, b): n for a, b, n in kb.execute('SELECT source_id, kind, count(*) FROM document GROUP BY 1, 2')}
    assert got == want
    assert q1(kb, "SELECT count(*) FROM clause_type WHERE source_id='cuad'") == 41
    assert q1(kb, "SELECT count(*) FROM annotation") == 13823
    assert q1(kb, "SELECT count(*) FROM contract_type WHERE source_id='sali'") > 200
    assert q1(kb, "SELECT count(*) FROM clause_type WHERE source_id='sali'") > 700


def test_REQ02_每份文件都有契約類型(kb):
    assert q1(kb, 'SELECT count(*) FROM document WHERE contract_type_id IS NULL') == 0


def test_REQ02_每個類型都有中文名且標明來源(kb):
    for t in ('contract_type', 'clause_type'):
        assert q1(kb, f"SELECT count(*) FROM {t} WHERE label_zh IS NULL OR label_zh='' OR label_zh_source IS NULL") == 0, t


def test_REQ04_快照記錄上游版本與指紋(kb):
    assert q1(kb, "SELECT count(*) FROM raw_file WHERE length(sha256)<>64") == 0
    assert q1(kb, "SELECT count(*) FROM source_snapshot WHERE source_id IN ('cuad','moj','contractnli','acord','maud','fsc','fscbank','ledgar') AND upstream_version IS NULL") == 0
    # HF 來源鎖定 40 碼 revision
    for sid in ('acord', 'maud', 'ledgar'):
        uv = json.loads(q1(kb, "SELECT upstream_version FROM source_snapshot WHERE source_id=?", sid))
        assert uv['type'] == 'hf-revision' and re.fullmatch(r'[0-9a-f]{40}', uv['id']), sid


# ── 清理層 ──
def test_REQ05_原文保留且清理後另存(kb):
    assert q1(kb, "SELECT count(*) FROM document_text WHERE text_raw='' AND text_clean<>''") == 0
    assert q1(kb, "SELECT count(*) FROM document d WHERE extract_status='ok' AND NOT EXISTS (SELECT 1 FROM document_text t WHERE t.document_id=d.id)") == 0


def test_REQ06_清理規則有命中紀錄(kb):
    assert q1(kb, "SELECT count(DISTINCT rule_name) FROM clean_hit") >= 4
    assert q1(kb, "SELECT sum(hits) FROM clean_hit") > 0


def test_REQ07_段落文字等於清理後全文對應位置(kb):
    assert q1(kb, """SELECT count(*) FROM section s JOIN document_text t ON t.document_id=s.document_id
                     WHERE s.text <> substr(t.text_clean, s.char_start+1, s.char_end-s.char_start)""") == 0


def test_REQ07_內文引用的第X條不會被切成新條(kb):
    bad = q1(kb, """SELECT count(*) FROM section WHERE level='article' AND
                    (text GLOB '第*條之*' AND substr(text, instr(text,'條')+1, 1)='之' OR text GLOB '第*條或*' OR text GLOB '第*條及*')
                    AND length(number_raw) > 0 AND instr(text, number_raw || '之') = 1""")
    assert bad == 0
    # 官方規則名稱不得以連接詞開頭（切錯的徵兆）
    assert q1(kb, "SELECT count(*) FROM rule WHERE origin='official' AND (title_zh GLOB '*：或*' OR title_zh GLOB '*：及*' OR title_zh GLOB '*：之*')") == 0


def test_REQ08_抽不到字也入庫並記原因(kb):
    assert q1(kb, "SELECT count(*) FROM document WHERE extract_status<>'ok' AND excluded_reason IS NULL") == 0


# ── 正式層 ──
def test_REQ09_外鍵與主鍵(kb):
    assert kb.execute('PRAGMA foreign_key_check').fetchall() == []
    for (t,) in kb.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE '%fts%' AND name NOT LIKE 'sqlite_%'"):
        pk = [r for r in kb.execute(f'PRAGMA table_info("{t}")') if r[5]]
        assert pk, f'{t} 沒有主鍵'


def test_REQ09_資料庫拒絕不合法資料(scratch):
    bad = [
        "INSERT INTO rule_scope (rule_id,universal,contract_type_id) VALUES ((SELECT id FROM rule LIMIT 1),0,NULL)",
        "INSERT INTO rule_basis (rule_id,role,quote,quote_sha256) VALUES ((SELECT id FROM rule LIMIT 1),'reference','x','" + 'a' * 64 + "')",
        "INSERT INTO rule_scope (rule_id,universal,contract_type_id,jurisdiction) VALUES ((SELECT id FROM rule LIMIT 1),0,(SELECT id FROM contract_type LIMIT 1),'XX')",
        "INSERT INTO rule_scope (rule_id,universal,contract_type_id,party_role) VALUES ((SELECT id FROM rule LIMIT 1),0,(SELECT id FROM contract_type LIMIT 1),'boss')",
        "UPDATE document SET published_on='103/11/12' WHERE rowid=1",
        "INSERT INTO type_signal (contract_type_id,kind,pattern,lang,weight,note,source_id) VALUES ((SELECT id FROM contract_type LIMIT 1),'title','(?i)x','en',1,'n','curation')",
    ]
    for sql in bad:
        with pytest.raises(sqlite3.IntegrityError):
            scratch.execute(sql)


def test_REQ10_日期皆為ISO(kb):
    for t, c in (('document', 'published_on'), ('law', 'modified_on'), ('rule_scope', 'valid_from'), ('rule_scope', 'valid_to')):
        assert q1(kb, f"SELECT count(*) FROM {t} WHERE {c} IS NOT NULL AND date({c}) IS NOT {c}") == 0


def test_REQ11_引文逐字存在且指紋正確(kb):
    rows = kb.execute('''SELECT b.quote, coalesce(a.text, s.text), b.quote_sha256, sha256(b.quote) FROM rule_basis b
                         LEFT JOIN law_article a ON a.id=b.law_article_id LEFT JOIN section s ON s.id=b.section_id
                         WHERE b.stat_clause_type_id IS NULL''').fetchall()
    assert rows and all(q in src for q, src, _, _ in rows)
    assert all(a == b for _, _, a, b in rows)


def test_REQ11_官方與已審規則不能只靠參考依據(kb):
    assert q1(kb, """SELECT count(*) FROM rule r WHERE status IN ('official','reviewed') AND NOT EXISTS
                     (SELECT 1 FROM rule_basis b WHERE b.rule_id=r.id AND b.role<>'reference')""") == 0


def test_REQ11_統計只能當參考且樣本夠(kb):
    assert q1(kb, "SELECT count(*) FROM rule_basis WHERE stat_clause_type_id IS NOT NULL AND role<>'reference'") == 0
    assert q1(kb, """SELECT count(*) FROM rule_basis b JOIN clause_stat s ON s.contract_type_id=b.stat_contract_type_id
                     AND s.clause_type_id=b.stat_clause_type_id WHERE s.n_docs<10 OR s.k_with_clause=0""") == 0


def _ids(kb, t, j, role=None, mode='draft', confirmed=True):
    return {x['rule'] for x in select.select_rules(kb, t, j, role, type_confirmed=confirmed, mode=mode)[0]}


def _t(kb, label):
    return q1(kb, "SELECT id FROM contract_type WHERE label_en=?", label)


def test_REQ12_類型不混用(kb):
    car, rent = 'tw:汽車買賣', 'tw:住宅租賃'
    own = lambda t: {r for (r,) in kb.execute('SELECT rule_id FROM rule_scope WHERE contract_type_id=?', (t,))}
    a, b = _ids(kb, car, 'TW', mode='production'), _ids(kb, rent, 'TW', mode='production')
    assert a == own(car) and b == own(rent) and not a & b
    assert _ids(kb, _t(kb, 'Nondisclosure Agreement'), 'TW') == set()


def test_REQ12_準據法不符不套(kb):
    assert _ids(kb, 'tw:汽車買賣', 'SG', mode='production') == set()
    sg = _ids(kb, _t(kb, 'Distributor Agreement'), 'SG', 'distributor')
    assert not sg & {'DA-005A', 'DA-006', 'DA-014', 'DA-017T', 'DA-020'}


def test_REQ12_子類型不偷繼承(kb):
    D = _t(kb, 'Distributor Agreement')
    for (kid,) in kb.execute('SELECT id FROM contract_type WHERE parent_id=?', (D,)):
        own = {r for (r,) in kb.execute('SELECT rule_id FROM rule_scope WHERE contract_type_id=?', (kid,))}
        assert _ids(kb, kid, 'TW', 'distributor') <= own


def test_REQ12_明示繼承才繼承(kb):
    kid = q1(kb, "SELECT id FROM contract_type WHERE label_zh LIKE '一般護理之家(委託型)%'")
    par = {r for (r,) in kb.execute("SELECT rule_id FROM rule_scope WHERE contract_type_id='tw:一般護理之家'")}
    assert par and par <= _ids(kb, kid, 'TW', mode='production')


def test_REQ12_立場與類型未確認(kb):
    D = _t(kb, 'Distributor Agreement')
    app, exc = select.select_rules(kb, D, 'TW', None, type_confirmed=True)
    r = [x for x in exc if x['rule'] == 'DA-010-S']
    assert r and any('需先選擇我方立場' in s for s in r[0]['reasons'])
    assert _ids(kb, D, 'TW', 'distributor', confirmed=False) == set()


def test_REQ12_準據法寫法正規化(kb):
    A = _t(kb, 'Agency Agreement')
    a = [_ids(kb, A, j, 'agent') for j in ('TW', 'Taiwan', 'the laws of the Republic of China (Taiwan)')]
    assert a[0] == a[1] == a[2] and 'DA-006' in a[0]


def test_REQ12_正式模式不套草稿(kb):
    assert _ids(kb, _t(kb, 'Distributor Agreement'), 'TW', 'distributor', mode='production') == set()


def test_REQ13_官方規則附公告原文與消保法17(kb):
    n = q1(kb, "SELECT count(*) FROM rule WHERE origin='official'")
    bad = q1(kb, """SELECT count(*) FROM rule r WHERE origin='official' AND (
                    NOT EXISTS (SELECT 1 FROM rule_basis b WHERE b.rule_id=r.id AND b.section_id IS NOT NULL)
                 OR NOT EXISTS (SELECT 1 FROM rule_basis b WHERE b.rule_id=r.id AND b.law_article_id='TW:消費者保護法:17'))""")
    assert n > 1500 and bad == 0


def test_REQ13_官方規則來自應記載或不得記載章節(kb):
    assert q1(kb, """SELECT count(*) FROM rule r JOIN rule_basis b ON b.rule_id=r.id JOIN section s ON s.id=b.section_id
                     WHERE r.origin='official' AND ((r.id GLOB '*-M[0-9]*' AND s.section_kind<>'must') OR (r.id GLOB '*-N[0-9]*' AND s.section_kind<>'must_not'))""") == 0


# ── 發布、版本、變動 ──
def test_REQ15_有版本號(kb):
    meta = dict(kb.execute('SELECT key,value FROM kb_meta'))
    assert re.fullmatch(r'\d{4}\.\d{2}\.\d{2}-[0-9a-f]{8}', meta['kb_version'])
    assert meta['schema_version'] == '2' and json.loads(meta['snapshots'])


def test_REQ16_法條改了會被偵測(scratch):
    from pipeline import state
    st = sqlite3.connect(':memory:')
    st.executescript((ROOT / 'schema' / 'state.sql').read_text(encoding='utf-8'))
    run = state.start_run(st, 'test')
    fp = state.current_fingerprints(scratch)
    state.record_publish(st, run, 'v1', fp, [], [])
    scratch.execute("UPDATE law_article SET text=text||'（測試修正）' WHERE id='TW:民法:103'")
    changes, _ = state.diff_against_previous(st, scratch, 'v1')
    hit = [c for c in changes if c[2] == 'TW:民法:103']
    expect = {r for (r,) in scratch.execute("SELECT DISTINCT rule_id FROM rule_basis WHERE law_article_id='TW:民法:103'")}
    assert hit and set(hit[0][5]) == expect and len(changes) == 1   # 只有改的那條


def test_REQ16_未變動時不誤報(scratch):
    from pipeline import state
    st = sqlite3.connect(':memory:')
    st.executescript((ROOT / 'schema' / 'state.sql').read_text(encoding='utf-8'))
    state.record_publish(st, state.start_run(st, 't'), 'v1', state.current_fingerprints(scratch), [], [])
    assert state.diff_against_previous(st, scratch, 'v1')[0] == []


def test_REQ17_審核紀錄只能新增():
    st = _conn(STATE)
    st.executescript((ROOT / 'schema' / 'state.sql').read_text(encoding='utf-8'))
    st.execute("INSERT INTO review_log (at,reviewer,rule_id,kb_version,action) VALUES ('2026-01-01T00:00:00Z','test','X','v','comment')")
    with pytest.raises(sqlite3.IntegrityError):
        st.execute('DELETE FROM review_log')
    with pytest.raises(sqlite3.IntegrityError):
        st.execute("UPDATE review_log SET reviewer='x'")
    st.rollback()
    st.close()


def test_REQ17_狀態庫有發布紀錄():
    st = _conn(f'file:{STATE}?mode=ro', uri=True)
    assert q1(st, "SELECT count(*) FROM build_run WHERE status='published'") >= 1
    v = q1(st, "SELECT kb_version FROM build_run WHERE status='published' ORDER BY id DESC LIMIT 1")
    assert q1(st, "SELECT count(*) FROM basis_fingerprint WHERE kb_version=?", v) > 0


# ── 品質 ──
def test_REQ18_品質關卡全過(scratch):
    from pipeline import gates
    rows, blocked = gates.run_all(scratch, None)   # 全文索引檢查要可寫連線；交易測完回滾
    assert not blocked, [(b['name'], b['value']) for b in blocked]


def test_REQ18_CUAD標註逐字對得上原文(kb):
    assert q1(kb, """SELECT count(*) FROM annotation a JOIN document_text t ON t.document_id=a.document_id
                     WHERE a.text <> substr(t.text_raw, a.char_start+1, a.char_end-a.char_start)""") == 0
    assert q1(kb, 'SELECT count(*) FROM annotation') > 10000


def test_REQ18_主要查詢有用索引(kb):
    plan = ' '.join(r[3] for r in kb.execute("EXPLAIN QUERY PLAN SELECT rule_id FROM rule_scope WHERE contract_type_id='x'"))
    assert 'USING INDEX' in plan or 'USING COVERING INDEX' in plan, plan


def test_REQ21_沒有使用者真實契約(kb):
    assert q1(kb, "SELECT count(*) FROM document WHERE source_id NOT IN ('sali','cuad','ey','moj','commonpaper','curation','contractnli')") == 0
    assert q1(kb, "SELECT count(*) FROM source WHERE id NOT IN ('sali','cuad','ey','moj','commonpaper','curation','contractnli','acord','maud','fsc','fscbank','ledgar')") == 0
    assert q1(kb, "SELECT count(*) FROM source WHERE redistributable=0") == 0


def test_REQ18_品質關卡真的會擋髒資料(scratch):
    """防「關卡查了 0 筆所以永遠通過」：故意塞一筆髒資料，關卡必須擋下。"""
    from pipeline import gates
    sid = q1(scratch, "SELECT s.id FROM section s JOIN document d ON d.id=s.document_id WHERE d.source_id='ey' LIMIT 1")
    scratch.execute("UPDATE section SET text=text||'消 費者' WHERE id=?", (sid,))
    scratch.execute("UPDATE section SET text=text||char(63640) WHERE id=?", (sid,))   # U+F898 私用區字
    # 模擬 rowid 被重編：法條換了 rowid，全文索引就對錯條文
    scratch.execute("UPDATE law_article SET rowid=(SELECT max(rowid)+1 FROM law_article) WHERE rowid=(SELECT min(rowid) FROM law_article WHERE is_deleted=0)")
    scratch.execute("UPDATE document SET contract_type_id=NULL WHERE id=(SELECT min(id) FROM document)")
    scratch.execute("UPDATE clause_type SET label_zh=NULL, label_zh_source=NULL WHERE id=(SELECT min(id) FROM clause_type)")
    _, blocked = gates.run_all(scratch, None)
    names = {b['name'] for b in blocked}
    for want in ('中文字間空白', '私用區', '全文索引與原文一致', '每份文件都有契約類型', '每個類型都有中文名'):
        assert any(want in n for n in names), (want, names)


EXAMPLE = {'關鍵字': '審閱期間', '類型關鍵字': '郵輪', '規則編號': 'DA-001', '法規名稱': '消費者保護法', '條號': '17', '條款類型': 'Governing Law',
           '函釋關鍵字': '信用卡', '假設關鍵字': 'Survival'}


def test_REQ20_瀏覽頁每個預存查詢都查得到資料(kb):
    """viewer/metadata.json 的每個查詢，用範例參數對正式庫／狀態庫實際執行，都要有結果（schema 改了會在這裡抓到）。"""
    meta = json.loads((ROOT / 'viewer' / 'metadata.json').read_text(encoding='utf-8'))
    st = _conn(f'file:{STATE}?mode=ro', uri=True)
    empty = []
    for db, conn in (('kb', kb), ('state', st)):
        for name, q in meta['databases'][db].get('queries', {}).items():
            params = {p: EXAMPLE[p] for p in re.findall(r':(\w+)', q['sql'])}
            if not conn.execute(q['sql'], params).fetchall() and name != '依據原文變動':
                empty.append(name)
    st.close()
    assert not empty, empty


# ── 2026-12-23 新增來源：ContractNLI、ACORD、MAUD、金管會函釋、LEDGAR、依據效力 ──
def test_REQ02_新來源筆數與上游一致(kb):
    """筆數以實際下載內容為準（2026-12-23 實測）；上游一次性資料集不會變，變了就是載入出錯。"""
    exact = {'nli_hypothesis': 17, 'nli_document': 607, 'nli_label': 607 * 17, 'nli_span': 48058, 'nli_evidence': 11973,
             'acord_query': 114, 'acord_clause': 3931, 'acord_pair': 126659,
             'maud_question': 144, 'maud_text': 8226, 'maud_example': 39231,
             'ledgar_label': 100, 'ledgar_provision': 80000}
    got = {t: q1(kb, f'SELECT count(*) FROM {t}') for t in exact}
    assert got == exact
    # MAUD 官方 README：main 20,623、abridged 14,928、rare answers 3,680
    assert dict(kb.execute('SELECT data_type, count(*) FROM maud_example GROUP BY 1')) == {'main': 20623, 'abridged': 14928, 'rare_answers': 3680}
    # 函釋會隨上游增加：銀行局 1,428 則（上游 1,429 列含 1 列完全重複）、廢止註記 210；RSS 至少 20 則
    assert q1(kb, "SELECT count(*) FROM ruling WHERE source_id='fscbank'") >= 1428
    assert q1(kb, "SELECT count(*) FROM ruling WHERE source_id='fscbank' AND repeal_source='upstream_note'") >= 210
    if q1(kb, "SELECT count(*) FROM source_snapshot WHERE source_id='fsc'"):     # 金管會網站可能擋雲端（ADR-13），有快照才檢查
        assert q1(kb, "SELECT count(*) FROM ruling WHERE source_id='fsc'") >= 20


def test_REQ22_授權狀態與出處(kb):
    st = {r[0]: r[1:] for r in kb.execute('SELECT id, license, license_status, use_scope, attribution FROM source')}
    for sid in ('contractnli', 'acord', 'maud'):
        assert st[sid][0] == 'CC-BY-4.0' and st[sid][1:3] == ('confirmed', 'review'), sid
    for sid in ('fsc', 'fscbank'):
        assert '政府資料開放授權' in st[sid][0] and '政府資料開放授權條款－第1版' in st[sid][3], sid
    assert st['ledgar'][1:3] == ('unconfirmed', 'training_eval_only') and '待確認' in st['ledgar'][0]
    assert all(v[3] for v in st.values())
    row = kb.execute("SELECT 授權狀態, 用途 FROM \"01_資料來源\" WHERE 來源='ledgar'").fetchone()
    assert row == ('待確認', '僅供訓練評測，不當審閱依據')


def test_REQ05_ContractNLI證據逐字對得上原文(kb):
    # 證據位置對原文（text_raw）；抽一個已知假設檢查證據文字真的在談該主題
    bad = q1(kb, """SELECT count(*) FROM nli_span p JOIN document_text t ON t.document_id=p.document_id
                    WHERE p.char_end > length(t.text_raw) OR length(substr(t.text_raw, p.char_start+1, p.char_end-p.char_start)) <> p.char_end-p.char_start""")
    assert bad == 0
    ev = [r[0] for r in kb.execute("""SELECT group_concat(substr(t.text_raw, p.char_start+1, p.char_end-p.char_start), ' ') FROM nli_evidence e
             JOIN nli_label l ON l.document_id=e.document_id AND l.hypothesis_id=e.hypothesis_id
             JOIN nli_span p ON p.document_id=e.document_id AND p.idx=e.span_idx JOIN document_text t ON t.document_id=e.document_id
             WHERE e.hypothesis_id='nda-11' AND l.choice='Entailment' GROUP BY e.document_id""")]
    assert len(ev) > 50 and sum('revers' in x.lower() for x in ev) / len(ev) > 0.85   # 每份的證據合起來談的是「還原工程」（少數用改寫說法，2026-12-23 實測 72/80）


def test_REQ09_新表拒絕不合法資料(scratch):
    bad = [
        "UPDATE acord_pair SET score=5 WHERE rowid=1",
        "UPDATE nli_label SET choice='Maybe' WHERE rowid=1",
        "UPDATE maud_example SET contract_name='contract_1' WHERE data_type='rare_answers' AND rowid=(SELECT min(rowid) FROM maud_example WHERE data_type='rare_answers')",
        "UPDATE maud_example SET answer='不存在的答案' WHERE rowid=1",
        "INSERT INTO source (id,publisher,title,homepage_url,license,redistributable,update_frequency,license_status,use_scope) VALUES ('x','p','t','https://x','?',1,'n','unconfirmed','review')",
        "INSERT INTO rule_basis (rule_id,role,law_article_id,ruling_id,quote,quote_sha256) VALUES ((SELECT id FROM rule LIMIT 1),'governing_law','TW:民法:1',(SELECT id FROM ruling LIMIT 1),'x','" + 'a' * 64 + "')",
        "UPDATE ruling SET repealed=1 WHERE repealed=0 AND rowid=(SELECT min(rowid) FROM ruling WHERE repealed=0)",
        "UPDATE ruling SET issued_on='115/12/21' WHERE rowid=1",
        "INSERT INTO nli_evidence VALUES ((SELECT document_id FROM nli_document LIMIT 1), 'nda-1', 999999)",
        "UPDATE ledgar_provision SET label_id=100 WHERE rowid=1",
    ]
    for sql in bad:
        with pytest.raises(sqlite3.IntegrityError):
            scratch.execute(sql)
            fk = scratch.execute('PRAGMA foreign_key_check').fetchall()
            if fk:
                raise sqlite3.IntegrityError(f'foreign key: {fk[:1]}')


def test_REQ23_依據效力旗標(scratch):
    """法規廢止 → 已廢止；條文刪除 → 已刪除；函釋廢止 → 已廢止。官方規則的適用法律依據失效 → 關卡擋下。"""
    from pipeline import gates
    assert q1(scratch, "SELECT count(*) FROM basis_status WHERE status<>'current'") == 0      # 現行庫全部現行（關卡保證）
    bid, aid = scratch.execute("""SELECT b.id, b.law_article_id FROM rule_basis b JOIN rule r ON r.id=b.rule_id
                                  WHERE r.origin='official' AND b.law_article_id IS NOT NULL LIMIT 1""").fetchone()
    scratch.execute("UPDATE law SET abandoned=1 WHERE id=(SELECT law_id FROM law_article WHERE id=?)", (aid,))
    assert scratch.execute('SELECT status, reason FROM basis_status WHERE rule_basis_id=?', (bid,)).fetchone() == ('repealed', '法規已廢止')
    names = {b['name'] for b in gates.run_all(scratch, None)[1]}
    assert any('適用法律依據必須現行' in n for n in names)
    scratch.execute("UPDATE law SET abandoned=0 WHERE id=(SELECT law_id FROM law_article WHERE id=?)", (aid,))
    scratch.execute("UPDATE law_article SET is_deleted=1 WHERE id=?", (aid,))
    assert scratch.execute('SELECT status FROM basis_status WHERE rule_basis_id=?', (bid,)).fetchone()[0] == 'deleted'
    scratch.execute("UPDATE law_article SET is_deleted=0 WHERE id=?", (aid,))
    # 草稿規則引用已廢止函釋：只提示、⑧ 檢視標出，不擋發布
    rid, txt = scratch.execute("SELECT id, text_clean FROM ruling WHERE repealed=1 AND length(text_clean) > 20 LIMIT 1").fetchone()
    draft = q1(scratch, "SELECT id FROM rule WHERE status='draft' LIMIT 1")
    q = txt[:20]
    scratch.execute('INSERT INTO rule_basis (rule_id,role,ruling_id,quote,quote_sha256) VALUES (?,?,?,?,?)',
                    (draft, 'reference', rid, q, hashlib.sha256(q.encode()).hexdigest()))
    rows, blocked = gates.run_all(scratch, None)
    assert not blocked, [b['name'] for b in blocked]
    warn = [r for r in rows if r['name'].startswith('草稿規則引用已失效')][0]
    assert warn['value'] == 1
    flag = scratch.execute('SELECT 效力旗標, 失效依據 FROM "08_依據效力" WHERE 規則編號=?', (draft,)).fetchone()
    assert flag[0].startswith('⚠️') and rid in flag[1]


def test_REQ18_新來源關卡真的會擋髒資料(scratch):
    from pipeline import gates
    d = q1(scratch, 'SELECT document_id FROM nli_document LIMIT 1')
    scratch.execute("DELETE FROM nli_evidence WHERE document_id=? AND hypothesis_id='nda-1'", (d,))
    scratch.execute("DELETE FROM nli_label WHERE document_id=? AND hypothesis_id='nda-1'", (d,))              # 少一個假設
    dn, hn = scratch.execute("SELECT document_id, hypothesis_id FROM nli_label WHERE choice='NotMentioned' LIMIT 1").fetchone()
    scratch.execute('INSERT INTO nli_evidence VALUES (?,?,0)', (dn, hn))                                         # 未提及卻有證據
    scratch.execute("UPDATE acord_pair SET split='train' WHERE rowid=(SELECT min(p.rowid) FROM acord_pair p JOIN acord_query q ON q.id=p.query_id WHERE q.split='test')")
    scratch.execute("UPDATE maud_text SET text=text||' ' WHERE rowid=1")                                        # 原文被改、代碼沒變
    scratch.execute("UPDATE source SET license_status='confirmed' WHERE id='ledgar'")
    scratch.execute("UPDATE ruling SET text_clean=text_clean||'<br>&nbsp;' WHERE rowid=1")                       # HTML 殘留
    scratch.execute("UPDATE ruling SET repeal_note_raw='廢' WHERE repealed=0 AND rowid=(SELECT min(rowid) FROM ruling WHERE repealed=0)")
    # 授權待確認的來源被拿來當依據
    rid, txt = scratch.execute("SELECT id, text_clean FROM ruling WHERE source_id='fscbank' AND repealed=0 AND length(text_clean)>20 LIMIT 1").fetchone()
    scratch.execute('INSERT INTO rule_basis (rule_id,role,ruling_id,quote,quote_sha256) VALUES ((SELECT id FROM rule WHERE status=\'draft\' LIMIT 1),\'reference\',?,?,?)',
                    (rid, txt[:10], hashlib.sha256(txt[:10].encode()).hexdigest()))
    scratch.execute("UPDATE source SET license_status='unconfirmed', use_scope='training_eval_only' WHERE id='fscbank'")
    _, blocked = gates.run_all(scratch, None)
    names = {b['name'] for b in blocked}
    for want in ('個假設都有判定', '未提及不得有證據', '資料分割與查詢一致', 'MAUD 原文代碼', 'LEDGAR 標示授權待確認',
                 'HTML', '上游有廢止註記', '不得當規則依據'):
        assert any(want in n for n in names), (want, names)


def test_REQ18_ACORD與MAUD內容合理(kb):
    # ACORD：0–4 分；每個查詢都有 4 星以上條款；查詢的資料分割三種都有
    assert dict(kb.execute('SELECT split, count(*) FROM acord_query GROUP BY 1')) == {'train': 51, 'valid': 6, 'test': 57}
    # MAUD：同一題同一答案只有一個標籤（schema 主鍵保證），多選題子題標籤只有 0/1
    assert q1(kb, "SELECT count(*) FROM maud_answer a JOIN maud_question q ON q.id=a.question_id WHERE q.subquestion IS NOT NULL AND a.label NOT IN (0,1)") == 0
    assert q1(kb, "SELECT count(DISTINCT question) FROM maud_question") == 92


def test_REQ16_依據失效會被偵測(scratch):
    """法規被廢止（文字沒變）也要出變動事件，並列出受影響規則；文字指紋不受影響（不誤報為 changed）。"""
    from pipeline import state
    st = sqlite3.connect(':memory:')
    st.executescript((ROOT / 'schema' / 'state.sql').read_text(encoding='utf-8'))
    state.record_publish(st, state.start_run(st, 't'), 'v1', state.current_fingerprints(scratch), [], [])
    scratch.execute("UPDATE law SET abandoned=1 WHERE id='TW:民法'")
    changes, _ = state.diff_against_previous(st, scratch, 'v1')
    assert changes and {c[0] for c in changes} == {'added'} and {c[1] for c in changes} == {'basis_status'}
    hit = [c for c in changes if c[2] == 'law_article:TW:民法:103']
    expect = {r for (r,) in scratch.execute("SELECT DISTINCT rule_id FROM rule_basis WHERE law_article_id='TW:民法:103'")}
    assert hit and set(hit[0][5]) == expect
