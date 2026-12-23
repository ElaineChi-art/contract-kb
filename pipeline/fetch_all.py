"""原始層總指揮。

  python3 -m pipeline.fetch_all                 # 全部來源連網抓一次（增量）
  python3 -m pipeline.fetch_all --only ey       # 只抓行政院（可逗號分隔多個）
  python3 -m pipeline.fetch_all --full          # 不沿用上一快照，全部重抓
  python3 -m pipeline.fetch_all --offline-import  # 把 data/raw/<來源>/ 底下的舊檔匯入成第一個快照（不連網）
  python3 -m pipeline.fetch_all --status        # 列出各來源 LATEST 與快照

退出碼：0＝全部成功；1＝至少一個來源失敗（失敗清單印在最後，也寫在 data/raw/<來源>/_failed/）；2＝參數錯誤。
"""
from __future__ import annotations

import argparse
import importlib
import json
import sys
import time

from . import raw
from .fetch import SOURCES
from .http import FetchError, Web


def _mod(sid):
    return importlib.import_module(f'pipeline.fetch.{sid}')


def human(n: int) -> str:
    for u in ('B', 'KB', 'MB', 'GB'):
        if n < 1024 or u == 'GB':
            return f'{n:.1f}{u}' if u != 'B' else f'{n}B'
        n /= 1024


def run_fetch(sid: str, web: Web, full: bool, root=None, log=print) -> dict:
    m = _mod(sid)
    t0 = time.time()
    snap = raw.Snapshot(sid, root=root, full=full, log=log, max_failures=getattr(m, 'MAX_FAILURES', None))
    with snap:
        try:
            out = m.fetch(web, snap, log=log)
        except FetchError as e:          # 來源層級的錯（例如 API 額度不足）也記成失敗，不吞掉
            snap.fail('*', e.url, e)
            out = {'upstream_version': None}
        final = snap.commit(upstream_version=out.get('upstream_version'), license=m.LICENSE,
                            counts=out.get('counts'), extra={'home': m.HOME} | (out.get('extra') or {}))
    man = raw.manifest(sid, snap.snapshot_id, root)
    return {'source': sid, 'ok': True, 'snapshot': snap.snapshot_id, 'path': str(final),
            'files': man['counts']['files'], 'bytes': man['counts']['bytes'], 'seconds': round(time.time() - t0, 1),
            'previous': snap.prev_id}


def run_legacy(sid: str, root=None, log=print) -> dict:
    m = _mod(sid)
    if not hasattr(m, 'legacy'):
        return {'source': sid, 'ok': True, 'skipped': '此來源沒有舊手動下載檔'}
    old = raw.source_dir(sid, root)
    for s in raw.list_snapshots(sid, root):
        if raw.manifest(sid, s, root).get('provenance') == 'legacy-manual-download':
            return {'source': sid, 'ok': True, 'skipped': f'已匯入過（{s}）'}
    info = m.legacy(old)
    if not info['files']:
        raise FileNotFoundError(f'{old} 底下沒有舊檔可匯入')
    keep_latest = raw.latest_id(sid, root)
    snap = raw.Snapshot(sid, root=root, snapshot_id=info['snapshot_id'], provenance='legacy-manual-download', log=log)
    with snap:
        for name, path, url, opts in info['files']:
            opts = opts or {}
            snap.add_local(name, path, url=url, headers=opts.get('headers'), extra=opts.get('extra'))
        final = snap.commit(upstream_version=info['upstream_version'], license=m.LICENSE, counts=info.get('counts'),
                            fetched_at=info['fetched_at'],
                            extra={'home': m.HOME, 'imported_at': raw.iso(raw.utcnow())} | info.get('extra', {}))
    if keep_latest and raw._sort_key(keep_latest) > raw._sort_key(snap.snapshot_id):
        snap._set_latest(keep_latest)        # 已有較新的快照就不要讓 LATEST 倒退
    man = raw.manifest(sid, snap.snapshot_id, root)
    return {'source': sid, 'ok': True, 'snapshot': snap.snapshot_id, 'path': str(final),
            'files': man['counts']['files'], 'bytes': man['counts']['bytes']}


def status(root=None) -> None:
    for sid in SOURCES:
        snaps = raw.list_snapshots(sid, root)
        lid = raw.latest_id(sid, root)
        print(f'{sid:12} LATEST={lid}  快照 {len(snaps)} 個：{", ".join(snaps)}')
        if lid:
            m = raw.manifest(sid, lid, root)
            print(f'{"":12} {m["counts"]["files"]} 檔 {human(m["counts"]["bytes"])}  '
                  f'upstream={json.dumps(m["upstream_version"], ensure_ascii=False)[:160]}')


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog='python3 -m pipeline.fetch_all', description='contract-kb 原始層下載')
    ap.add_argument('--only', help='只跑這些來源，逗號分隔：' + ','.join(SOURCES))
    ap.add_argument('--full', action='store_true', help='不沿用上一快照，全部重抓')
    ap.add_argument('--offline-import', action='store_true', help='把舊檔匯入成第一個快照（不連網）')
    ap.add_argument('--interval', type=float, default=1.0, help='同一網域兩次請求最少間隔秒數（預設 1）')
    ap.add_argument('--timeout', type=float, default=60.0, help='單次連線逾時秒數（預設 60）')
    ap.add_argument('--status', action='store_true', help='只列出目前各來源快照')
    a = ap.parse_args(argv)
    if a.status:
        status()
        return 0
    sources = SOURCES
    if a.only:
        sources = tuple(s.strip() for s in a.only.split(',') if s.strip())
        bad = [s for s in sources if s not in SOURCES]
        if bad:
            ap.error(f'未知來源：{bad}，可用：{SOURCES}')
    web = Web(interval=a.interval, timeout=a.timeout, log=print)
    results = []
    if not a.offline_import:
        gh = [s for s in sources if getattr(_mod(s), 'API_CALLS', 0)]
        need = sum(_mod(s).API_CALLS for s in gh)
        if need:
            from .fetch._common import gh_rate_check
            try:
                gh_rate_check(web, need)
            except FetchError as e:
                # 額度不足只影響 GitHub 上的來源；其他來源照常更新，GitHub 來源沿用上一份快照（退出碼 1 告警）
                print(f'✗ {e}；略過 {", ".join(gh)}，其餘來源照常抓取')
                results += [{'source': s, 'ok': False, 'failures': [{'name': '*', 'error': str(e)}]} for s in gh]
                sources = tuple(s for s in sources if s not in gh)
    for sid in sources:
        print(f'▶ {sid}{"（匯入舊檔）" if a.offline_import else ""}')
        try:
            r = run_legacy(sid) if a.offline_import else run_fetch(sid, web, a.full)
        except raw.SnapshotFailed as e:
            r = {'source': sid, 'ok': False, 'failures': e.failures, 'record': str(e.record_path)}
        except Exception as e:  # noqa: BLE001  任何例外都要回報成失敗，不吞
            r = {'source': sid, 'ok': False, 'failures': [{'name': '*', 'error': f'{type(e).__name__}: {e}'}]}
        results.append(r)
        if r['ok'] and 'skipped' not in r:
            print(f'  ✓ {r["snapshot"]}：{r["files"]} 檔，{human(r["bytes"])}')
        elif r['ok']:
            print(f'  – 略過：{r["skipped"]}')
        else:
            print(f'  ✗ 失敗 {len(r["failures"])} 項，LATEST 未更新')
    print(f'\n共送出 {web.requests} 個 HTTP 請求')
    failed = [r for r in results if not r['ok']]
    if failed:
        print('\n══ 失敗清單 ══')
        for r in failed:
            print(f'[{r["source"]}] 紀錄：{r.get("record", "-")}')
            for f in r['failures'][:50]:
                print(f'  - {f.get("name")}  {f.get("url") or ""}  → {f.get("error")}')
            if len(r['failures']) > 50:
                print(f'  …另有 {len(r["failures"]) - 50} 項，見紀錄檔')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
