"""原始層（raw / bronze）快照管理。

data/raw/<source_id>/<snapshot_id>/        一次抓取的完整檔案（寫完後設唯讀，不再覆寫）
data/raw/<source_id>/<snapshot_id>/manifest.json
data/raw/<source_id>/LATEST                最新成功快照的 snapshot_id（原子性更新）
data/raw/<source_id>/_failed/<id>.json     失敗紀錄（暫存檔已清掉）
data/raw/<source_id>/.staging-<id>/        進行中的暫存目錄（成功才改名成正式快照）

規則：
- 任何檔案失敗 → 整批失敗：不改名、不更新 LATEST、留下 _failed 紀錄、清掉暫存。
- 和上一個快照 sha256 相同的檔案用 hard link 共用。
- commit 前重新計算每個檔案的 sha256，確認與紀錄一致、目錄裡沒有未登記的檔案。
"""
from __future__ import annotations

import datetime as dt
import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import sys
import traceback
from pathlib import Path

from .http import FetchError, Response, Web

ROOT = Path(__file__).resolve().parent.parent
RAW_ROOT = Path(os.environ.get('CONTRACT_KB_RAW', ROOT / 'data' / 'raw'))
MANIFEST = 'manifest.json'
SCHEMA_VERSION = 1


class SnapshotFailed(Exception):
    def __init__(self, source_id, snapshot_id, failures, record_path=None):
        self.source_id, self.snapshot_id, self.failures, self.record_path = source_id, snapshot_id, failures, record_path
        super().__init__(f'{source_id} 快照 {snapshot_id} 失敗：{len(failures)} 個項目')


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0)


def iso(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def snapshot_stamp(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')


def file_sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for c in iter(lambda: f.read(1 << 20), b''):
            h.update(c)
    return h.hexdigest()


def _root(root) -> Path:
    return Path(root) if root is not None else RAW_ROOT


def _safe_name(name: str) -> str:
    if not name or name.startswith('/') or '..' in Path(name).parts or name == MANIFEST:
        raise ValueError(f'不合法的檔名：{name!r}')
    return name


def clone_file(src: Path, dst: Path) -> None:
    """複製檔案；macOS APFS 用 clonefile（cp -c，不佔額外空間、和原檔不同 inode）。"""
    dst.parent.mkdir(parents=True, exist_ok=True)
    if sys.platform == 'darwin':
        r = subprocess.run(['cp', '-c', '-p', str(src), str(dst)], capture_output=True)
        if r.returncode == 0:
            return
    shutil.copy2(src, dst)


# ---------------------------------------------------------------------------
# 查詢函式
# ---------------------------------------------------------------------------
def source_dir(source_id: str, root=None) -> Path:
    return _root(root) / source_id


def latest_id(source_id: str, root=None) -> str | None:
    p = source_dir(source_id, root) / 'LATEST'
    return p.read_text().strip() if p.exists() else None


def latest(source_id: str, root=None) -> Path:
    sid = latest_id(source_id, root)
    if not sid:
        raise FileNotFoundError(f'{source_id} 還沒有任何成功快照（沒有 LATEST）')
    p = source_dir(source_id, root) / sid
    if not (p / MANIFEST).exists():
        raise FileNotFoundError(f'{source_id} 的 LATEST 指向 {sid}，但快照不完整')
    return p


def _sort_key(sid: str) -> str:
    return sid.removeprefix('legacy-')


def list_snapshots(source_id: str, root=None) -> list[str]:
    d = source_dir(source_id, root)
    if not d.exists():
        return []
    ids = [p.name for p in d.iterdir() if p.is_dir() and not p.name.startswith(('.', '_')) and (p / MANIFEST).exists()]
    return sorted(ids, key=_sort_key)


def manifest(source_id: str, snapshot_id: str | None = None, root=None) -> dict:
    p = (source_dir(source_id, root) / snapshot_id) if snapshot_id else latest(source_id, root)
    return json.loads((p / MANIFEST).read_text(encoding='utf-8'))


def diff(source_id: str, a: str, b: str, root=None) -> dict:
    """比較兩個快照：新增／刪除／變更（sha 不同）的檔名清單。"""
    fa = {f['name']: f for f in manifest(source_id, a, root)['files']}
    fb = {f['name']: f for f in manifest(source_id, b, root)['files']}
    changed = [{'name': n, 'a_sha256': fa[n]['sha256'], 'b_sha256': fb[n]['sha256'],
                'a_bytes': fa[n]['bytes'], 'b_bytes': fb[n]['bytes']}
               for n in sorted(fa.keys() & fb.keys()) if fa[n]['sha256'] != fb[n]['sha256']]
    return {'source_id': source_id, 'a': a, 'b': b,
            'added': sorted(fb.keys() - fa.keys()), 'removed': sorted(fa.keys() - fb.keys()),
            'changed': changed, 'unchanged': len(fa.keys() & fb.keys()) - len(changed)}


def verify(source_id: str, snapshot_id: str | None = None, root=None) -> list[str]:
    """重新計算快照內每個檔案的 sha256，回傳不一致清單（空＝正常）。"""
    p = (source_dir(source_id, root) / snapshot_id) if snapshot_id else latest(source_id, root)
    m = json.loads((p / MANIFEST).read_text(encoding='utf-8'))
    bad = []
    for f in m['files']:
        q = p / f['name']
        if not q.exists():
            bad.append(f'缺檔 {f["name"]}')
        elif q.stat().st_size != f['bytes'] or file_sha256(q) != f['sha256']:
            bad.append(f'指紋不符 {f["name"]}')
    return bad


# ---------------------------------------------------------------------------
# 建立快照
# ---------------------------------------------------------------------------
class Snapshot:
    """
    with Snapshot('ey') as s:
        s.download(web, 'templates.json', url, expect='json')
        ...
        s.commit(upstream_version=..., license=...)
    沒呼叫 commit 或過程有例外 → 自動 abort（不動 LATEST）。
    """

    def __init__(self, source_id: str, *, root=None, snapshot_id: str | None = None,
                 provenance: str = 'fetch', full: bool = False, log=print, max_failures: int | None = None):
        self.source_id, self.root, self.provenance, self.full, self.log = source_id, _root(root), provenance, full, log
        self.started = utcnow()
        self.snapshot_id = snapshot_id or snapshot_stamp(self.started)
        self.dir = source_dir(source_id, root)
        self.staging = self.dir / f'.staging-{self.snapshot_id}'
        self.final = self.dir / self.snapshot_id
        self.files: dict[str, dict] = {}
        self.failures: list[dict] = []
        self.max_failures = max_failures
        self.committed = False
        self.prev_id = latest_id(source_id, root)
        self.prev: dict | None = None
        self._lock = None

    # -- context --------------------------------------------------------
    def __enter__(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        self._lock = open(self.dir / '.lock', 'w')
        try:
            fcntl.flock(self._lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self._lock.close()
            raise RuntimeError(f'{self.source_id} 另一個抓取程序正在執行') from None
        if self.final.exists():
            self._release()
            raise FileExistsError(f'快照 {self.final} 已存在，不覆寫')
        if self.staging.exists():
            shutil.rmtree(self.staging)
        self.staging.mkdir()
        if self.prev_id:
            try:
                self.prev = manifest(self.source_id, self.prev_id, self.root)
            except FileNotFoundError:
                self.prev = None
        self._prev_by_name = {f['name']: f for f in (self.prev or {}).get('files', [])}
        self._prev_by_sha = {f['sha256']: f for f in (self.prev or {}).get('files', [])}
        return self

    def __exit__(self, et, ev, tb):
        try:
            if not self.committed:
                if ev is not None and not isinstance(ev, SnapshotFailed):
                    self.failures.append({'name': '*', 'url': None,
                                          'error': f'{type(ev).__name__}: {ev}',
                                          'trace': traceback.format_exception(et, ev, tb)[-3:]})
                if not isinstance(ev, SnapshotFailed):
                    rec = self._abort('未 commit' if ev is None else f'例外：{type(ev).__name__}')
                    if ev is None or isinstance(ev, Exception):   # KeyboardInterrupt 等照原樣往外丟
                        raise SnapshotFailed(self.source_id, self.snapshot_id, self.failures, rec) from ev
        finally:
            self._release()
        return False

    def _release(self):
        if self._lock:
            fcntl.flock(self._lock, fcntl.LOCK_UN)
            self._lock.close()
            self._lock = None

    # -- 寫入 -----------------------------------------------------------
    def path(self, name: str) -> Path:
        return self.staging / _safe_name(name)

    def prev_file(self, name: str) -> dict | None:
        return self._prev_by_name.get(name)

    def _record(self, name, *, url, sha256, size, http_status=None, headers=None, extra=None):
        headers = headers or {}
        rec = {'name': name, 'url': url, 'sha256': sha256, 'bytes': size, 'http_status': http_status,
               'content_type': headers.get('content-type'), 'last_modified': headers.get('last-modified'),
               'etag': headers.get('etag'), 'fetched_at': iso(utcnow())}
        rec.update(extra or {})
        self.files[name] = rec
        self._dedupe(name)
        return rec

    def _dedupe(self, name):
        """和上一個快照 sha 相同 → 改成 hard link，不重複佔空間。"""
        rec = self.files[name]
        old = self._prev_by_sha.get(rec['sha256'])
        if not old:
            return
        src = self.dir / self.prev_id / old['name']
        dst = self.path(name)
        if not src.exists() or src.stat().st_size != rec['bytes']:
            return
        try:
            if os.path.samefile(src, dst):
                rec['linked_from'] = f'{self.prev_id}/{old["name"]}'
                return
        except FileNotFoundError:
            pass
        tmp = dst.with_name(dst.name + '.lnk')
        try:
            os.link(src, tmp)
            os.replace(tmp, dst)
            rec['linked_from'] = f'{self.prev_id}/{old["name"]}'
        except OSError as e:
            if tmp.exists():
                tmp.unlink()
            self.log(f'  （hard link 失敗，保留複本：{e}）')

    def download(self, web: Web, name: str, url: str, *, extra=None, **kw) -> Response | None:
        """下載到快照；失敗記入 failures 並回傳 None（不中斷，最後 commit 時整批失敗）。"""
        try:
            r = web.get(url, self.path(name), **kw)
        except FetchError as e:
            self.fail(name, url, e)
            return None
        self.add_response(name, r, extra=extra)
        return r

    def add_response(self, name: str, r: Response, *, extra=None) -> dict:
        p = self.path(name)
        if r.path is None:                     # 內容在記憶體（API 回應）
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(r.body)
        ex = {}
        if r.final_url != r.url:
            ex['final_url'] = r.final_url
        if r.attempts > 1:
            ex['attempts'] = r.attempts
        cd = r.header('content-disposition')
        if cd:
            ex['content_disposition'] = cd
        ex.update(extra or {})
        return self._record(name, url=r.url, sha256=r.sha256, size=r.bytes, http_status=r.status,
                            headers=r.headers, extra=ex)

    def reuse(self, name: str, url: str) -> bool:
        """增量：上一個快照有同名同網址的檔 → 直接 hard link 沿用（--full 時不沿用）。"""
        if self.full:
            return False
        old = self._prev_by_name.get(name)
        if not old or old.get('url') != url:
            return False
        src = self.dir / self.prev_id / name
        if not src.exists() or src.stat().st_size != old['bytes']:
            return False
        dst = self.path(name)
        dst.parent.mkdir(parents=True, exist_ok=True)
        os.link(src, dst)
        rec = {k: v for k, v in old.items() if k not in ('linked_from', 'reused_from', 'attempts')}
        rec['reused_from'] = self.prev_id
        self.files[name] = rec
        return True

    def add_local(self, name: str, src: Path, *, url: str | None, headers=None, extra=None) -> dict:
        """匯入本機既有檔案（legacy）：用 clone 複製，不動原檔。"""
        dst = self.path(name)
        clone_file(Path(src), dst)
        return self._record(name, url=url, sha256=file_sha256(dst), size=dst.stat().st_size,
                            headers=headers, extra=extra)

    def fail(self, name: str, url: str | None, err) -> None:
        item = {'name': name, 'url': url, 'error': str(err), 'type': type(err).__name__}
        if isinstance(err, FetchError):
            item.update(status=err.status, attempts=err.attempts)
        self.failures.append(item)
        self.log(f'  ✗ {name}：{err}')
        if self.max_failures is not None and len(self.failures) >= self.max_failures:
            raise RuntimeError(f'失敗已達 {len(self.failures)} 個，提前中止')

    # -- 完成 / 放棄 ---------------------------------------------------------
    def commit(self, *, upstream_version, license: str, counts: dict | None = None, extra: dict | None = None,
               fetched_at: str | None = None) -> Path:
        if self.failures:
            rec = self._abort('有檔案失敗')
            raise SnapshotFailed(self.source_id, self.snapshot_id, self.failures, rec)
        if not self.files:
            self.failures.append({'name': '*', 'url': None, 'error': '快照裡沒有任何檔案'})
            rec = self._abort('空快照')
            raise SnapshotFailed(self.source_id, self.snapshot_id, self.failures, rec)
        # 完整性：重算指紋、不得有未登記檔案或殘留 .part
        problems = []
        on_disk = {str(p.relative_to(self.staging)) for p in self.staging.rglob('*') if p.is_file()}
        for extra_file in sorted(on_disk - self.files.keys()):
            problems.append({'name': extra_file, 'url': None, 'error': '目錄裡有未登記的檔案'})
        for name, f in self.files.items():
            p = self.path(name)
            if not p.exists():
                problems.append({'name': name, 'url': f.get('url'), 'error': '紀錄有、檔案不見'})
            elif file_sha256(p) != f['sha256']:
                problems.append({'name': name, 'url': f.get('url'), 'error': 'sha256 與紀錄不符'})
        if problems:
            self.failures.extend(problems)
            rec = self._abort('完整性檢查失敗')
            raise SnapshotFailed(self.source_id, self.snapshot_id, self.failures, rec)

        files = [self.files[n] for n in sorted(self.files)]
        m = {
            'schema_version': SCHEMA_VERSION,
            'source_id': self.source_id,
            'snapshot_id': self.snapshot_id,
            'provenance': self.provenance,
            'fetched_at': fetched_at or iso(self.started),
            'completed_at': iso(utcnow()),
            'previous_snapshot': self.prev_id,
            'upstream_version': upstream_version,
            'license': license,
            'files': files,
            'failures': [],
            'counts': {'files': len(files), 'bytes': sum(f['bytes'] for f in files),
                       'downloaded': sum(1 for f in files if 'reused_from' not in f and self.provenance == 'fetch'),
                       'reused_unchanged_url': sum(1 for f in files if 'reused_from' in f),
                       'hardlinked_same_sha': sum(1 for f in files if 'linked_from' in f)} | (counts or {}),
        }
        m.update(extra or {})
        (self.staging / MANIFEST).write_text(json.dumps(m, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
        for p in self.staging.rglob('*'):           # 唯讀：快照寫完就不可覆寫
            if p.is_file():
                os.chmod(p, 0o444)
        if self.final.exists():
            raise FileExistsError(f'快照 {self.final} 已存在，不覆寫')
        os.rename(self.staging, self.final)          # 同一檔案系統內原子改名
        self._set_latest(self.snapshot_id)
        self.committed = True
        return self.final

    def _set_latest(self, sid: str) -> None:
        tmp = self.dir / f'.LATEST.{os.getpid()}'
        with open(tmp, 'w') as f:
            f.write(sid + '\n')
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.dir / 'LATEST')

    def _abort(self, reason: str) -> Path:
        failed_dir = self.dir / '_failed'
        failed_dir.mkdir(exist_ok=True)
        rec = failed_dir / f'{self.snapshot_id}.json'
        rec.write_text(json.dumps({
            'source_id': self.source_id, 'snapshot_id': self.snapshot_id, 'reason': reason,
            'started_at': iso(self.started), 'aborted_at': iso(utcnow()),
            'latest_unchanged': self.prev_id, 'failures': self.failures,
            'completed_files': len(self.files),
        }, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
        if self.staging.exists():
            shutil.rmtree(self.staging)
        return rec
