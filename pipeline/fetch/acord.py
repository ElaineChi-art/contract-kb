"""ACORD（Atticus Clause Retrieval Dataset）：律師撰寫的查詢 × 條款配對，1–5 星評分。Hugging Face，CC BY 4.0。"""
from __future__ import annotations

import zipfile

from . import _hf

SOURCE_ID = 'acord'
LICENSE = 'CC-BY-4.0'
REPO = 'theatticusproject/acord'
HOME = f'https://huggingface.co/datasets/{REPO}'
PATH = 'ACORD Dataset & ReadMe.zip'
INNER = 'ACORD Dataset & ReadMe (external)/'
NEED = ('corpus.jsonl', 'queries.jsonl', 'qrels/train.tsv', 'qrels/valid.tsv', 'qrels/test.tsv')
API_CALLS = 0


def inspect(p) -> dict:
    with zipfile.ZipFile(p) as z:
        names = set(z.namelist())
        miss = [n for n in NEED if INNER + n not in names]
        if miss:
            raise ValueError(f'zip 裡缺 {miss}')
        return {n: sum(1 for line in z.read(INNER + n).splitlines() if line.strip()) for n in NEED}


def fetch(web, snap, log=print) -> dict:
    data, rev = _hf.info(web, snap, REPO, want_license='cc-by-4.0')
    if rev and PATH not in _hf.siblings(data):
        snap.fail('acord.zip', None, f'revision {rev[:10]} 裡沒有 {PATH}')
    if snap.failures:
        return {'upstream_version': {'type': 'hf-revision', 'id': rev}}
    d = _hf.download(web, snap, REPO, rev, PATH, 'acord.zip', expect='zip', min_bytes=1_000_000)
    lines = {}
    if d:
        try:
            lines = inspect(d.path)
        except Exception as e:  # noqa: BLE001
            snap.fail('acord.zip', d.url, f'zip 內容檢查失敗：{e}')
        snap.files['acord.zip']['inner_lines'] = lines
    rd = _hf.download(web, snap, REPO, rev, 'README.md', 'README.md', expect='text', min_bytes=200)
    if rd and 'CC BY 4.0' not in rd.path.read_text(encoding='utf-8', errors='replace'):
        snap.fail('README.md', rd.url, 'README 授權段落不再寫 CC BY 4.0，請人工確認')
    return {'upstream_version': {'type': 'hf-revision', 'id': rev, 'lastModified': data.get('lastModified')},
            'counts': {'queries': lines.get('queries.jsonl'), 'clauses': lines.get('corpus.jsonl')}}
