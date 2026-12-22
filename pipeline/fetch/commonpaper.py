"""Common Paper 標準契約（GitHub CommonPaper 組織 11 個 repo 的 .md），CC BY 4.0。"""
from __future__ import annotations

import json
from pathlib import Path

from ..http import FetchError
from ._common import gh_head_commit, gh_raw, gh_tree, git_blob_sha, legacy_meta

SOURCE_ID = 'commonpaper'
LICENSE = 'CC-BY-4.0'
HOME = 'https://github.com/CommonPaper'
OWNER = 'CommonPaper'
REPOS = ('AI-Addendum', 'BAA', 'CSA', 'DPA', 'Design-Partner-Agreement', 'Mutual-NDA', 'PSA',
         'Partnership-Agreement', 'Pilot-Agreement', 'SLA', 'Software-License-Agreement')
API_CALLS = 2 * len(REPOS)


def fetch(web, snap, log=print) -> dict:
    repos = {}
    for repo in REPOS:
        try:
            commit = gh_head_commit(web, OWNER, repo)
            tree, tr = gh_tree(web, OWNER, repo, commit['id'], recursive=True)
        except FetchError as e:
            snap.fail(f'{repo}.tree.json', e.url, e)
            continue
        snap.add_response(f'{repo}.tree.json', tr, extra={'git_commit': commit['id']})
        if tree.get('truncated'):
            snap.fail(f'{repo}.tree.json', tr.url, 'GitHub tree 被截斷')
        mds = [t for t in tree.get('tree', []) if t.get('type') == 'blob' and t['path'].lower().endswith('.md')
               and '/' not in t['path']]          # 只取根目錄的條款與 README（和舊檔一致）
        if not any(t['path'].lower() != 'readme.md' for t in mds):
            snap.fail(repo, None, f'commit {commit["id"][:10]} 根目錄沒有條款 .md（只有 README 或什麼都沒有）')
        for t in mds:
            name = f'{repo}__{t["path"]}'
            r = snap.download(web, name, gh_raw(OWNER, repo, commit['id'], t['path']), expect='text',
                              min_bytes=20, extra={'git_commit': commit['id'], 'git_blob_sha': t['sha']})
            if r and git_blob_sha(r.path) != t['sha']:
                snap.fail(name, r.url, 'git blob 指紋與 GitHub tree 不符')
        repos[repo] = {'id': commit['id'], 'date': commit['date']}
    return {'upstream_version': {'type': 'git-commit（每個 repo）', 'repos': repos},
            'counts': {'repos': len(repos)}}


def legacy(old: Path) -> dict:
    files, paths, trees = [], [], {}
    for repo in REPOS:
        tp = old / f'{repo}.tree.json'
        if not tp.exists():
            continue
        tree = json.loads(tp.read_text())
        trees[repo] = {'tree_sha': tree.get('sha'), 'id': None}
        blobs = {t['path']: t['sha'] for t in tree.get('tree', [])}
        files.append((tp.name, tp, tree.get('url'), None))
        paths.append(tp)
        for md in sorted(old.glob(f'{repo}__*.md')):
            path = md.name.split('__', 1)[1]
            ok = blobs.get(path) == git_blob_sha(md)
            files.append((md.name, md, f'https://raw.githubusercontent.com/{OWNER}/{repo}/HEAD/{path}',
                          {'extra': {'git_blob_sha': blobs.get(path), 'git_blob_verified': ok}}))
            paths.append(md)
    return legacy_meta(paths) | {'files': files, 'upstream_version': {
        'type': 'git-tree（舊檔只存 tree sha，commit 待確認）', 'repos': trees}}
