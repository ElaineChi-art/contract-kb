"""行政院開放資料：定型化契約範本（190）、應記載及不得記載事項（192）＋附件。政府資料開放授權條款－第1版。"""
from __future__ import annotations

import json
import re
import urllib.parse
from pathlib import Path

from ._common import legacy_meta

SOURCE_ID = 'ey'
LICENSE = '政府資料開放授權條款－第1版'
HOME = 'https://www.ey.gov.tw/opendata/BF42D887A7B414E2/190'
DATASETS = {'190': 'templates.json', '192': 'mandatory.json'}
FILE_RE = re.compile(r'https://www\.ey\.gov\.tw/File/([0-9A-Za-z]+)')
API_CALLS = 0
MAX_FAILURES = 20        # 連續大量失敗（網站掛了）就提早中止，不要硬撐 246 次重試


def dataset_url(n: str) -> str:
    return f'https://www.ey.gov.tw/NewOpenData/json/{n}'


def attachment_urls(entries) -> list[str]:
    out = []
    for x in entries:
        for u in (x.get('相關檔案') or '').split(','):
            u = u.strip()
            if u and u not in out:
                out.append(u)
    return out


def file_kind(p: Path) -> str:
    with open(p, 'rb') as f:
        h = f.read(8)
    if h.startswith(b'%PDF'):
        return 'pdf'
    if h.startswith(b'PK'):
        return 'zip(odt/docx)'
    if h.startswith(b'\xd0\xcf\x11\xe0'):
        return 'ole(doc/xls)'
    return 'other'


def original_filename(cd: str | None) -> str | None:
    if not cd:
        return None
    m = re.search(r"filename\s*\*\s*=\s*utf-8''([^;]+)", cd, re.I)
    return urllib.parse.unquote(m.group(1).strip()) if m else None


def _check_entries(entries, name) -> str | None:
    if not isinstance(entries, list) or len(entries) < 10:
        return f'{name} 應是至少 10 筆的陣列，實際 {type(entries).__name__} {len(entries) if isinstance(entries, list) else ""}'
    miss = [i for i, x in enumerate(entries) if not isinstance(x, dict) or not x.get('標題') or '上版日期' not in x]
    return f'{name} 有 {len(miss)} 筆缺「標題」或「上版日期」' if miss else None


def _changes(prev_path: Path, entries) -> dict:
    if not prev_path.exists():
        return {}
    old = {x['標題'].strip(): x.get('上版日期') for x in json.loads(prev_path.read_text(encoding='utf-8-sig'))}
    new = {x['標題'].strip(): x.get('上版日期') for x in entries}
    return {'added': sorted(new.keys() - old.keys()), 'removed': sorted(old.keys() - new.keys()),
            'date_changed': sorted(t for t in new.keys() & old.keys() if new[t] != old[t])}


def roc_key(d: str) -> tuple:
    """民國日期 '99-11-22' / '115-01-06' 要用數字比，字串比會把 99 排在 115 後面。"""
    try:
        return tuple(int(x) for x in d.split('-'))
    except ValueError:
        return (-1,)


def _versions(entries_by_ds) -> dict:
    return {'type': '上版日期（民國）',
            'datasets': {n: {'max': max((x.get('上版日期') or '' for x in e), key=roc_key), 'entries': len(e)}
                         for n, e in entries_by_ds.items()}}


def fetch(web, snap, log=print) -> dict:
    entries_by_ds, changes = {}, {}
    for n, fn in DATASETS.items():
        r = snap.download(web, fn, dataset_url(n), expect='json', min_bytes=1000)
        if not r:
            continue
        e = r.json()
        err = _check_entries(e, fn)
        if err:
            snap.fail(fn, r.url, err)
            continue
        entries_by_ds[n] = e
        if snap.prev_id:
            changes[fn] = _changes(snap.dir / snap.prev_id / fn, e)
    if len(entries_by_ds) < len(DATASETS):
        return {'upstream_version': None}
    urls = attachment_urls(x for e in entries_by_ds.values() for x in e)
    log(f'  附件 {len(urls)} 個（間隔 {web.interval} 秒；未改網址者沿用上一快照{"，--full 全部重抓" if snap.full else ""}）')
    reused = 0
    for i, u in enumerate(urls, 1):
        m = FILE_RE.fullmatch(u)
        if not m:
            snap.fail(u, u, '附件網址格式不是 https://www.ey.gov.tw/File/<ID>')
            continue
        name = f'files/{m.group(1)}.bin'
        if snap.reuse(name, u):
            reused += 1
            continue
        r = snap.download(web, name, u, expect='binary', min_bytes=512)
        if r:
            rec = snap.files[name]
            rec['kind'] = file_kind(r.path)
            fn = original_filename(r.header('content-disposition'))
            if fn:
                rec['original_filename'] = fn
        if i % 25 == 0:
            log(f'  … {i}/{len(urls)}（沿用 {reused}，失敗 {len(snap.failures)}）')
    return {'upstream_version': _versions(entries_by_ds),
            'counts': {'templates': len(entries_by_ds['190']), 'mandatory': len(entries_by_ds['192']),
                       'attachments': len(urls)},
            'extra': {'changes_vs_previous': changes} if changes else {}}


def legacy(old: Path) -> dict:
    files, paths = [], []
    entries_by_ds = {}
    for n, fn in DATASETS.items():
        p = old / fn
        files.append((fn, p, dataset_url(n), None))
        paths.append(p)
        entries_by_ds[n] = json.loads(p.read_text(encoding='utf-8-sig'))
    for b in sorted((old / 'files').glob('*.bin')):
        meta_p = b.with_suffix('.meta.json')
        meta = json.loads(meta_p.read_text()) if meta_p.exists() else {}
        ex = {'kind': file_kind(b)}
        if meta.get('cd'):
            ex['content_disposition'] = meta['cd']
            fnm = original_filename(meta['cd'])
            if fnm:
                ex['original_filename'] = fnm
        files.append((f'files/{b.name}', b, meta.get('url') or f'https://www.ey.gov.tw/File/{b.stem}',
                      {'headers': {'content-type': meta.get('ct')}, 'extra': ex}))
        paths.append(b)
    m = legacy_meta(paths)
    m['extra']['legacy_sidecars_folded'] = '舊 files/*.meta.json 的 url/ct/cd 已併入本清單，不另存'
    return m | {'files': files, 'upstream_version': _versions(entries_by_ds),
                'counts': {'templates': len(entries_by_ds['190']), 'mandatory': len(entries_by_ds['192']),
                           'attachments': len(attachment_urls(x for e in entries_by_ds.values() for x in e))}}
