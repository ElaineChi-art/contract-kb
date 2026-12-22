"""SALI LMSS（法律服務分類本體），GitHub sali-legal/LMSS，MIT。"""
from __future__ import annotations

from pathlib import Path

from ._common import gh_head_commit, gh_raw, gh_tree, git_blob_sha, legacy_meta

SOURCE_ID = 'sali'
LICENSE = 'MIT'
HOME = 'https://github.com/sali-legal/LMSS'
OWNER, REPO = 'sali-legal', 'LMSS'
# 本機檔名 → (repo 內路徑, 內容類型, 最小 bytes)。LMSS.csv 在 repo 的「Exported Copies/LMSS CSV.csv」。
FILES = {'LMSS.owl': ('LMSS.owl', 'text', 1_000_000),
         'LMSS.csv': ('Exported Copies/LMSS CSV.csv', 'text', 1_000_000),
         'LICENSE': ('LICENSE', 'text', 200)}
API_CALLS = 2


def fetch(web, snap, log=print) -> dict:
    commit = gh_head_commit(web, OWNER, REPO)
    tree, _ = gh_tree(web, OWNER, REPO, commit['id'], recursive=True)
    if tree.get('truncated'):
        snap.fail('*', None, 'GitHub tree 被截斷')
    blobs = {t['path']: t['sha'] for t in tree.get('tree', []) if t.get('type') == 'blob'}
    for name, (path, expect, min_bytes) in FILES.items():
        if path not in blobs:
            snap.fail(name, None, f'commit {commit["id"][:10]} 裡沒有 {path}')
            continue
        r = snap.download(web, name, gh_raw(OWNER, REPO, commit['id'], path), expect=expect, min_bytes=min_bytes,
                          extra={'repo_path': path, 'git_blob_sha': blobs[path]})
        if r and git_blob_sha(r.path) != blobs[path]:
            snap.fail(name, r.url, 'git blob 指紋與 GitHub tree 不符（檔案可能被截斷或是 LFS 指標）')
    lic = snap.path('LICENSE')
    if lic.exists() and 'MIT License' not in lic.read_text(encoding='utf-8', errors='replace'):
        snap.fail('LICENSE', None, '授權檔不再是 MIT，請人工確認後再使用')
    return {'upstream_version': {'type': 'git-commit', 'id': commit['id'], 'date': commit['date'],
                                 'repo': HOME}}


def legacy(old: Path) -> dict:
    paths = [old / n for n in FILES]
    paths = [p for p in paths if p.exists()]
    meta = legacy_meta(paths)
    files = [(p.name, p, gh_raw(OWNER, REPO, 'main', FILES[p.name][0]), {'extra': {'repo_path': FILES[p.name][0]}})
             for p in paths]
    return meta | {'files': files,
                   'upstream_version': {'type': 'git-commit', 'id': None,
                                        'note': '待確認：舊檔未記錄 commit（ingest/sali_cuad.py 寫 main@2026-03-10）'}}
