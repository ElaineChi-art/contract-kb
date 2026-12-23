"""政府資料開放平臺（data.gov.tw）共用：抓資料集詮釋資料，確認授權仍是「政府資料開放授權條款－第1版」，取得下載網址。"""
from __future__ import annotations

API = 'https://data.gov.tw/api/v2/rest/dataset/{id}'
LICENSE_V1 = '政府資料開放授權條款－第1版'


def meta(web, snap, dataset_id: int, *, api=None) -> dict | None:
    """存 datagov_<id>.json 進快照；授權代碼不是 '1'（第1版）就整批失敗。回傳 result dict。"""
    url = api or API.format(id=dataset_id)
    name = f'datagov_{dataset_id}.json'
    r = snap.download(web, name, url, expect='json', min_bytes=200)
    if not r:
        return None
    d = r.json()
    res = d.get('result', d)
    if str(res.get('license')) != '1':
        snap.fail(name, url, f'資料集授權代碼變成 {res.get("license")!r}（預期 1＝{LICENSE_V1}），請人工確認')
    if not res.get('distribution'):
        snap.fail(name, url, '詮釋資料沒有 distribution（下載網址）')
    snap.files[name].update({'dataset_title': res.get('title'), 'dataset_modified': res.get('modifiedDate'),
                             'license_code': res.get('license')})
    return res
