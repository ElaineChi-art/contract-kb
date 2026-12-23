"""ContractNLI（Stanford NLP／Hitachi America）：607 份保密契約（NDA）× 17 個假設，蘊含／矛盾／未提及＋證據段落。CC BY 4.0。

官方只提供一個 zip（GitHub Pages），沒有版本號 → 上游版本記 HTTP ETag＋Last-Modified，並存 zip 的 sha256。
授權以 zip 內 LICENSE（CC BY 4.0 全文）與 TERMS 為準；不是 CC BY 4.0 就整批失敗。
"""
from __future__ import annotations

import json
import zipfile

SOURCE_ID = 'contractnli'
LICENSE = 'CC-BY-4.0'
HOME = 'https://stanfordnlp.github.io/contract-nli/'
ZIP_URL = 'https://stanfordnlp.github.io/contract-nli/resources/contract-nli.zip'
SPLITS = ('train', 'dev', 'test')
API_CALLS = 0


def inspect(p) -> dict:
    """檢查 zip：三個 split JSON、LICENSE 是 CC BY 4.0；回傳各 split 文件數與假設數。任何不符丟 ValueError。"""
    out = {}
    with zipfile.ZipFile(p) as z:
        names = set(z.namelist())
        for f in ('contract-nli/LICENSE', 'contract-nli/TERMS', *(f'contract-nli/{s}.json' for s in SPLITS)):
            if f not in names:
                raise ValueError(f'zip 裡沒有 {f}')
        lic = z.read('contract-nli/LICENSE').decode('utf-8', errors='replace')
        if 'Attribution 4.0 International' not in lic:
            raise ValueError('LICENSE 不是 Creative Commons Attribution 4.0 International，請人工確認')
        labels = None
        for s in SPLITS:
            d = json.loads(z.read(f'contract-nli/{s}.json'))
            if not d.get('documents'):
                raise ValueError(f'{s}.json 沒有 documents')
            out[s] = len(d['documents'])
            if labels is None:
                labels = sorted(d['labels'])
            elif labels != sorted(d['labels']):
                raise ValueError(f'{s}.json 的假設清單和 train 不同')
        out['hypotheses'] = len(labels)
        out['raw_files_in_zip'] = sum(1 for n in names if '/raw/' in n and not n.endswith('/'))
    return out


def fetch(web, snap, log=print) -> dict:
    r = snap.download(web, 'contract-nli.zip', ZIP_URL, expect='zip', min_bytes=1_000_000)
    counts = {}
    if r:
        try:
            counts = inspect(r.path)
        except Exception as e:  # noqa: BLE001  內容不合格一律算失敗
            snap.fail('contract-nli.zip', ZIP_URL, f'zip 內容檢查失敗：{e}')
        snap.files['contract-nli.zip']['inner_counts'] = counts
    return {'upstream_version': {'type': 'http-etag', 'etag': r.header('etag') if r else None,
                                 'last_modified': r.header('last-modified') if r else None},
            'counts': {'documents': sum(counts.get(s, 0) for s in SPLITS) or None}}
