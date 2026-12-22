"""Common Paper 標準契約（CC BY 4.0）。每個 repo 的主文件（不含 README）＝一份範本。
切段用 parse_commonpaper（條號路徑＋標題）；條款標題只在「完全同名」或 mappings.SYN 明列同義時才標條款類型，其餘不硬套。"""
import re
from .common import snapshot, sha
from pipeline.clean.en import clean_commonpaper, parse_commonpaper
from pipeline.curation import mappings as M


def run(kb):
    s = snapshot(kb, 'commonpaper')
    repos = s.manifest['upstream_version']['repos']
    lab = lambda l: (kb.execute("SELECT id FROM contract_type WHERE source_id='sali' AND label_en=?", (l,)).fetchone() or [None])[0]
    ct = {}
    for repo, spec in sorted(M.CP_TYPE.items()):
        if spec[0] == 'sali':
            ct[repo] = lab(spec[1])
            assert ct[repo], spec
        else:
            _, en, zh, parent = spec
            pid = lab(parent)
            assert pid, parent
            tid = 'kb:' + en.replace(' ', '-')
            kb.execute('INSERT INTO contract_type (id,source_id,parent_id,label_en,label_zh,label_zh_source,definition) VALUES (?,?,?,?,?,?,?)',
                       (tid, 'curation', pid, en, zh, 'kb-curation', f'Common Paper「{en}」標準契約所代表之類型'))
            ct[repo] = tid
    clause = {}
    for cid, en in kb.execute("SELECT id,label_en FROM clause_type WHERE source_id='sali' ORDER BY id"):
        clause.setdefault(re.sub(r'\s+clause$', '', en.lower()).strip(), cid)
    for cid, en in kb.execute("SELECT id,label_en FROM clause_type WHERE source_id='cuad' ORDER BY id"):
        clause.setdefault(en.lower(), cid)
    docs = nsec = hit = 0
    miss = {}
    for name in sorted(s.files):
        if not name.endswith('.md') or name.endswith('__README.md'):
            continue
        repo, fn = name.split('__', 1)
        assert repo in ct, f'Common Paper 新 repo 未對應契約類型：{repo}（請補 mappings.CP_TYPE）'
        md = s.path(name).read_text(encoding='utf-8')
        cl = clean_commonpaper(md)
        did = 'cp:' + name[:-3]
        rv = repos.get(repo, {})
        kb.execute('''INSERT INTO document (id,source_id,raw_file_id,kind,contract_type_id,title,jurisdiction,url,published_on,published_on_raw,
                      extract_status,excluded_reason) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)''',
                   (did, 'commonpaper', s.file_id(name), 'template', ct[repo], f'{repo} / {fn[:-3]}', None, s.url(name),
                    (rv.get('date') or '')[:10] or None, f"git {rv.get('id', '')[:12]} {rv.get('date', '')}".strip(), 'ok', None))
        kb.execute('INSERT INTO document_text VALUES (?,?,?,?,?,?)', (did, md, cl.text, sha(md), 'markdown', 'parse_commonpaper-1'))
        kb.executemany('INSERT INTO clean_hit VALUES (?,?,?)', [(did, k, v) for k, v in sorted(cl.hits.items())])
        secs = parse_commonpaper(md)
        rowid = {}
        for x in secs:
            assert cl.text[x.char_start:x.char_end] == x.text
            if x.char_end <= x.char_start:
                continue
            cid = how = None
            k = (x.title or '').lower()
            if k and k in clause:
                cid, how = clause[k], 'heading-exact'
            elif k in M.SYN:
                cid, how = clause.get(M.SYN[k].lower()), 'heading-synonym'
                how = how if cid else None
            if cid:
                hit += 1
            elif x.title:
                miss[x.title] = miss.get(x.title, 0) + 1
            cur = kb.execute('''INSERT INTO section (document_id,idx,parent_id,level,number_int,number_raw,title,section_kind,char_start,char_end,text,
                                clause_type_id,label_source) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                             (did, x.idx, rowid.get(x.parent_idx), x.level, x.number_int, x.number_raw or None, x.title or None,
                              x.section_kind, x.char_start, x.char_end, x.text, cid, how))
            rowid[x.idx] = cur.lastrowid
            nsec += 1
        docs += 1
    return {'documents': docs, 'sections': nsec, 'heading_labeled': hit, 'heading_unmatched': len(miss),
            'unmatched_top': sorted(miss, key=lambda t: -miss[t])[:15]}
