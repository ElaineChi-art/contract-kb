"""CUAD v1（Atticus Project 契約條款標註資料集），Hugging Face，CC BY 4.0。"""
from __future__ import annotations

import json
import re
from pathlib import Path

from ._common import legacy_meta

SOURCE_ID = 'cuad'
LICENSE = 'CC-BY-4.0'
HOME = 'https://huggingface.co/datasets/theatticusproject/cuad'
API = 'https://huggingface.co/api/datasets/theatticusproject/cuad'
PATH = 'CUAD_v1/CUAD_v1.json'
API_CALLS = 0


def resolve_url(rev: str) -> str:
    return f'{HOME}/resolve/{rev}/{PATH}'


def fetch(web, snap, log=print) -> dict:
    r = web.get(API, expect='json', min_bytes=200)
    snap.add_response('hf_tree.json', r)
    info = r.json()
    rev = info.get('sha', '')
    if not re.fullmatch(r'[0-9a-f]{40}', rev):
        snap.fail('hf_tree.json', API, f'HF API 沒有合法的 revision sha：{rev!r}')
        return {'upstream_version': {'type': 'hf-revision', 'id': None}}
    if PATH not in {s.get('rfilename') for s in info.get('siblings', [])}:
        snap.fail('CUAD_v1.json', None, f'revision {rev[:10]} 裡沒有 {PATH}')
    lic = (info.get('cardData') or {}).get('license')
    if lic != 'cc-by-4.0':
        snap.fail('hf_tree.json', API, f'資料集卡片授權變成 {lic!r}（預期 cc-by-4.0），請人工確認')
    if snap.failures:
        return {'upstream_version': {'type': 'hf-revision', 'id': rev}}
    d = snap.download(web, 'CUAD_v1.json', resolve_url(rev), expect='json', min_bytes=10_000_000)
    if d:
        hdrs = [d.headers] + d.redirect_headers
        commit = next((h.get('x-repo-commit') for h in hdrs if h.get('x-repo-commit')), None)
        if commit and commit != rev:
            snap.fail('CUAD_v1.json', d.url, f'伺服器回的 X-Repo-Commit {commit} ≠ 鎖定的 {rev}')
        lfs = next((h.get('x-linked-etag', '').strip('"') for h in hdrs if h.get('x-linked-etag')), '')
        if re.fullmatch(r'[0-9a-f]{64}', lfs):
            if lfs != d.sha256:
                snap.fail('CUAD_v1.json', d.url, f'sha256 與 HF 公布的 LFS 指紋 {lfs} 不符')
            else:
                snap.files['CUAD_v1.json']['upstream_sha256_verified'] = True
        data = d.json()
        snap.files['CUAD_v1.json']['records'] = len(data.get('data', []))
        if not data.get('data'):
            snap.fail('CUAD_v1.json', d.url, 'JSON 沒有 data 陣列')
    return {'upstream_version': {'type': 'hf-revision', 'id': rev, 'lastModified': info.get('lastModified')},
            'counts': {'contracts': snap.files.get('CUAD_v1.json', {}).get('records')}}


def legacy(old: Path) -> dict:
    paths = [p for p in (old / 'CUAD_v1.json', old / 'hf_tree.json') if p.exists()]
    meta = legacy_meta(paths)
    rev = json.loads((old / 'hf_tree.json').read_text())['sha'] if (old / 'hf_tree.json').exists() else None
    files = [('CUAD_v1.json', old / 'CUAD_v1.json', resolve_url(rev or 'main'), None),
             ('hf_tree.json', old / 'hf_tree.json', API, None)]
    return meta | {'files': [f for f in files if f[1].exists()],
                   'upstream_version': {'type': 'hf-revision', 'id': rev,
                                        'note': '取自同時下載的 hf_tree.json；CUAD_v1.json 是否確為該版待確認'}}
