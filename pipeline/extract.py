"""抽字：PDF（pypdf）／ODT／HTML／純文字 → Extracted。

- 依「檔案 sha256＋extractor_version」快取在 data/cache/extract/<sha>.<version>.json；改抽字邏輯就升版號，舊快取自然失效。
- PDF 各頁以換頁符 \\f 相接（ingest/ey.py 用 \\n）：清理層 R3 用頁界判斷「頁首頁尾的純數字行」才是頁碼。
- 抽不到字（< 50 個非空白字元）不丟掉：text='' 並在 warnings 註明「無法抽取文字（可能為掃描檔）」。
- pick_main：行政院一筆公告有多個附件時挑本文，規則沿用 ingest/ey.py（開頭含標題＞PDF＞較長），並偵測修正總說明／對照表。
"""
import hashlib
import html
import io
import json
import re
import warnings
import zipfile
from dataclasses import dataclass, field, asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / 'data' / 'cache' / 'extract'
EXTRACTOR_VERSION = 'x1'   # 抽字邏輯版本（改了就升）
MIN_CHARS = 50
NO_TEXT = '無法抽取文字（可能為掃描檔）'

__all__ = ['Extracted', 'extract', 'extract_bytes', 'pick_main', 'EXTRACTOR_VERSION', 'NO_TEXT']


@dataclass
class Extracted:
    text: str
    fmt: str                 # pdf / odt / html / text / unknown
    extractor: str           # 例：pypdf 6.16.2、odt-xml、html-strip、text
    extractor_version: str
    pages: int               # PDF 頁數；其他格式 1（無法分頁）或 0（讀不到）
    warnings: list = field(default_factory=list)


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def sniff(b, name=''):
    if b[:5] == b'%PDF-' or b[:4] == b'%PDF':
        return 'pdf'
    if b[:2] == b'PK':
        try:
            z = zipfile.ZipFile(io.BytesIO(b))
            if 'content.xml' in z.namelist():
                return 'odt'
        except zipfile.BadZipFile:
            pass
        return 'unknown'
    head = b[:2048].lstrip(b'\xef\xbb\xbf').lstrip().lower()
    if head.startswith((b'<!doctype html', b'<html')) or b'<body' in head or name.lower().endswith(('.html', '.htm')):
        return 'html'
    try:
        b[:4096].decode('utf-8')
        return 'text'
    except UnicodeDecodeError:
        pass
    if name.lower().endswith('.txt'):
        return 'text'
    return 'unknown'


def _pdf(b):
    from pypdf import PdfReader
    import pypdf
    w = []
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        r = PdfReader(io.BytesIO(b))
        pages = []
        for i, pg in enumerate(r.pages):
            try:
                pages.append(pg.extract_text() or '')
            except Exception as e:  # 單頁壞掉不影響其他頁
                pages.append('')
                w.append(f'第 {i + 1} 頁抽字失敗：{type(e).__name__}')
    return '\f'.join(pages), f'pypdf {pypdf.__version__}', len(pages), w


def _odt(b):
    x = zipfile.ZipFile(io.BytesIO(b)).read('content.xml').decode('utf-8')
    x = re.sub(r'<text:(p|h)\b[^>]*/>', '\n', x)        # 空段落
    x = re.sub(r'<text:(p|h)\b[^>]*>', '\n', x)
    x = re.sub(r'<text:line-break\s*/>', '\n', x)
    x = re.sub(r'<text:tab\s*/>', '\t', x)
    x = re.sub(r'<text:s\s*/>', ' ', x)
    x = re.sub(r'<text:s\s+text:c="(\d+)"\s*/>', lambda m: ' ' * int(m.group(1)), x)
    x = re.sub(r'<[^>]+>', '', x)
    w = []
    if 'text:list-item' in zipfile.ZipFile(io.BytesIO(b)).read('content.xml').decode('utf-8'):
        w.append('ODT 含自動編號清單，項次號碼（一、二、）不在文字內，切段可能少認項次')
    return html.unescape(x), 'odt-xml', 1, w


def _html(b):
    t = _decode(b)
    t = re.sub(r'(?is)<(script|style)\b.*?</\1>', '', t)
    t = re.sub(r'(?i)<br\s*/?>', '\n', t)
    t = re.sub(r'(?i)</?(p|div|li|tr|h[1-6]|table|section|article|blockquote)\b[^>]*>', '\n', t)
    t = re.sub(r'(?i)</t[dh]>', '\t', t)
    t = re.sub(r'<[^>]+>', '', t)
    t = html.unescape(t)
    t = re.sub(r'\n[ \t]*\n(\s*\n)+', '\n\n', t)
    return t, 'html-strip', 1, []


def _decode(b):
    for enc in ('utf-8-sig', 'cp950', 'big5hkscs', 'utf-16'):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            continue
    return b.decode('utf-8', errors='replace')


def extract_bytes(b, name=''):
    fmt = sniff(b, name)
    try:
        if fmt == 'pdf':
            text, ex, pages, w = _pdf(b)
        elif fmt == 'odt':
            text, ex, pages, w = _odt(b)
        elif fmt == 'html':
            text, ex, pages, w = _html(b)
        elif fmt == 'text':
            text, ex, pages, w = _decode(b), 'text', 1, []
        else:
            return Extracted('', 'unknown', 'none', EXTRACTOR_VERSION, 0, ['無法辨識的檔案格式'])
    except Exception as e:
        return Extracted('', fmt, 'error', EXTRACTOR_VERSION, 0, [f'抽字失敗：{type(e).__name__}: {e}'])
    if len(re.sub(r'\s', '', text)) < MIN_CHARS:
        w = w + [NO_TEXT]
        text = ''
    return Extracted(text, fmt, ex, EXTRACTOR_VERSION, pages, w)


def extract(path, cache=True):
    """抽字（含快取）。path 可以是 .bin（行政院下載檔，格式由檔頭判斷）。"""
    path = Path(path)
    b = path.read_bytes()
    key = f'{_sha(b)}.{EXTRACTOR_VERSION}.json'
    cp = CACHE / key
    if cache and cp.exists():
        return Extracted(**json.loads(cp.read_text(encoding='utf-8')))
    r = extract_bytes(b, path.name)
    if cache:
        CACHE.mkdir(parents=True, exist_ok=True)
        tmp = cp.with_suffix('.tmp')
        tmp.write_text(json.dumps(asdict(r), ensure_ascii=False), encoding='utf-8')
        tmp.replace(cp)  # 原子寫入：中途中斷不會留下半個快取
    return r


# ───────────────────────── 多附件挑選 ─────────────────────────
_REVISION = re.compile(r'修正總說明|總說明|修正對照表|對照表|修正條文對照')


def _key(title):
    return re.sub(r'[\s（）()]', '', title or '')[:10]


def pick_main(candidates, title):
    """candidates：[(key, Extracted)] 或 [(key, Extracted, filename)]；filename（選填）用來輔助判斷對照表。
    規則沿用 ingest/ey.py：跳過抽不到字者，score＝(開頭 400 字含標題前 10 字, 是 PDF, 長度)，取最大。
    回傳 (chosen, reasons)：chosen 是被選中的那個 tuple（全部抽不到字時為 None）；
    reasons＝{'scores': [...], 'skipped_no_text': [...], 'excluded_reason': str|None, 'revision_flags': {...}}。
    excluded_reason：被選中的本文開頭 300 字含「總說明／對照表」時，沿用 ey.py 的說明文字。"""
    k = _key(title)
    best, chosen = None, None
    scores, skipped, rev = [], [], {}
    for c in candidates:
        key, ex = c[0], c[1]
        fname = c[2] if len(c) > 2 else ''
        t = ex.text or ''
        is_rev = bool(_REVISION.search(re.sub(r'\s', '', t[:300]))) or bool(_REVISION.search(fname or ''))
        rev[key] = is_rev
        if len(re.sub(r'\s', '', t)) <= MIN_CHARS:
            skipped.append(key)
            continue
        sc = (k in re.sub(r'[\s（）()]', '', t[:400]), ex.fmt == 'pdf', len(t.replace('\f', '\n')))
        scores.append({'key': key, 'title_in_head': sc[0], 'is_pdf': sc[1], 'length': sc[2], 'is_revision_table': is_rev})
        if best is None or sc > best:
            best, chosen = sc, c
    why = None
    if chosen is not None:
        head = re.sub(r'\s', '', chosen[1].text[:300])
        if '總說明' in head or '對照表' in head:
            why = '官方附件為修正總說明／對照表（含修法理由與新舊條文），另一附件為舊版；現行條文須人工自對照表擷取，暫不產生規則'
    return chosen, {'scores': scores, 'skipped_no_text': skipped, 'excluded_reason': why, 'revision_flags': rev}
