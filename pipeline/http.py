"""共用下載器 Web：禮貌間隔、只重試暫時性錯誤、內容驗收（空檔／太小／HTML 錯誤頁一律算失敗）。

設計參考：wealth-app service/prices.py 的 Web（只對連線錯誤／429／5xx 指數退避）、
量化交易書「Web 類別整個搬」與大數據書「錯誤被吞成空表」的教訓。
只用標準函式庫（urllib），任何 python3 都能跑。
"""
from __future__ import annotations

import email.utils
import hashlib
import http.client
import json
import os
import random
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

USER_AGENT = 'contract-kb/1.0 (personal legal research)'
TRANSIENT_STATUS = {429, 500, 502, 503, 504, 520, 521, 522, 523, 524}
CHUNK = 1 << 20


class FetchError(Exception):
    """下載失敗的共同父類別。url / status 方便寫進失敗清單。"""

    def __init__(self, msg: str, url: str = '', status: int | None = None, attempts: int = 0):
        super().__init__(msg)
        self.url, self.status, self.attempts = url, status, attempts


class TransientError(FetchError):
    """可能下次就好：逾時、連線錯、429、5xx、內容不完整。"""


class PermanentError(FetchError):
    """重試也沒用：4xx（429 除外）、不允許的網址。"""


class ContentError(FetchError):
    """伺服器說成功，但內容不合格（空的、太小、HTML 錯誤頁、JSON/ZIP 壞掉）。"""


@dataclass
class Response:
    url: str
    final_url: str
    status: int
    headers: dict[str, str]
    sha256: str
    bytes: int
    body: bytes | None = None          # dest=None 時才有
    path: Path | None = None           # dest 有給時寫到這裡
    redirect_headers: list[dict[str, str]] = field(default_factory=list)
    attempts: int = 1

    def header(self, name: str) -> str | None:
        return self.headers.get(name.lower())

    def json(self):
        data = self.body if self.body is not None else self.path.read_bytes()
        return json.loads(data.decode('utf-8-sig'))


class _Redirects(urllib.request.HTTPRedirectHandler):
    """記錄每一跳的標頭（HF 的 X-Linked-Etag 在 302 上）；禁止降級成 http。"""

    def __init__(self):
        self.hops: list[dict[str, str]] = []

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).scheme != 'https':
            raise PermanentError(f'重新導向到非 HTTPS：{newurl}', req.full_url, code)
        self.hops.append({k.lower(): v for k, v in headers.items()} | {':status': str(code), ':location': newurl})
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def looks_like_html(head: bytes, content_type: str) -> bool:
    if 'text/html' in (content_type or '').lower():
        return True
    h = head.lstrip(b'\xef\xbb\xbf \t\r\n').lower()
    return h.startswith(b'<!doctype html') or h.startswith(b'<html')


def validate(path_or_bytes, content_type: str, expect: str | None, min_bytes: int) -> None:
    """內容驗收。expect：None／'json'／'zip'／'text'／'binary'／'html'。失敗丟 ContentError。"""
    if isinstance(path_or_bytes, (bytes, bytearray)):
        size, head = len(path_or_bytes), bytes(path_or_bytes[:512])
        read_all = lambda: bytes(path_or_bytes)  # noqa: E731
    else:
        p = Path(path_or_bytes)
        size = p.stat().st_size
        with open(p, 'rb') as f:
            head = f.read(512)
        read_all = p.read_bytes
    if size == 0:
        raise ContentError('回應是空的（0 bytes）')
    if size < min_bytes:
        raise ContentError(f'回應太小：{size} bytes < 下限 {min_bytes}')
    if expect != 'html' and looks_like_html(head, content_type):
        raise ContentError(f'收到 HTML 頁面（可能是錯誤頁），Content-Type={content_type!r}')
    if expect == 'json':
        try:
            json.loads(read_all().decode('utf-8-sig'))
        except (ValueError, UnicodeDecodeError) as e:
            raise ContentError(f'JSON 解析失敗：{e}') from None
    elif expect == 'zip':
        if not head.startswith(b'PK'):
            raise ContentError('不是 ZIP 檔（開頭不是 PK）')
        src = path_or_bytes if not isinstance(path_or_bytes, (bytes, bytearray)) else __import__('io').BytesIO(path_or_bytes)
        try:
            with zipfile.ZipFile(src) as z:
                bad = z.testzip()
        except zipfile.BadZipFile as e:
            raise ContentError(f'ZIP 損毀：{e}') from None
        if bad:
            raise ContentError(f'ZIP 內檔案 CRC 錯誤：{bad}')
    elif expect == 'text':
        try:
            read_all().decode('utf-8-sig')
        except UnicodeDecodeError as e:
            raise ContentError(f'不是 UTF-8 文字：{e}') from None


class Web:
    """
    get(url, dest=..., expect=..., min_bytes=...) → Response
    - 每個網域至少間隔 interval 秒（含重試）
    - 只重試暫時性錯誤，指數退避 backoff*2**n + 亂數，最多 retries 次重試（預設 4）
    - 4xx（429 除外）立即 PermanentError
    - 內容驗收不過 → 也重試（政府網站常在維護時回 200＋HTML），用完次數丟 ContentError
    """

    def __init__(self, interval: float = 1.0, timeout: float = 60.0, retries: int = 4, backoff: float = 1.0,
                 max_retry_after: float = 120.0, sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic, headers: dict[str, str] | None = None,
                 allow_http: bool = False, log: Callable[[str], None] | None = None):
        self.interval, self.timeout, self.retries, self.backoff = interval, timeout, retries, backoff
        self.max_retry_after, self.sleep, self.clock = max_retry_after, sleep, clock
        self.headers = {'User-Agent': USER_AGENT, 'Accept-Encoding': 'identity'} | (headers or {})
        self.allow_http = allow_http      # 只給測試用的本機假伺服器
        self.log = log or (lambda m: None)
        self._last: dict[str, float] = {}
        self.requests = 0                 # 實際送出的請求數（含重試）

    # ---- 禮貌間隔 -------------------------------------------------------
    def _polite(self, host: str) -> None:
        last = self._last.get(host)
        if last is not None:
            wait = self.interval - (self.clock() - last)
            if wait > 0:
                self.sleep(wait)
        self._last[host] = self.clock()

    def _retry_delay(self, attempt: int, retry_after: str | None) -> float:
        if retry_after:
            try:
                return min(float(retry_after), self.max_retry_after)
            except ValueError:
                t = email.utils.parsedate_to_datetime(retry_after)
                if t is not None:
                    return min(max(t.timestamp() - time.time(), 0), self.max_retry_after)
        return self.backoff * (2 ** attempt) + random.random() * self.backoff  # noqa: S311 錯開重試時間

    # ---- 主要介面 -------------------------------------------------------
    def get(self, url: str, dest: Path | str | None = None, *, expect: str | None = None, min_bytes: int = 1,
            headers: dict[str, str] | None = None) -> Response:
        parts = urllib.parse.urlsplit(url)
        if parts.scheme != 'https' and not (self.allow_http and parts.scheme == 'http'):
            raise PermanentError(f'只允許 HTTPS：{url}', url)
        host = parts.netloc.lower()
        last_err: FetchError | None = None
        for attempt in range(self.retries + 1):
            self._polite(host)
            try:
                r = self._once(url, dest, expect, min_bytes, headers)
                r.attempts = attempt + 1
                return r
            except PermanentError as e:
                e.attempts = attempt + 1
                raise
            except (TransientError, ContentError) as e:
                e.attempts = attempt + 1
                last_err = e
                if attempt == self.retries:
                    break
                delay = self._retry_delay(attempt, getattr(e, 'retry_after', None))
                self.log(f'  ↻ 第 {attempt + 1} 次失敗（{e}），{delay:.1f} 秒後重試：{url}')
                self.sleep(delay)
        assert last_err is not None
        raise last_err

    def json(self, url: str, **kw):
        r = self.get(url, expect='json', **kw)
        return r.json(), r

    def _once(self, url, dest, expect, min_bytes, headers) -> Response:
        redirects = _Redirects()
        opener = urllib.request.build_opener(redirects)
        req = urllib.request.Request(url, headers=self.headers | (headers or {}))
        self.requests += 1
        part = None
        try:
            with opener.open(req, timeout=self.timeout) as resp:
                status = resp.status
                hdrs = {k.lower(): v for k, v in resp.headers.items()}
                if urllib.parse.urlsplit(resp.url).scheme != 'https' and not self.allow_http:
                    raise PermanentError(f'最終網址不是 HTTPS：{resp.url}', url, status)
                expected_len = hdrs.get('content-length')
                h, n = hashlib.sha256(), 0
                if dest is not None:
                    dest = Path(dest)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    part = dest.with_name(dest.name + '.part')
                    out = open(part, 'wb')
                    body = None
                else:
                    out, chunks = None, []
                try:
                    while True:
                        c = resp.read(CHUNK)
                        if not c:
                            break
                        h.update(c)
                        n += len(c)
                        out.write(c) if out else chunks.append(c)
                finally:
                    if out:
                        out.close()
                if expected_len is not None and expected_len.isdigit() and int(expected_len) != n:
                    raise TransientError(f'內容不完整：收到 {n} / 宣告 {expected_len} bytes', url, status)
                if out is None:
                    body = b''.join(chunks)
                validate(part if dest is not None else body, hdrs.get('content-type', ''), expect, min_bytes)
                if dest is not None:
                    os.replace(part, dest)
                    part = None
                return Response(url, resp.url, status, hdrs, h.hexdigest(), n, body,
                                Path(dest) if dest is not None else None, redirects.hops)
        except urllib.error.HTTPError as e:
            e.close()
            if e.code in TRANSIENT_STATUS:
                err = TransientError(f'HTTP {e.code}', url, e.code)
                err.retry_after = e.headers.get('Retry-After') if e.headers else None
                raise err from None
            msg = f'HTTP {e.code}'
            if e.code == 403 and e.headers and e.headers.get('X-RateLimit-Remaining') == '0':
                reset = e.headers.get('X-RateLimit-Reset')
                when = time.strftime('%H:%M', time.localtime(int(reset))) if reset and reset.isdigit() else '?'
                msg = f'HTTP 403：GitHub API 每小時額度用完，約 {when} 重設'
            raise PermanentError(msg, url, e.code) from None
        except ContentError as e:
            e.url = url
            raise
        except FetchError:
            raise
        except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError,
                http.client.HTTPException, OSError) as e:
            reason = getattr(e, 'reason', e)
            if isinstance(reason, PermanentError):   # 重新導向被擋
                raise reason from None
            raise TransientError(f'{type(e).__name__}: {reason}', url) from None
        finally:
            if part is not None and Path(part).exists():
                Path(part).unlink()
