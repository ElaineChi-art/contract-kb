"""金管會銀行局「行政函釋全文資料集」（政府資料開放平臺 135272）：XML，含發文日期、文號、廢止註記、全文。政府資料開放授權條款－第1版。"""
from __future__ import annotations

import xml.etree.ElementTree as ET

from . import _datagov

SOURCE_ID = 'fscbank'
LICENSE = _datagov.LICENSE_V1
DATASET_ID = 135272
HOME = f'https://data.gov.tw/dataset/{DATASET_ID}'
XML_URL = ('https://law.banking.gov.tw/opendata/xmlfiles/%E8%A1%8C%E6%94%BF%E5%87%BD%E9%87%8B/'
           '%E8%A1%8C%E6%94%BF%E5%87%BD%E9%87%8B%E8%B3%87%E6%96%99%E9%9B%86.xml')
FIELDS = ('發文機關', '發文日期', '發文文號', '廢止註記', '全文內容', '附件', '更新日期')
API_CALLS = 0


def parse(p) -> tuple[str | None, list[dict]]:
    root = ET.parse(p).getroot()
    if root.tag != 'LAWS':
        raise ValueError(f'根節點是 {root.tag}，預期 LAWS')
    items = []
    for it in root:
        if it.tag != '行政函釋':
            raise ValueError(f'未知節點 {it.tag}')
        tags = [c.tag for c in it]
        if tuple(tags) != FIELDS:
            raise ValueError(f'欄位變了：{tags}')
        items.append({t: it.findtext(t) for t in FIELDS})
    return root.get('UpdateDate'), items


def fetch(web, snap, log=print) -> dict:
    res = _datagov.meta(web, snap, DATASET_ID)
    if res:
        urls = [d.get('resourceDownloadUrl') for d in res.get('distribution', [])]
        if XML_URL not in urls:
            snap.fail('banking.xml', XML_URL, f'平臺上的下載網址變了：{urls}，請人工確認')
    r = snap.download(web, 'banking.xml', XML_URL, expect='text', min_bytes=100_000)
    upd, items = None, []
    if r:
        try:
            upd, items = parse(r.path)
        except (ET.ParseError, ValueError) as e:
            snap.fail('banking.xml', XML_URL, f'XML 檢查失敗：{e}')
        if not upd and not snap.failures:
            snap.fail('banking.xml', XML_URL, '根節點沒有 UpdateDate')
        snap.files['banking.xml'].update({'records': len(items), 'UpdateDate': upd,
                                          'repealed_marked': sum(1 for i in items if (i['廢止註記'] or '').strip())})
    return {'upstream_version': {'type': 'UpdateDate（XML 根節點屬性）', 'UpdateDate': upd},
            'counts': {'rulings': len(items)}}
