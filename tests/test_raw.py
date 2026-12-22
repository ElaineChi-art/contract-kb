"""原始層測試（不連網，本機假伺服器）：python3 -m unittest tests.test_raw  或  python3 tests/test_raw.py"""
import json
import os
import pathlib
import shutil
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import raw  # noqa: E402
from pipeline.http import ContentError, PermanentError, TransientError, Web  # noqa: E402

PDF = b'%PDF-1.4\n' + b'x' * 2000


class FakeServer:
    """routes[path] = [(status, headers, body, delay), ...]，依序回應，用完重複最後一個。"""

    def __init__(self):
        self.routes, self.hits = {}, {}
        srv = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                srv.hits[self.path] = srv.hits.get(self.path, 0) + 1
                seq = srv.routes.get(self.path) or [(404, {}, b'not found', 0)]
                status, headers, body, delay = seq[min(srv.hits[self.path], len(seq)) - 1]
                if delay:
                    time.sleep(delay)
                self.send_response(status)
                headers = {'Content-Type': 'application/octet-stream', 'Content-Length': str(len(body))} | headers
                for k, v in headers.items():
                    self.send_header(k, v)
                self.end_headers()
                try:
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        self.httpd = ThreadingHTTPServer(('127.0.0.1', 0), H)
        self.base = f'http://127.0.0.1:{self.httpd.server_address[1]}'
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def route(self, path, *responses):
        self.routes[path] = [r if len(r) == 4 else (*r, 0) for r in responses]
        self.hits.pop(path, None)
        return self.base + path

    def close(self):
        self.httpd.shutdown()


def ok(body=PDF, ct='application/pdf', **h):
    return (200, {'Content-Type': ct} | h, body)


def web(**kw):
    sleeps = []
    w = Web(interval=0, backoff=0.001, timeout=2, allow_http=True, sleep=lambda s: sleeps.append(s), **kw)
    w.sleeps = sleeps
    return w


class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = FakeServer()

    @classmethod
    def tearDownClass(cls):
        cls.s.close()

    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())

    def tearDown(self):
        for p in self.tmp.rglob('*'):
            if p.is_file():
                os.chmod(p, 0o644)
        shutil.rmtree(self.tmp)

    # ---------- http ----------
    def test_transient_5xx_retried_then_ok(self):
        u = self.s.route('/a', (503, {}, b'busy'), (502, {}, b'bad gw'), ok())
        r = web().get(u, expect='binary')
        self.assertEqual((r.status, r.attempts, self.s.hits['/a']), (200, 3, 3))

    def test_429_retried_and_retry_after_honored(self):
        u = self.s.route('/b', (429, {'Retry-After': '7'}, b'slow down'), ok())
        w = web()
        w.get(u)
        self.assertEqual(self.s.hits['/b'], 2)
        self.assertIn(7.0, w.sleeps)

    def test_4xx_not_retried(self):
        for code in (400, 403, 404, 410):
            u = self.s.route(f'/c{code}', (code, {}, b'nope'))
            with self.assertRaises(PermanentError) as cm:
                web().get(u)
            self.assertEqual(self.s.hits[f'/c{code}'], 1, code)
            self.assertEqual(cm.exception.status, code)

    def test_gives_up_after_4_retries(self):
        u = self.s.route('/d', (500, {}, b'err'))
        with self.assertRaises(TransientError):
            web().get(u)
        self.assertEqual(self.s.hits['/d'], 5)   # 1 次＋重試 4 次

    def test_empty_response_is_failure(self):
        u = self.s.route('/e', (200, {}, b''))
        with self.assertRaises(ContentError) as cm:
            web(retries=1).get(u)
        self.assertIn('空', str(cm.exception))

    def test_html_error_page_is_failure(self):
        page = b'<!DOCTYPE html><html><body>\xe7\xb3\xbb\xe7\xb5\xb1\xe7\xb6\xad\xe8\xad\xb7\xe4\xb8\xad' + b' ' * 3000
        u = self.s.route('/f', (200, {'Content-Type': 'text/html; charset=utf-8'}, page))
        with self.assertRaises(ContentError):
            web(retries=0).get(u, expect='binary', min_bytes=100)
        u2 = self.s.route('/f2', (200, {'Content-Type': 'application/pdf'}, b'\n  <html>oops' + b' ' * 900))
        with self.assertRaises(ContentError):
            web(retries=0).get(u2)

    def test_too_small_and_bad_json_and_bad_zip(self):
        with self.assertRaises(ContentError):
            web(retries=0).get(self.s.route('/g', ok(b'%PDF')), min_bytes=512)
        with self.assertRaises(ContentError):
            web(retries=0).get(self.s.route('/h', ok(b'{"a": [1,2', 'application/json')), expect='json')
        with self.assertRaises(ContentError):
            web(retries=0).get(self.s.route('/z', ok(b'PK' + b'\0' * 100, 'application/zip')), expect='zip')

    def test_truncated_body_is_transient(self):
        u = self.s.route('/i', (200, {'Content-Length': '5000'}, b'%PDF' + b'y' * 100), ok())
        r = web().get(u)
        self.assertEqual(r.attempts, 2)

    def test_timeout_is_transient(self):
        u = self.s.route('/j', (200, {}, PDF, 1.5))
        w = Web(interval=0, backoff=0.001, timeout=0.3, retries=1, allow_http=True, sleep=lambda s: None)
        with self.assertRaises(TransientError):
            w.get(u)

    def test_dest_failure_leaves_no_part_file(self):
        u = self.s.route('/k', (200, {}, b''))
        dest = self.tmp / 'x.bin'
        with self.assertRaises(ContentError):
            web(retries=0).get(u, dest)
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_polite_interval_per_host(self):
        t = [100.0]
        sleeps = []
        w = Web(interval=1.0, allow_http=True, sleep=lambda s: sleeps.append(s), clock=lambda: t[0])
        u = self.s.route('/l', ok())
        w.get(u)
        t[0] += 0.25
        w.get(u)
        self.assertAlmostEqual(sleeps[0], 0.75)

    def test_user_agent_has_no_personal_data(self):
        self.assertEqual(Web().headers['User-Agent'], 'contract-kb/1.0 (personal legal research)')
        with self.assertRaises(PermanentError):
            Web().get('http://example.com/x')     # 正式模式只允許 https

    # ---------- snapshot ----------
    def _snap(self, files, sid, **kw):
        with raw.Snapshot('src', root=self.tmp, snapshot_id=sid, log=lambda m: None, **kw) as s:
            for name, url in files:
                s.download(web(retries=0), name, url)
            s.commit(upstream_version={'id': sid}, license='MIT')
        return s

    def test_partial_failure_keeps_latest(self):
        a = self.s.route('/s1', ok())
        self._snap([('a.pdf', a)], '20260101T000000Z')
        bad = self.s.route('/s2', (404, {}, b'gone'))
        with self.assertRaises(raw.SnapshotFailed) as cm:
            self._snap([('a.pdf', a), ('b.pdf', bad)], '20260102T000000Z')
        self.assertEqual(raw.latest_id('src', self.tmp), '20260101T000000Z')
        self.assertEqual(raw.list_snapshots('src', self.tmp), ['20260101T000000Z'])
        self.assertFalse(any(p.name.startswith('.staging') for p in (self.tmp / 'src').iterdir()))
        rec = json.loads(cm.exception.record_path.read_text())
        self.assertEqual(rec['failures'][0]['name'], 'b.pdf')
        self.assertEqual(rec['latest_unchanged'], '20260101T000000Z')

    def test_exception_midway_keeps_latest(self):
        with self.assertRaises(raw.SnapshotFailed):
            with raw.Snapshot('src', root=self.tmp, snapshot_id='20260103T000000Z', log=lambda m: None) as s:
                s.download(web(), 'a.pdf', self.s.route('/s3', ok()))
                raise ValueError('boom')
        self.assertIsNone(raw.latest_id('src', self.tmp))
        self.assertEqual(raw.list_snapshots('src', self.tmp), [])

    def test_no_commit_is_failure(self):
        with self.assertRaises(raw.SnapshotFailed):
            with raw.Snapshot('src', root=self.tmp, snapshot_id='20260104T000000Z', log=lambda m: None) as s:
                s.download(web(), 'a.pdf', self.s.route('/s4', ok()))
        self.assertIsNone(raw.latest_id('src', self.tmp))

    def test_tampered_file_fails_integrity(self):
        with self.assertRaises(raw.SnapshotFailed):
            with raw.Snapshot('src', root=self.tmp, snapshot_id='20260105T000000Z', log=lambda m: None) as s:
                s.download(web(), 'a.pdf', self.s.route('/s5', ok()))
                s.path('a.pdf').write_bytes(b'tampered')
                s.commit(upstream_version=None, license='MIT')
        self.assertIsNone(raw.latest_id('src', self.tmp))

    def test_same_sha_hardlinked_and_manifest(self):
        a, b = self.s.route('/h1', ok()), self.s.route('/h2', ok(PDF + b'v1'))
        self._snap([('a.pdf', a), ('b.pdf', b)], '20260201T000000Z')
        self.s.route('/h2', ok(PDF + b'v2'))
        self._snap([('a.pdf', a), ('b.pdf', b)], '20260202T000000Z')
        d1, d2 = self.tmp / 'src' / '20260201T000000Z', raw.latest('src', self.tmp)
        self.assertEqual(d2.name, '20260202T000000Z')
        self.assertEqual(os.stat(d1 / 'a.pdf').st_ino, os.stat(d2 / 'a.pdf').st_ino)
        self.assertNotEqual(os.stat(d1 / 'b.pdf').st_ino, os.stat(d2 / 'b.pdf').st_ino)
        m = raw.manifest('src', root=self.tmp)
        f = {x['name']: x for x in m['files']}
        for k in ('source_id', 'snapshot_id', 'fetched_at', 'upstream_version', 'license', 'files', 'failures', 'counts'):
            self.assertIn(k, m)
        for k in ('name', 'url', 'sha256', 'bytes', 'http_status', 'content_type', 'last_modified', 'etag'):
            self.assertIn(k, f['a.pdf'])
        self.assertEqual(f['a.pdf']['linked_from'], '20260201T000000Z/a.pdf')
        self.assertEqual(m['counts']['hardlinked_same_sha'], 1)
        self.assertEqual(raw.verify('src', root=self.tmp), [])
        with self.assertRaises(PermissionError):         # 快照唯讀
            (d2 / 'b.pdf').write_bytes(b'x')

    def test_reuse_by_url_and_full(self):
        a = self.s.route('/r1', ok())
        self._snap([('files/a.bin', a)], '20260301T000000Z')
        with raw.Snapshot('src', root=self.tmp, snapshot_id='20260302T000000Z', log=lambda m: None) as s:
            self.assertTrue(s.reuse('files/a.bin', a))
            self.assertFalse(s.reuse('files/zz.bin', a))
            s.commit(upstream_version=None, license='MIT')
        self.assertEqual(self.s.hits['/r1'], 1)
        with raw.Snapshot('src', root=self.tmp, snapshot_id='20260303T000000Z', full=True, log=lambda m: None) as s:
            self.assertFalse(s.reuse('files/a.bin', a))
            s.download(web(), 'files/a.bin', a)
            s.commit(upstream_version=None, license='MIT')
        self.assertEqual(self.s.hits['/r1'], 2)

    def test_diff(self):
        a, b, c = (self.s.route(p, ok(PDF + p.encode())) for p in ('/d1', '/d2', '/d3'))
        self._snap([('a', a), ('b', b)], '20260401T000000Z')
        self.s.route('/d2', ok(PDF + b'changed'))
        self._snap([('b', b), ('c', c)], '20260402T000000Z')
        d = raw.diff('src', '20260401T000000Z', '20260402T000000Z', root=self.tmp)
        self.assertEqual((d['added'], d['removed'], [x['name'] for x in d['changed']], d['unchanged']),
                         (['c'], ['a'], ['b'], 0))
        self.assertEqual(raw.list_snapshots('src', self.tmp), ['20260401T000000Z', '20260402T000000Z'])

    def test_snapshot_never_overwritten(self):
        a = self.s.route('/o1', ok())
        self._snap([('a', a)], '20260501T000000Z')
        with self.assertRaises(FileExistsError):
            self._snap([('a', a)], '20260501T000000Z')

    # ---------- 端到端：行政院來源，一個附件 404 → 整批失敗、退出碼非 0 ----------
    def test_ey_source_all_or_nothing(self):
        from pipeline import fetch_all
        from pipeline.fetch import ey
        import re
        entries = [{'標題': f'範本{i}', '上版日期': '115-01-01', '相關檔案': f'{self.s.base}/File/A{i}'} for i in range(10)]
        body = json.dumps(entries, ensure_ascii=False).encode() + b' ' * 1000
        self.s.route('/json/190', ok(body, 'application/json'))
        self.s.route('/json/192', ok(body, 'application/json'))
        for i in range(10):
            self.s.route(f'/File/A{i}', ok(PDF + bytes([i])))
        old_url, old_re = ey.dataset_url, ey.FILE_RE
        ey.dataset_url = lambda n: f'{self.s.base}/json/{n}'
        ey.FILE_RE = re.compile(re.escape(self.s.base) + r'/File/([0-9A-Za-z]+)')
        try:
            r = fetch_all.run_fetch('ey', web(), False, root=self.tmp, log=lambda m: None)
            self.assertTrue(r['ok'])
            self.assertEqual(r['files'], 12)
            first = r['snapshot']
            time.sleep(1.1)                                  # snapshot_id 以秒為單位
            self.s.route('/File/A3', (404, {}, b'gone'))
            with self.assertRaises(raw.SnapshotFailed):
                fetch_all.run_fetch('ey', web(), True, root=self.tmp, log=lambda m: None)
            self.assertEqual(raw.latest_id('ey', self.tmp), first)
        finally:
            ey.dataset_url, ey.FILE_RE = old_url, old_re


if __name__ == '__main__':
    unittest.main(verbosity=2)
