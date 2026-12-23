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


    # ---------- 2026-12-23 新來源：授權、版本、內容不合格都要整批失敗 ----------
    def _run(self, sid):
        from pipeline import fetch_all
        return fetch_all.run_fetch(sid, web(), True, root=self.tmp, log=lambda m: None)

    @staticmethod
    def _zip(files, pad=1_100_000):
        import io, zipfile
        b = io.BytesIO()
        with zipfile.ZipFile(b, 'w') as z:
            for n, data in files.items():
                z.writestr(n, data)
            z.writestr('pad.bin', os.urandom(pad), compress_type=zipfile.ZIP_STORED)   # 達到最小大小
        return b.getvalue()

    def _hf(self, repo, files, license='cc-by-4.0', rev='a' * 40, lfs=None):
        """假 HF：API＋resolve。files: {repo 內路徑: bytes}。"""
        import urllib.parse
        from pipeline.fetch import _hf
        _hf.HF = self.s.base
        api = {'sha': rev, 'lastModified': '2025-01-01T00:00:00.000Z', 'cardData': {'license': license}, 'gated': False,
               'siblings': [{'rfilename': k} for k in files]}
        self.s.route(f'/api/datasets/{repo}', ok(json.dumps(api).encode() + b' ' * 300, 'application/json'))
        for path, data in files.items():
            h = {'X-Repo-Commit': rev}
            if lfs:
                h['X-Linked-Etag'] = '"%s"' % lfs
            self.s.route(f'/datasets/{repo}/resolve/{rev}/{urllib.parse.quote(path)}', (200, h, data))

    def tearDown_hf(self):
        from pipeline.fetch import _hf
        _hf.HF = 'https://huggingface.co'

    def test_new_hf_source_ok_then_license_change_fails(self):
        from pipeline.fetch import acord
        inner = acord.INNER
        z = self._zip({inner + n: '{"_id": "q", "text": "t"}\n' for n in acord.NEED})
        try:
            self._hf(acord.REPO, {acord.PATH: z, 'README.md': b'ACORD is licensed under CC BY 4.0 ' * 20})
            r = self._run('acord')
            self.assertTrue(r['ok'])
            m = raw.manifest('acord', root=self.tmp)
            self.assertEqual(m['upstream_version']['id'], 'a' * 40)
            self.assertEqual(m['license'], 'CC-BY-4.0')
            first = r['snapshot']
            time.sleep(1.1)
            self._hf(acord.REPO, {acord.PATH: z, 'README.md': b'x' * 300}, license='cc-by-nc-4.0')
            with self.assertRaises(raw.SnapshotFailed) as cm:
                self._run('acord')
            self.assertIn('授權', str(cm.exception.failures))
            self.assertEqual(raw.latest_id('acord', self.tmp), first)
        finally:
            self.tearDown_hf()

    def test_new_hf_source_lfs_sha_mismatch_fails(self):
        from pipeline.fetch import maud
        csvb = (','.join(maud.COLUMNS) + '\n').encode() + b'main,contract_1,"t",a,0,q,<NONE>,x,1,c\n' * 40000
        files = {p: (b'%PDF' + b'x' * 20000 if n.endswith('.pdf') else csvb) for n, p in maud.FILES.items()}
        try:
            self._hf(maud.REPO, files, lfs='b' * 64)
            with self.assertRaises(raw.SnapshotFailed) as cm:
                self._run('maud')
            self.assertIn('LFS', str(cm.exception.failures))
            self.assertIsNone(raw.latest_id('maud', self.tmp))
        finally:
            self.tearDown_hf()

    def test_ledgar_records_unconfirmed_license_and_rejects_non_parquet(self):
        from pipeline.fetch import ledgar
        readme = b'---\nlicense:\n- cc-by-4.0\n---\n' + b'x' * 1000 + b'\n### Licensing Information\n\n[More Information Needed](x)\n'
        try:
            self._hf(ledgar.REPO, {**{p: b'PAR1' + b'0' * 200_000 for p in ledgar.FILES.values()}, 'README.md': readme}, license=['cc-by-4.0'])
            self._run('ledgar')
            m = raw.manifest('ledgar', root=self.tmp)
            self.assertEqual(m['license_status'], 'unconfirmed')
            self.assertEqual(m['card_licensing_information'], 'More Information Needed')
            self.assertIn('待確認', m['license'])
            time.sleep(1.1)
            self._hf(ledgar.REPO, {**{p: b'NOPE' + b'0' * 200_000 for p in ledgar.FILES.values()}, 'README.md': readme})
            with self.assertRaises(raw.SnapshotFailed) as cm:
                self._run('ledgar')
            self.assertIn('parquet', str(cm.exception.failures))
        finally:
            self.tearDown_hf()

    def test_contractnli_license_must_be_cc_by(self):
        from pipeline.fetch import contractnli
        doc = {'documents': [{'id': 1}], 'labels': {'nda-1': {}}}
        good = {f'contract-nli/{s}.json': json.dumps(doc) for s in contractnli.SPLITS} | {'contract-nli/TERMS': 'terms'}
        old = contractnli.ZIP_URL
        try:
            contractnli.ZIP_URL = self.s.route('/cnli.zip', ok(self._zip(good | {'contract-nli/LICENSE': 'Attribution 4.0 International'}), 'application/zip'))
            self.assertTrue(self._run('contractnli')['ok'])
            self.assertEqual(raw.manifest('contractnli', root=self.tmp)['counts']['documents'], 3)
            time.sleep(1.1)
            self.s.route('/cnli.zip', ok(self._zip(good | {'contract-nli/LICENSE': 'MIT License'}), 'application/zip'))
            with self.assertRaises(raw.SnapshotFailed) as cm:
                self._run('contractnli')
            self.assertIn('Attribution 4.0', str(cm.exception.failures))
        finally:
            contractnli.ZIP_URL = old

    def test_fscbank_fields_and_license(self):
        from pipeline.fetch import _datagov, fscbank
        old = (_datagov.API, fscbank.XML_URL)
        item = ''.join(f'<{t}>{v}</{t}>' for t, v in zip(fscbank.FIELDS, ('金管會', '20200101', '金管銀法 1090000001', '廢', '全文', '', '20261216')))
        xml = lambda it: ('<?xml version="1.0" encoding="UTF-8"?><LAWS UpdateDate="20261216">' + f'<行政函釋>{it}</行政函釋>' * 400 + '</LAWS>').encode() + b' ' * 100_000
        try:
            _datagov.API = self.s.base + '/dg/{id}'
            fscbank.XML_URL = self.s.route('/bank.xml', ok(xml(item), 'text/xml'))
            meta = lambda lic: ok(json.dumps({'result': {'license': lic, 'title': 't', 'distribution': [{'resourceDownloadUrl': fscbank.XML_URL}]}}).encode() + b' ' * 300, 'application/json')
            self.s.route('/dg/135272', meta('1'))
            self.assertTrue(self._run('fscbank')['ok'])
            f = {x['name']: x for x in raw.manifest('fscbank', root=self.tmp)['files']}
            self.assertEqual((f['banking.xml']['records'], f['banking.xml']['repealed_marked'], f['banking.xml']['UpdateDate']), (400, 400, '20261216'))
            time.sleep(1.1)
            self.s.route('/bank.xml', ok(xml(item.replace('<廢止註記>廢</廢止註記>', '')), 'text/xml'))   # 少了廢止註記欄
            with self.assertRaises(raw.SnapshotFailed) as cm:
                self._run('fscbank')
            self.assertIn('欄位變了', str(cm.exception.failures))
            time.sleep(1.1)
            self.s.route('/bank.xml', ok(xml(item), 'text/xml'))
            self.s.route('/dg/135272', meta('2'))                                                         # 授權條款變了
            with self.assertRaises(raw.SnapshotFailed) as cm:
                self._run('fscbank')
            self.assertIn('授權', str(cm.exception.failures))
        finally:
            _datagov.API, fscbank.XML_URL = old

    def test_fsc_rss_items_need_dataserno(self):
        from pipeline.fetch import _datagov, fsc
        old = (_datagov.API, fsc.FEED)
        it = '<item><title>令</title><link>https://x/?dataserno=202612210001</link><pubDate>Mon, 21 Dec 2026 00:00:00 GMT</pubDate><description>d</description></item>'
        rss = lambda items: f'<?xml version="1.0" encoding="UTF-8"?><rss><channel><title>t</title>{items}</channel></rss>'.encode() + b' ' * 1000
        try:
            _datagov.API = self.s.base + '/dg/{id}'
            fsc.FEED = self.s.route('/rss', ok(rss(it * 3), 'text/xml'))
            self.s.route('/dg/10294', ok(json.dumps({'result': {'license': '1', 'distribution': [{'resourceDownloadUrl': fsc.FEED}]}}).encode() + b' ' * 300, 'application/json'))
            self.assertTrue(self._run('fsc')['ok'])
            time.sleep(1.1)
            self.s.route('/rss', ok(rss(it.replace('dataserno=', 'x=')), 'text/xml'))
            with self.assertRaises(raw.SnapshotFailed):
                self._run('fsc')
        finally:
            _datagov.API, fsc.FEED = old

    def test_offline_import_skips_sources_without_legacy(self):
        from pipeline import fetch_all
        self.assertIn('skipped', fetch_all.run_legacy('acord', root=self.tmp))

if __name__ == '__main__':
    unittest.main(verbosity=2)
