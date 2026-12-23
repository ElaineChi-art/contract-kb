"""ACORD：queries.jsonl → acord_query；corpus.jsonl → acord_clause；qrels/{train,valid,test}.tsv → acord_pair（0–4 分＝1–5 星）。"""
import csv, io, json, zipfile
from .common import snapshot

INNER = 'ACORD Dataset & ReadMe (external)/'


def _jsonl(z, name):
    return [json.loads(l) for l in z.read(INNER + name).decode('utf-8').splitlines() if l.strip()]


def run(kb):
    s = snapshot(kb, 'acord')
    z = zipfile.ZipFile(s.path('acord.zip'))
    qs = _jsonl(z, 'queries.jsonl')
    kb.executemany('INSERT INTO acord_query VALUES (?,?,?,?,?,?)',
                   [(q['_id'], q['text'], q['metadata']['category'], None, q['metadata']['type'], q['metadata']['split']) for q in qs])
    # 上位查詢另外更新（自我參照外鍵：先全部插入再連）
    kb.executemany('UPDATE acord_query SET parent_query_id=? WHERE id=?',
                   [(q['metadata']['parent_query_id'], q['_id']) for q in qs if q['metadata'].get('parent_query_id')])
    cs = _jsonl(z, 'corpus.jsonl')
    kb.executemany('INSERT INTO acord_clause VALUES (?,?)', [(c['_id'], c['text']) for c in cs])
    pairs = {}
    for split in ('train', 'valid', 'test'):
        r = list(csv.reader(io.StringIO(z.read(INNER + f'qrels/{split}.tsv').decode('utf-8')), delimiter='\t'))
        if r[0] != ['query-id', 'corpus-id', 'score']:
            raise ValueError(f'qrels/{split}.tsv 欄位變了：{r[0]}')
        for qid, cid, score in r[1:]:
            if (qid, cid) in pairs:
                raise ValueError(f'同一配對出現兩次：{qid} / {cid}')
            pairs[(qid, cid)] = (split, int(score))
    kb.executemany('INSERT INTO acord_pair VALUES (?,?,?,?)', [(q, c, sp, sc) for (q, c), (sp, sc) in pairs.items()])
    return {'queries': len(qs), 'clauses': len(cs), 'pairs': len(pairs)}
