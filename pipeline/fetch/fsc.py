"""金管會「最新法令函釋」（政府資料開放平臺 10294）：RSS，只列最新 20 則（滾動）。政府資料開放授權條款－第1版。

RSS 每次只有最新 20 則 → 本來源每個快照都保留（KEEP_ALL_SNAPSHOTS），建庫時合併所有快照、同一則以連結的 dataserno 去重，
這樣每週累積，不會只剩 20 則（ADR-13）。
"""
from __future__ import annotations

import xml.etree.ElementTree as ET

from . import _datagov

SOURCE_ID = 'fsc'
LICENSE = _datagov.LICENSE_V1
DATASET_ID = 10294
HOME = f'https://data.gov.tw/dataset/{DATASET_ID}'
FEED = 'https://www.fsc.gov.tw/RSS/Newlaw?serno=201202290008&language=chinese'
KEEP_ALL_SNAPSHOTS = True
# 金管會網站對 GitHub Actions 回 403（2026-12-23 實測，本機與其他網路正常）：補上一般 RSS 閱讀器會送的標頭
HEADERS = {'Accept': 'application/rss+xml, application/xml;q=0.9, text/xml;q=0.8, */*;q=0.5', 'Accept-Language': 'zh-TW,zh;q=0.9,en;q=0.5'}
API_CALLS = 0


def parse(p) -> list[dict]:
    root = ET.parse(p).getroot()
    items = root.findall('./channel/item')
    out = []
    for it in items:
        out.append({'title': (it.findtext('title') or '').strip(), 'link': (it.findtext('link') or '').strip(),
                     'pubDate': (it.findtext('pubDate') or '').strip(), 'description': it.findtext('description') or '',
                     'category': [c.text for c in it.findall('category')]})
    return out


def fetch(web, snap, log=print) -> dict:
    res = _datagov.meta(web, snap, DATASET_ID)
    feed = FEED
    if res:
        urls = [d.get('resourceDownloadUrl') for d in res.get('distribution', [])]
        if FEED not in urls:
            snap.fail('feed.xml', FEED, f'平臺上的下載網址變了：{urls}，請人工確認')
    r = snap.download(web, 'feed.xml', feed, expect='text', min_bytes=1000, headers=HEADERS)
    items = []
    if r:
        try:
            items = parse(r.path)
        except ET.ParseError as e:
            snap.fail('feed.xml', feed, f'RSS 不是合法 XML：{e}')
        if r and not items and not snap.failures:
            snap.fail('feed.xml', feed, 'RSS 沒有任何 item')
        bad = [i for i in items if not i['title'] or 'dataserno=' not in i['link']]
        if bad:
            snap.fail('feed.xml', feed, f'{len(bad)} 則沒有標題或連結沒有 dataserno')
        snap.files['feed.xml']['records'] = len(items)
    return {'upstream_version': {'type': 'rss-latest-pubDate', 'latest': items[0]['pubDate'] if items else None,
                                 'items': len(items)},
            'counts': {'items': len(items)}}
