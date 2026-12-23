"""Hugging Face 資料集共用：鎖定 revision、檢查資料集卡片授權、逐檔下載並比對 LFS sha256。

做法與 cuad.py 相同（先查版本 → 用該版本下載 → 比對伺服器回的 X-Repo-Commit 與 LFS 指紋），抽出來給新來源共用。
"""
from __future__ import annotations

import re
import urllib.parse
from types import SimpleNamespace

HF = 'https://huggingface.co'


def api_url(repo: str) -> str:
    return f'{HF}/api/datasets/{repo}'


def resolve_url(repo: str, rev: str, path: str) -> str:
    return f'{HF}/datasets/{repo}/resolve/{rev}/{urllib.parse.quote(path)}'


def info(web, snap, repo: str, *, want_license: str | None, name: str = 'hf_info.json', api=None):
    """抓資料集資訊存進快照。回傳 (info, rev)；revision 不合法或授權不符 → snap.fail（整批失敗）。
    want_license=None：不強制（授權狀態另行標註「待確認」），但仍把卡片上的授權字樣記進 manifest。"""
    url = api or api_url(repo)
    r = web.get(url, expect='json', min_bytes=200)
    snap.add_response(name, r)
    data = r.json()
    rev = data.get('sha', '')
    if not re.fullmatch(r'[0-9a-f]{40}', rev or ''):
        snap.fail(name, url, f'HF API 沒有合法的 revision sha：{rev!r}')
        return data, None
    lic = (data.get('cardData') or {}).get('license')
    lic_norm = lic if isinstance(lic, str) else (lic[0] if isinstance(lic, list) and len(lic) == 1 else lic)
    snap.files[name]['card_license'] = lic
    if want_license is not None and lic_norm != want_license:
        snap.fail(name, url, f'資料集卡片授權變成 {lic!r}（預期 {want_license}），請人工確認')
    if data.get('gated') not in (False, None) or data.get('private'):
        snap.fail(name, url, f'資料集變成需要登入或私人（gated={data.get("gated")!r}）')
    return data, rev


def siblings(data: dict) -> set[str]:
    return {s.get('rfilename') for s in data.get('siblings', [])}


def download(web, snap, repo: str, rev: str, path: str, name: str, *, expect: str, min_bytes: int, url=None):
    """用鎖定的 revision 下載單一檔案，核對 X-Repo-Commit 與 LFS sha256（有公布時）。回傳 Response 或 None。"""
    url = url or resolve_url(repo, rev, path)
    if snap.reuse(name, url):                 # 網址含 revision：同網址＝同版本，沿用上一快照（--full 時重抓）
        return SimpleNamespace(path=snap.path(name), url=url, reused=True)
    d = snap.download(web, name, url, expect=expect, min_bytes=min_bytes, extra={'repo_path': path, 'hf_revision': rev})
    if not d:
        return None
    hdrs = [d.headers] + d.redirect_headers
    commit = next((h.get('x-repo-commit') for h in hdrs if h.get('x-repo-commit')), None)
    if commit and commit != rev:
        snap.fail(name, d.url, f'伺服器回的 X-Repo-Commit {commit} ≠ 鎖定的 {rev}')
    lfs = next((h.get('x-linked-etag', '').strip('"') for h in hdrs if h.get('x-linked-etag')), '')
    if re.fullmatch(r'[0-9a-f]{64}', lfs):
        if lfs != d.sha256:
            snap.fail(name, d.url, f'sha256 與 HF 公布的 LFS 指紋 {lfs} 不符')
        else:
            snap.files[name]['upstream_sha256_verified'] = True
    return d
