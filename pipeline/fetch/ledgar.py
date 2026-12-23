"""LEDGAR（LexGLUE 的 ledgar 設定）：8 萬段 SEC 合約條款 × 100 個主題標籤。Hugging Face coastalcph/lex_glue。

授權：資料集卡片 YAML 寫 cc-by-4.0，但卡片「Licensing Information」一節寫「More Information Needed」，
LEDGAR 原始資料（Tuggener et al. 2020）本身的授權卡片沒有寫明 → 本庫標「待確認、僅供訓練評測」，不當審閱依據（ADR-15）。
"""
from __future__ import annotations

from . import _hf

SOURCE_ID = 'ledgar'
LICENSE = '待確認（HF 卡片 YAML 標 cc-by-4.0，但 Licensing Information 未填；LEDGAR 原始授權未寫明）'
REPO = 'coastalcph/lex_glue'
HOME = f'https://huggingface.co/datasets/{REPO}'
FILES = {f'ledgar_{s}.parquet': f'ledgar/{s}-00000-of-00001.parquet' for s in ('train', 'validation', 'test')}
API_CALLS = 0


def fetch(web, snap, log=print) -> dict:
    data, rev = _hf.info(web, snap, REPO, want_license=None)     # 授權本來就待確認：不擋，但記下卡片寫什麼
    have = _hf.siblings(data)
    for name, path in FILES.items():
        if rev and path not in have:
            snap.fail(name, None, f'revision {rev[:10]} 裡沒有 {path}')
    if snap.failures:
        return {'upstream_version': {'type': 'hf-revision', 'id': rev}}
    for name, path in FILES.items():
        d = _hf.download(web, snap, REPO, rev, path, name, expect='binary', min_bytes=100_000)
        if d and open(d.path, 'rb').read(4) != b'PAR1':
            snap.fail(name, d.url, '不是 parquet 檔（檔頭不是 PAR1）')
    rd = _hf.download(web, snap, REPO, rev, 'README.md', 'README.md', expect='text', min_bytes=1000)
    note = None
    if rd:
        t = rd.path.read_text(encoding='utf-8', errors='replace')
        sec = t.split('### Licensing Information', 1)[-1][:300] if '### Licensing Information' in t else ''
        note = 'More Information Needed' if 'More Information Needed' in sec else sec.strip()[:200]
    return {'upstream_version': {'type': 'hf-revision', 'id': rev, 'lastModified': data.get('lastModified')},
            'extra': {'license_status': 'unconfirmed', 'card_license_yaml': (data.get('cardData') or {}).get('license'),
                      'card_licensing_information': note}}
