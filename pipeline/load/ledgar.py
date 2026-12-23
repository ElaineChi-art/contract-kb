"""LEDGAR（LexGLUE ledgar）：100 個標籤名取自 parquet 內 Hugging Face 特徵定義；8 萬段條款 → ledgar_provision。
授權待確認：source.license_status='unconfirmed'、use_scope='training_eval_only'（schema CHECK＋品質關卡保證不當審閱依據）。"""
import json
from .common import snapshot

SPLITS = ('train', 'validation', 'test')


def run(kb):
    import pyarrow.parquet as pq
    s = snapshot(kb, 'ledgar')
    names = None
    n = {}
    for split in SPLITS:
        p = s.path(f'ledgar_{split}.parquet')
        meta = json.loads(pq.read_schema(p).metadata[b'huggingface'])
        lab = meta['info']['features']['label']['names']
        if names is None:
            names = lab
            kb.executemany('INSERT INTO ledgar_label VALUES (?,?)', list(enumerate(names)))
        elif lab != names:
            raise ValueError(f'{split} 的標籤清單和 train 不同')
        t = pq.read_table(p, columns=['text', 'label'])
        rows = [(f'{split}:{i}', split, i, int(l), x) for i, (x, l) in enumerate(zip(t.column('text').to_pylist(), t.column('label').to_pylist()))]
        kb.executemany('INSERT INTO ledgar_provision VALUES (?,?,?,?,?)', rows)
        n[split] = len(rows)
    return {'labels': len(names), 'provisions': n}
