"""MAUD v1：三個 CSV → maud_question（題目）、maud_answer（答案↔標籤，一題內一對一）、maud_text（原文去重）、maud_example（每列一筆）。
上游 '<NONE>'（單選題沒有子題）存 NULL；'<RARE_ANSWERS>'（律師改寫的反事實文字）的合約代號存 NULL。"""
import csv
from .common import snapshot, sha

SPLITS = (('train', 'MAUD_train.csv'), ('dev', 'MAUD_dev.csv'), ('test', 'MAUD_test.csv'))


def run(kb):
    s = snapshot(kb, 'maud')
    csv.field_size_limit(1 << 30)
    qs, ans, texts, ex = {}, {}, {}, []
    for split, fn in SPLITS:
        with open(s.path(fn), encoding='utf-8', newline='') as f:
            for i, r in enumerate(csv.DictReader(f), start=1):
                qid = r['id']
                sub = None if r['subquestion'] == '<NONE>' else r['subquestion']
                q = (r['question'], sub, r['category'], r['text_type'])
                if qs.setdefault(qid, q) != q:
                    raise ValueError(f'MAUD 題號 {qid} 對到兩種題目：{qs[qid]} / {q}')
                lab = int(r['label'])
                if ans.setdefault((qid, r['answer']), lab) != lab:
                    raise ValueError(f'MAUD 題 {qid} 答案「{r["answer"]}」有兩個標籤')
                h = sha(r['text'])
                texts[h] = r['text']
                cn = None if r['contract_name'] == '<RARE_ANSWERS>' else r['contract_name']
                ex.append((f'{split}:{i}', split, i, r['data_type'], cn, qid, r['answer'], h))
    kb.executemany('INSERT INTO maud_question VALUES (?,?,?,?,?)', [(k, *v) for k, v in sorted(qs.items())])
    kb.executemany('INSERT INTO maud_answer VALUES (?,?,?)', [(q, a, l) for (q, a), l in sorted(ans.items())])
    kb.executemany('INSERT INTO maud_text VALUES (?,?)', sorted(texts.items()))
    kb.executemany('INSERT INTO maud_example VALUES (?,?,?,?,?,?,?,?)', ex)
    return {'questions': len(qs), 'answers': len(ans), 'texts': len(texts), 'examples': len(ex)}
