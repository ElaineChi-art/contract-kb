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
    assert q1(kb, "SELECT count(*) FROM source s WHERE NOT EXISTS (SELECT 1 FROM source_snapshot n WHERE n.source_id=s.id)") == 0


def test_REQ02_匯入來源全部進正式庫且數量齊全(kb):
    # 使用者要求「所有匯入的來源都要建成系統資料庫」：數量以上游為準，少一份就失敗
    want = {('ey', 'template'): 96, ('ey', 'mandatory_items'): 88, ('cuad', 'real_contract'): 510, ('commonpaper', 'template'): 12}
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
    assert q1(kb, "SELECT count(*) FROM source_snapshot WHERE source_id IN ('cuad','moj') AND upstream_version IS NULL") == 0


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
    assert q1(kb, "SELECT count(*) FROM document WHERE source_id NOT IN ('sali','cuad','ey','moj','commonpaper','curation')") == 0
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


EXAMPLE = {'關鍵字': '審閱期間', '類型關鍵字': '郵輪', '規則編號': 'DA-001', '法規名稱': '消費者保護法', '條號': '17', '條款類型': 'Governing Law'}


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
