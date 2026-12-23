"""ContractNLI：607 份 NDA 進 document／document_text（kind=real_contract，類型＝SALI 保密契約），
17 個假設 → nli_hypothesis；上游切好的段落 → nli_span（位置對 text_raw）；判定 → nli_label；證據 → nli_evidence。
text_clean 用與 CUAD 相同的英文清理規則 R11（去頁碼／EDGAR 頁尾／多重空行）；證據位置一律對原文。"""
import json, zipfile
from .common import snapshot, sha
from pipeline.clean.en import clean_cuad

SPLITS = ('train', 'dev', 'test')


def run(kb):
    s = snapshot(kb, 'contractnli')
    nda = kb.execute("SELECT id FROM contract_type WHERE source_id='sali' AND label_en='Nondisclosure Agreement'").fetchone()
    if not nda:
        raise ValueError('SALI 找不到 Nondisclosure Agreement 類型')
    fid = s.file_id('contract-nli.zip')
    z = zipfile.ZipFile(s.path('contract-nli.zip'))
    labels = None
    n = {'documents': 0, 'spans': 0, 'labels': 0, 'evidence': 0}
    for split in SPLITS:
        d = json.loads(z.read(f'contract-nli/{split}.json'))
        if labels is None:
            labels = d['labels']
            kb.executemany('INSERT INTO nli_hypothesis VALUES (?,?,?)',
                           [(k, v['short_description'], v['hypothesis']) for k, v in sorted(labels.items())])
        elif sorted(d['labels']) != sorted(labels):
            raise ValueError(f'{split} 的假設清單和 train 不同')
        for x in d['documents']:
            did = f"cnli:{x['id']}"
            text = x['text']
            cl = clean_cuad(text)
            kb.execute('''INSERT INTO document (id,source_id,raw_file_id,kind,contract_type_id,title,jurisdiction,url,published_on,published_on_raw,
                          extract_status,excluded_reason) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)''',
                       (did, 'contractnli', fid, 'real_contract', nda[0], x['file_name'], None, x.get('url') or None, None, None, 'ok', None))
            kb.execute('INSERT INTO document_text VALUES (?,?,?,?,?,?)', (did, text, cl.text, sha(text), 'contractnli-json', 'contract-nli.zip'))
            kb.executemany('INSERT INTO clean_hit VALUES (?,?,?)', [(did, k, v) for k, v in sorted(cl.hits.items())])
            kb.execute('INSERT INTO nli_document VALUES (?,?,?,?,?)', (did, x['id'], split, x['document_type'], x['file_name']))
            kb.executemany('INSERT INTO nli_span VALUES (?,?,?,?)', [(did, i, a, b) for i, (a, b) in enumerate(x['spans'])])
            sets = x['annotation_sets']
            if len(sets) != 1:
                raise ValueError(f'{did} 有 {len(sets)} 組標註（預期 1）')
            for hid, a in sorted(sets[0]['annotations'].items()):
                kb.execute('INSERT INTO nli_label VALUES (?,?,?)', (did, hid, a['choice']))
                kb.executemany('INSERT INTO nli_evidence VALUES (?,?,?)', [(did, hid, i) for i in a['spans']])
                n['evidence'] += len(a['spans'])
            n['documents'] += 1
            n['spans'] += len(x['spans'])
            n['labels'] += len(sets[0]['annotations'])
    n['hypotheses'] = len(labels)
    return n
