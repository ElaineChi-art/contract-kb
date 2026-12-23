"""MAUD v1（Merger Agreement Understanding Dataset）：152 份併購協議的 92 個交易要點問答。Hugging Face，CC BY 4.0。

只抓三個 CSV（每列已含交易要點原文）與官方 README PDF；152 份合約全文（約 52MB）問答用不到，不抓（ADR-12）。
"""
from __future__ import annotations

import csv

from . import _hf

SOURCE_ID = 'maud'
LICENSE = 'CC-BY-4.0'
REPO = 'theatticusproject/maud'
HOME = f'https://huggingface.co/datasets/{REPO}'
FILES = {'MAUD_train.csv': 'MAUD_v1/MAUD_train.csv', 'MAUD_dev.csv': 'MAUD_v1/MAUD_dev.csv',
         'MAUD_test.csv': 'MAUD_v1/MAUD_test.csv', 'MAUD_README.pdf': 'MAUD v1 README (1).pdf'}
COLUMNS = ['data_type', 'contract_name', 'text', 'answer', 'label', 'question', 'subquestion', 'text_type', 'id', 'category']
API_CALLS = 0


def count_rows(p) -> int:
    csv.field_size_limit(1 << 30)
    with open(p, encoding='utf-8', newline='') as f:
        r = csv.reader(f)
        head = next(r)
        if head != COLUMNS:
            raise ValueError(f'欄位變了：{head}')
        return sum(1 for _ in r)


def fetch(web, snap, log=print) -> dict:
    data, rev = _hf.info(web, snap, REPO, want_license='cc-by-4.0')
    have = _hf.siblings(data)
    for name, path in FILES.items():
        if rev and path not in have:
            snap.fail(name, None, f'revision {rev[:10]} 裡沒有 {path}')
    if snap.failures:
        return {'upstream_version': {'type': 'hf-revision', 'id': rev}}
    rows = {}
    for name, path in FILES.items():
        pdf = name.endswith('.pdf')
        d = _hf.download(web, snap, REPO, rev, path, name, expect='binary' if pdf else 'text',
                         min_bytes=10_000 if pdf else 1_000_000)
        if d and not pdf:
            try:
                rows[name] = snap.files[name]['records'] = count_rows(d.path)
            except Exception as e:  # noqa: BLE001
                snap.fail(name, d.url, f'CSV 檢查失敗：{e}')
    return {'upstream_version': {'type': 'hf-revision', 'id': rev, 'lastModified': data.get('lastModified')},
            'counts': {'examples': sum(rows.values()) or None}}
