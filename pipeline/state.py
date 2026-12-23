"""狀態庫：跨版本、只能新增（REQ-15/16/17）。正式庫每次重建，狀態庫永遠保留。"""
import json, sqlite3, datetime, hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / 'data' / 'state' / 'state.sqlite'


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def connect(path=STATE):
    path.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(path)
    c.execute('PRAGMA foreign_keys=ON')
    c.executescript((ROOT / 'schema' / 'state.sql').read_text(encoding='utf-8'))
    return c


def start_run(st, git_commit):
    cur = st.execute("INSERT INTO build_run (started_at,status,git_commit) VALUES (?, 'running', ?)", (now(), git_commit))
    st.commit()
    return cur.lastrowid


def finish_run(st, run_id, status, kb_version=None, gates=None, error=None):
    st.execute('UPDATE build_run SET finished_at=?, status=?, kb_version=?, gates=?, error=? WHERE id=?',
               (now(), status, kb_version, json.dumps(gates, ensure_ascii=False) if gates is not None else None, error, run_id))
    st.commit()


def last_published(st):
    r = st.execute("SELECT kb_version FROM build_run WHERE status='published' ORDER BY id DESC LIMIT 1").fetchone()
    return r[0] if r else None


def h(s):
    return hashlib.sha256(s.encode('utf-8')).hexdigest()


def section_keys(kb, only_cited=True):
    """段落穩定鍵：文件＋條號路徑（例 ey:abc#part2>item3）。公告本身條號重複時依出現順序加 ~2、~3，保證唯一。"""
    rows = kb.execute('''SELECT k.section_id, k.document_id || '#' || k.stable_key, s.text FROM section_key k JOIN section s ON s.id=k.section_id
                         ORDER BY k.document_id, s.idx''').fetchall()
    seen, out = {}, {}
    for sid, key, text in rows:
        seen[key] = seen.get(key, 0) + 1
        out[sid] = (key if seen[key] == 1 else f'{key}~{seen[key]}', text)
    if only_cited:
        cited = {r[0] for r in kb.execute('SELECT DISTINCT section_id FROM rule_basis WHERE section_id IS NOT NULL')}
        out = {k: v for k, v in out.items() if k in cited}
    return out


def current_fingerprints(kb):
    """新庫中「被規則引用」的依據原文指紋。段落用穩定鍵（文件＋條號路徑），不用會變動的整數 id。"""
    fp = {}
    for (aid, text) in kb.execute('SELECT DISTINCT a.id, a.text FROM rule_basis b JOIN law_article a ON a.id=b.law_article_id'):
        fp[('law_article', aid)] = h(text)
    for key, text in section_keys(kb).values():
        fp[('section_key', key)] = h(text)
    for (rid, text) in kb.execute('SELECT DISTINCT g.id, g.text_clean FROM rule_basis b JOIN ruling g ON g.id=b.ruling_id'):
        fp[('ruling', rid)] = h(text)
    # 依據效力：只記「已失效」的依據（現行的不記，避免第一次加入時全部誤報）；現行→失效會出現 added 事件，受影響規則要重新確認
    for ref, status in kb.execute('''SELECT DISTINCT coalesce('law_article:' || b.law_article_id, 'ruling:' || b.ruling_id), bs.status
                                     FROM basis_status bs JOIN rule_basis b ON b.id=bs.rule_basis_id WHERE bs.status<>'current' '''):
        fp[('basis_status', ref)] = h(status)
    return fp


def affected(kb, ref_kind, ref_id, _keys=None):
    if ref_kind == 'law_article':
        return sorted(r[0] for r in kb.execute('SELECT DISTINCT rule_id FROM rule_basis WHERE law_article_id=?', (ref_id,)))
    if ref_kind == 'ruling':
        return sorted(r[0] for r in kb.execute('SELECT DISTINCT rule_id FROM rule_basis WHERE ruling_id=?', (ref_id,)))
    if ref_kind == 'basis_status':
        kind, _, rid = ref_id.partition(':')
        return affected(kb, kind, rid)
    keys = _keys if _keys is not None else section_keys(kb)
    sids = [sid for sid, (k, _) in keys.items() if k == ref_id]
    return sorted({r[0] for sid in sids for r in kb.execute('SELECT rule_id FROM rule_basis WHERE section_id=?', (sid,))})


def diff_against_previous(st, kb, prev_version):
    """回傳 (changes, current_fp)。changes: [(kind, ref_kind, ref_id, old, new, rules)]。prev 為 None（第一次）時沒有變動。"""
    cur = current_fingerprints(kb)
    if not prev_version:
        return [], cur
    old = {(k, i): s for k, i, s in st.execute('SELECT ref_kind, ref_id, sha256 FROM basis_fingerprint WHERE kb_version=?', (prev_version,))}
    out, keys = [], section_keys(kb)
    for key in sorted(set(old) | set(cur)):
        o, n = old.get(key), cur.get(key)
        if o == n:
            continue
        kind = 'changed' if o and n else ('added' if n else 'removed')
        rules = affected(kb, *key, _keys=keys) if n else []
        out.append((kind, key[0], key[1], o, n, rules))
    return out, cur


def record_publish(st, run_id, kb_version, fp, changes, rule_rows, commit=True):
    st.executemany('INSERT INTO basis_fingerprint VALUES (?,?,?,?)', [(kb_version, k, i, s) for (k, i), s in fp.items()])
    st.executemany('INSERT INTO change_event (build_run_id,kind,ref_kind,ref_id,old_sha256,new_sha256,affected_rules) VALUES (?,?,?,?,?,?,?)',
                   [(run_id, kind, rk, ri, o, n, json.dumps(rules)) for kind, rk, ri, o, n, rules in changes])
    for rid, content in rule_rows:
        js = json.dumps(content, ensure_ascii=False, sort_keys=True)
        sha = h(js)
        last = st.execute('SELECT content_sha FROM rule_history WHERE rule_id=? ORDER BY rowid DESC LIMIT 1', (rid,)).fetchone()
        if not last or last[0] != sha:
            st.execute('INSERT INTO rule_history VALUES (?,?,?,?)', (rid, kb_version, sha, js))
    if commit:
        st.commit()
