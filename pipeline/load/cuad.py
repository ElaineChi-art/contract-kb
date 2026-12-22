"""CUAD v1（510 份美國 SEC 公開合約＋律師標註 41 類條款）。
原文（text_raw）＝CUAD JSON 的 context，律師標註位置對 text_raw；text_clean＝去頁尾／頁碼／多餘空行（R11）。
合約分類資料夾名（Distributor、License…）存成 gold（type_classify 標準答案），對到契約類型由 curation 步驟做。"""
import json, os, collections
from .common import snapshot, sha, clause_zh
from pipeline.clean.en import clean_cuad


def run(kb):
    s = snapshot(kb, 'cuad')
    data = json.load(open(s.path('CUAD_v1.json'), encoding='utf-8'))
    tree = json.load(open(s.path('hf_tree.json'), encoding='utf-8'))
    folder = {os.path.splitext(os.path.basename(x['rfilename']))[0].strip(): os.path.basename(os.path.dirname(x['rfilename']))
              for x in tree['siblings'] if '/full_contract_pdf/' in x['rfilename']}
    fid = s.file_id('CUAD_v1.json')
    cats, czh = [], clause_zh('cuad')
    for qa in data['data'][0]['paragraphs'][0]['qas']:
        cat = qa['id'].split('__', 1)[1]
        cats.append(cat)
        assert czh.get(cat), f'CUAD 條款類型缺中文名：{cat}（請補 data/curation/clause_type_zh_tw.tsv）'
        kb.execute('INSERT INTO clause_type (id,source_id,parent_id,label_en,label_zh,label_zh_source,definition) VALUES (?,?,?,?,?,?,?)',
                   ('cuad:' + cat, 'cuad', None, cat, czh[cat], 'kb-curation', qa['question'].split('Details:', 1)[-1].strip()))
    n_ann = n_dup = 0
    unmapped, seen = [], set()
    for x in data['data']:
        title = x['title'].strip()
        did = 'cuad:' + sha(title)[:16]
        assert did not in seen, f'CUAD 標題指紋重複：{title}'
        seen.add(did)
        ctx = x['paragraphs'][0]['context']
        cl = clean_cuad(ctx)
        kb.execute('''INSERT INTO document (id,source_id,raw_file_id,kind,contract_type_id,title,jurisdiction,url,published_on,published_on_raw,
                      extract_status,excluded_reason) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)''',
                   (did, 'cuad', fid, 'real_contract', None, title, None, None, None, None, 'ok', None))
        kb.execute('INSERT INTO document_text VALUES (?,?,?,?,?,?)', (did, ctx, cl.text, sha(ctx), 'cuad-json', 'CUAD_v1'))
        kb.executemany('INSERT INTO clean_hit VALUES (?,?,?)', [(did, k, v) for k, v in sorted(cl.hits.items())])
        f = folder.get(title)
        if f is None:   # 檔名與標題略有出入（尾端多「-」或多後綴）：唯一一個以標題開頭的檔案才採用
            cand = {v for k, v in folder.items() if k.rstrip('- ').startswith(title.rstrip('- '))}
            f = cand.pop() if len(cand) == 1 else None
        if f is None:
            unmapped.append(title)
            f = 'unmapped'
        kb.execute("INSERT INTO gold (document_id,task,answer) VALUES (?,?,?)", (did, 'type_classify', json.dumps(f, ensure_ascii=False)))
        spans = set()
        for qa in x['paragraphs'][0]['qas']:
            cat = qa['id'].split('__', 1)[1]
            for a in qa['answers']:
                st, t = a['answer_start'], a['text']
                assert ctx[st:st + len(t)] == t, (title, cat)   # 標註必須逐字在原文裡
                k = (cat, st, st + len(t))
                if k in spans:
                    n_dup += 1
                    continue
                spans.add(k)
                kb.execute('INSERT INTO annotation (document_id,clause_type_id,char_start,char_end,text,label_source) VALUES (?,?,?,?,?,?)',
                           (did, 'cuad:' + cat, st, st + len(t), t, 'cuad-lawyer'))
                n_ann += 1
    return {'clause_types': len(cats), 'contracts': len(data['data']), 'annotations': n_ann,
            'duplicate_answers_skipped': n_dup, 'folder_unmapped': unmapped}
