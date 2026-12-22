"""行政院消保處開放資料：定型化契約範本（190，96 份）＋應記載及不得記載事項（192，88 份）。
流程（每份）：多個附件逐一抽字 → pick_main 挑本文 → 抽不到字者登記 no_text、對照表登記 superseded_format（都保留紀錄、不產規則）
→ clean_zh 清理（原文 text_raw 不動）→ segment_zh 切段 → 應記載事項標出「一條規則」單位（rule_unit，排除附件項次）。
台灣契約類型：標題去掉「定型化契約範本／應記載及不得記載事項」等字尾後同名＝同一類型，範本與應記載事項掛同一類型。"""
import json, re, unicodedata
from .common import snapshot, sha
from pipeline.extract import extract, pick_main
from pipeline.clean.zh import clean_zh
from pipeline.clean.segment_zh import segment_zh, rule_units
from pipeline.clean.dates import to_iso
from pipeline.curation import mappings as M

ROOT_TYPE = 'tw:消費者定型化契約'
TABLE_NOTE = '原文為多欄表格（事項／內容／說明），抽字後欄位交錯；由此產生的規則名稱與引文需人工對照原檔'


def interleaved(units):
    """多欄表格偵測：兩成以上的規則單位，標題被拆成連續短行（每行 ≤6 字）。"""
    bad = 0
    for x in units:
        ls = [re.sub(r'\s', '', l) for l in x.text.split('\n')[:4]]
        bad += len(ls) >= 3 and all(len(l) <= 6 for l in ls[1:3])
    return bool(units) and bad / len(units) >= 0.2


NO_TEXT = '附件皆為掃描影像或無法抽字（需 OCR 後人工校對），暫不切段、不產生規則'


def tw_name(title):
    t = unicodedata.normalize('NFKC', M.NOTE.sub('', title)).replace('（', '(').replace('）', ')')
    t = M.DROP.sub('', t).strip()
    return M.ALIAS.get(t, t)


def run(kb):
    s = snapshot(kb, 'ey')
    agr = kb.execute("SELECT id FROM contract_type WHERE source_id='sali' AND label_en='Agreements'").fetchone()[0]
    kb.execute('INSERT INTO contract_type (id,source_id,parent_id,label_en,label_zh,label_zh_source,definition) VALUES (?,?,?,?,?,?,?)',
               (ROOT_TYPE, 'curation', agr, 'Taiwan consumer standard-form contract', '消費者定型化契約（台灣）', 'kb-curation',
                '企業經營者為與多數消費者訂立同類契約之用，所提出預先擬定之契約條款（消費者保護法第2條第7款、第9款）'))
    made = set()

    def ensure(nm):
        tid = 'tw:' + nm
        if nm not in made:
            if nm in M.PARENT:
                ensure(M.PARENT[nm])
            par = 'tw:' + M.PARENT[nm] if nm in M.PARENT else ROOT_TYPE
            kb.execute('INSERT INTO contract_type (id,source_id,parent_id,label_en,label_zh,label_zh_source,definition) VALUES (?,?,?,?,?,?,?)',
                       (tid, 'curation', par, 'TW: ' + nm, nm, 'kb-curation', None))
            made.add(nm)
        return tid

    st = {'documents': 0, 'sections': 0, 'rule_units': 0, 'no_text': [], 'superseded_format': [], 'annex_items_skipped': 0}
    for kind, fn in (('template', 'templates.json'), ('mandatory_items', 'mandatory.json')):
        entries = json.load(open(s.path(fn), encoding='utf-8-sig'))
        titles = [e['標題'].strip() for e in entries]
        assert len(set(titles)) == len(titles), f'{fn} 標題重複'
        for e in entries:
            title = e['標題'].strip()
            did = 'ey:' + sha(kind + '|' + title)[:12]
            urls = [u.strip() for u in (e.get('相關檔案') or '').split(',') if u.strip()]
            cands = []
            for u in urls:
                name = 'files/' + u.rsplit('/', 1)[-1] + '.bin'
                assert name in s.files, f'附件未下載：{title} {u}'
                meta = next((f for f in s.manifest['files'] if f['name'] == name), {})
                cands.append((name, extract(s.path(name)), meta.get('original_filename') or ''))
            chosen, why = pick_main(cands, title)
            pub_raw = (e.get('上版日期') or '').strip() or None
            tid = ensure(tw_name(title))
            if chosen is None:
                status, reason, fid = 'no_text', NO_TEXT, (s.file_id(cands[0][0]) if cands else None)
                st['no_text'].append(title)
            else:
                fid = s.file_id(chosen[0])
                status, reason = ('superseded_format', why['excluded_reason']) if why['excluded_reason'] else ('ok', None)
                if reason:
                    st['superseded_format'].append(title)
            kb.execute('''INSERT INTO document (id,source_id,raw_file_id,kind,contract_type_id,title,jurisdiction,url,published_on,published_on_raw,
                          extract_status,excluded_reason) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)''',
                       (did, 'ey', fid, kind, tid, title, 'TW', e.get('來源網址'), to_iso(pub_raw), pub_raw, status, reason))
            st['documents'] += 1
            if chosen is None:
                continue
            ex = chosen[1]
            raw_text = ex.text
            cl = clean_zh(raw_text)
            kb.execute('INSERT INTO document_text VALUES (?,?,?,?,?,?)', (did, raw_text, cl.text, sha(raw_text), ex.extractor, ex.extractor_version))
            kb.executemany('INSERT INTO clean_hit VALUES (?,?,?)', [(did, k, v) for k, v in sorted(cl.hits.items())])
            if status != 'ok':
                continue                       # 對照表：保留全文供人工擷取，不切段
            secs = segment_zh(cl.text, title)
            units = set()
            if kind == 'mandatory_items':
                ru = rule_units(secs)
                units = {x.idx for x in ru if x.section_kind in ('must', 'must_not')}
                if len(units) < len(ru):
                    st.setdefault('rule_units_without_kind', []).append(title)
                if interleaved([x for x in ru if x.idx in units]):
                    kb.execute('UPDATE document SET quality_note=? WHERE id=?', (TABLE_NOTE, did))
                    st.setdefault('table_layout', []).append(title)
            if kind == 'mandatory_items':
                st['annex_items_skipped'] += len(rule_units(secs, include_annex=True)) - len(units)
            rowid = {}
            for x in secs:
                assert cl.text[x.char_start:x.char_end] == x.text, (title, x.idx)
                cur = kb.execute('''INSERT INTO section (document_id,idx,parent_id,level,number_int,number_raw,title,section_kind,char_start,char_end,
                                    text,rule_unit) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)''',
                                 (did, x.idx, rowid.get(x.parent_idx), x.level, x.number_int, x.number_raw or None, x.title or None,
                                  x.section_kind if kind == 'mandatory_items' else None, x.char_start, x.char_end, x.text,
                                  1 if x.idx in units else 0))
                rowid[x.idx] = cur.lastrowid
                st['sections'] += 1
            st['rule_units'] += len(units)
    st['tw_types'] = len(made)
    pairs = kb.execute('''SELECT count(*) FROM (SELECT contract_type_id FROM document WHERE source_id='ey' GROUP BY contract_type_id
                          HAVING count(DISTINCT kind)=2)''').fetchone()[0]
    st['template_mandatory_pairs'] = pairs
    return st
