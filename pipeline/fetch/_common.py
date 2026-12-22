"""各來源共用的小工具：GitHub API、git blob 指紋、舊檔 mtime。"""
from __future__ import annotations

import datetime as dt
import hashlib
import os
import urllib.parse
from pathlib import Path

from ..http import PermanentError, Web
from ..raw import iso, snapshot_stamp

GITHUB_API = 'https://api.github.com'


def gh_headers() -> dict:
    h = {'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28'}
    tok = os.environ.get('GITHUB_TOKEN')          # 可選；未設定就用未登入額度（每小時 60 次）
    if tok:
        h['Authorization'] = f'Bearer {tok}'
    return h


def gh_rate_check(web: Web, need: int, log=print) -> int:
    """/rate_limit 不扣額度；不夠就直接失敗，不要抓到一半才被擋。"""
    data, _ = web.json(f'{GITHUB_API}/rate_limit', headers=gh_headers())
    core = data['resources']['core']
    log(f'  GitHub API 額度：剩 {core["remaining"]}/{core["limit"]}，本次需要約 {need}')
    if core['remaining'] < need:
        reset = dt.datetime.fromtimestamp(core['reset']).strftime('%H:%M')
        raise PermanentError(f'GitHub API 額度不足（剩 {core["remaining"]}，需 {need}），約 {reset} 重設')
    return core['remaining']


def gh_head_commit(web: Web, owner: str, repo: str) -> dict:
    """預設分支最新 commit（HEAD）。回傳 {'id','date','api_url'}。"""
    url = f'{GITHUB_API}/repos/{owner}/{repo}/commits/HEAD'
    c, _ = web.json(url, headers=gh_headers())
    sha = c.get('sha', '')
    if len(sha) != 40:
        raise PermanentError(f'GitHub 回應沒有 commit sha：{url}')
    return {'id': sha, 'date': c.get('commit', {}).get('committer', {}).get('date'), 'api_url': url}


def gh_tree(web: Web, owner: str, repo: str, sha: str, recursive: bool = False):
    """該 commit 的 tree（預設只有根目錄）。回傳 (dict, Response)。"""
    q = '?recursive=1' if recursive else ''
    return web.json(f'{GITHUB_API}/repos/{owner}/{repo}/git/trees/{sha}{q}', headers=gh_headers())


def gh_raw(owner: str, repo: str, sha: str, path: str) -> str:
    return f'https://raw.githubusercontent.com/{owner}/{repo}/{sha}/{urllib.parse.quote(path)}'


def git_blob_sha(p: Path) -> str:
    b = p.read_bytes()
    return hashlib.sha1(b'blob %d\0' % len(b) + b).hexdigest()  # noqa: S324 git 物件指紋，與安全無關


def mtime_range(paths) -> tuple[dt.datetime, dt.datetime]:
    ts = [os.path.getmtime(p) for p in paths]
    f = lambda t: dt.datetime.fromtimestamp(t, dt.timezone.utc).replace(microsecond=0)  # noqa: E731
    return f(min(ts)), f(max(ts))


def legacy_meta(paths) -> dict:
    lo, hi = mtime_range(paths)
    return {'snapshot_id': f'legacy-{snapshot_stamp(lo)}', 'fetched_at': iso(lo),
            'extra': {'fetched_at_basis': '舊檔最舊的修改時間（實際下載時間不可考）',
                      'legacy_mtime_range': [iso(lo), iso(hi)]}}
