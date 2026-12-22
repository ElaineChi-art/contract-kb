"""法務部全國法規資料庫 API：中文法律（ChLaw）、中文命令（ChOrder）。政府資料開放授權條款－第1版。"""
from __future__ import annotations

import re
import zipfile
from pathlib import Path

from ._common import legacy_meta

SOURCE_ID = 'moj'
LICENSE = '政府資料開放授權條款－第1版'
HOME = 'https://law.moj.gov.tw/'
FILES = {'ChLaw.zip': ('https://law.moj.gov.tw/api/Ch/Law/JSON', 'ChLaw.json'),
         'ChOrder.zip': ('https://law.moj.gov.tw/api/Ch/Order/JSON', 'ChOrder.json')}
API_CALLS = 0


def zip_info(p: Path, inner: str) -> dict:
    """讀 zip 內 JSON 開頭的 UpdateDate（不必解整個 100MB 檔）與 zip 內的檔案日期。"""
    with zipfile.ZipFile(p) as z:
        names = z.namelist()
        if inner not in names:
            raise ValueError(f'zip 裡沒有 {inner}（有：{names}）')
        info = z.getinfo(inner)
        with z.open(inner) as f:
            head = f.read(4096).decode('utf-8-sig', errors='replace')
    m = re.search(r'"UpdateDate"\s*:\s*"([^"]+)"', head)
    # 法務部每天重新封裝 zip，zip 本身的 sha 幾乎每天都變；內層 CRC 不變＝內容沒變
    return {'UpdateDate': m.group(1) if m else None,
            'inner_crc32': {i.filename: '%08x' % i.CRC for i in z.infolist()},
            'zip_entry_time': '%04d-%02d-%02dT%02d:%02d:%02d' % info.date_time,
            'uncompressed_bytes': info.file_size}


def fetch(web, snap, log=print) -> dict:
    ver = {}
    for name, (url, inner) in FILES.items():
        r = snap.download(web, name, url, expect='zip', min_bytes=1_000_000)
        if not r:
            continue
        try:
            zi = zip_info(r.path, inner)
        except Exception as e:  # noqa: BLE001  任何讀不到都算失敗
            snap.fail(name, url, f'zip 內容檢查失敗：{e}')
            continue
        if not zi['UpdateDate']:
            snap.fail(name, url, f'{inner} 開頭找不到 UpdateDate 欄')
        snap.files[name].update(zi)
        ver[name] = zi['UpdateDate']
    return {'upstream_version': {'type': 'UpdateDate（zip 內 JSON 欄位）', **ver}}


def legacy(old: Path) -> dict:
    paths = [old / n for n in FILES if (old / n).exists()]
    files, ver = [], {}
    for p in paths:
        url, inner = FILES[p.name]
        zi = zip_info(p, inner)
        ver[p.name] = zi['UpdateDate']
        files.append((p.name, p, url, {'extra': zi}))
    return legacy_meta(paths) | {'files': files, 'upstream_version': {'type': 'UpdateDate（zip 內 JSON 欄位）', **ver}}
