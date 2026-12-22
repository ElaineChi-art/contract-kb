"""英文來源的清理：CUAD 全文（R11）與 Common Paper markdown（R7、R8）。

CUAD（R11）
- 壓縮多重空行（3 行以上空行 → 1 行空行）、去頁碼行（Page N／Page N of M／-N-／純數字／A-N）、去 EDGAR「Source: 公司, 表格, 日期」頁尾。
- 保留機密遮蔽標記 [***]（語意標記，不是雜訊）。
- 回傳 OffsetMap：原文位置 ↔ clean 位置。CUAD 律師標註的 answer_start 對的是原文；
  map_span(start, end) 換算到 clean 文字，並回報這段標註是否跨過被刪的內容（exact=False 時應以原文為準）。
  做法建議（docs/clean_report.md 有實測）：標註與引用一律對原文；clean 只供搜尋，命中後用 to_orig 換回原文位置。

Common Paper（R7、R8）
- R7 去 <span …>、</span>、<label>、**、行首 #；不改連結與核取方塊。
- R8 標題拆成 level／number／title_text：parse_commonpaper(md) -> list[Section]（Section 與中文切段共用）。
"""
import bisect
import html
import re
from dataclasses import dataclass, field

from .segment_zh import Section
from .zh import CleanResult

__all__ = ['OffsetMap', 'CuadClean', 'clean_cuad', 'clean_commonpaper', 'parse_commonpaper']


# ───────────────────────── 位置對照 ─────────────────────────
class OffsetMap:
    """由一串不重疊的編輯 (orig_start, orig_end, replacement) 建立。原文 [a,b) 換成 replacement。"""

    def __init__(self, edits, orig_len):
        self.edits = sorted(edits)
        self.orig_len = orig_len
        self._o_starts = [e[0] for e in self.edits]
        self._c_starts = []
        delta = 0
        for a, b, r in self.edits:
            self._c_starts.append(a + delta)
            delta += len(r) - (b - a)
        self.delta = delta

    def to_clean(self, o):
        """原文位置 → clean 位置；落在被刪除／取代的區間內時，對到取代文字的起點。"""
        i = bisect.bisect_right(self._o_starts, o) - 1
        if i < 0:
            return o
        a, b, r = self.edits[i]
        if o < b:
            return self._c_starts[i] + (min(o - a, len(r)))
        return self._c_starts[i] + len(r) + (o - b)

    def to_orig(self, c):
        """clean 位置 → 原文位置（落在取代文字內時對到被取代區間的起點）。"""
        i = bisect.bisect_right(self._c_starts, c) - 1
        if i < 0:
            return c
        a, b, r = self.edits[i]
        cs = self._c_starts[i]
        if c < cs + len(r):
            return a
        return b + (c - cs - len(r))

    def touches_edit(self, o_start, o_end):
        """原文 [o_start, o_end) 是否與任何編輯區間重疊（含碰到被刪的換行）。"""
        i = bisect.bisect_left(self._o_starts, o_end)
        for a, b, _ in self.edits[max(0, i - 2):i + 1]:
            if a < o_end and o_start < b:
                return True
        return False

    def map_span(self, start, end):
        """(clean_start, clean_end, exact)：exact＝這段標註沒有跨過任何編輯，clean[cs:ce] 與原文逐字相同。"""
        return self.to_clean(start), self.to_clean(end), not self.touches_edit(start, end)


@dataclass
class CuadClean:
    text: str
    hits: dict
    offsets: OffsetMap = field(repr=False)


# ───────────────────────── CUAD（R11） ─────────────────────────
_SOURCE = re.compile(r'^\s*Source:\s+.+?,\s*[^,\n]{1,40},\s*\d{1,2}/\d{1,2}/\d{4}\s*$')  # 例：Source: BLOOM ENERGY CORP, DRS/A (on S-1), 3/21/2018
_PAGE_EN = re.compile(r'^\s*(?:Page\s+\d{1,3}(?:\s+of\s+\d{1,3})?|-\s*\d{1,3}\s*-|\d{1,3}|[A-Z]-\d{1,3})\s*$', re.I)
_BLANK = re.compile(r'^\s*$')


def clean_cuad(text):
    """R11：一次掃描決定要刪的行，再把「兩個內容行之間的空白／頁碼／Source 行」換成 '\\n'（原本沒有空行）或 '\\n\\n'（原本有空行）。
    命中數：R11_source_footer（刪掉的 Source 行）、R11_page_number（刪掉的頁碼行）、R11_blank_lines（被壓縮的多重空行段）。"""
    hits = {'R11_source_footer': 0, 'R11_page_number': 0, 'R11_blank_lines': 0}
    lines = text.split('\n')
    starts, p = [], 0
    for l in lines:
        starts.append(p)
        p += len(l) + 1
    kind = []
    for l in lines:
        if _BLANK.match(l):
            kind.append('blank')
        elif _SOURCE.match(l):
            kind.append('source')
        elif _PAGE_EN.match(l):
            kind.append('page')
        else:
            kind.append('content')
    edits = []
    i, n = 0, len(lines)
    while i < n:
        if kind[i] == 'content':
            i += 1
            continue
        j = i
        while j < n and kind[j] != 'content':
            j += 1
        run = kind[i:j]
        removed = run.count('source') + run.count('page')
        blanks = run.count('blank')
        if removed == 0 and blanks <= 1:
            i = j
            continue
        # 編輯區：前一個內容行行尾的 \n 起，到下一個內容行開頭（或全文結尾）
        a = starts[i] - 1 if i > 0 else 0
        b = starts[j] - 1 if j < n else len(text)
        if j < n and i > 0:
            rep = '\n' if blanks else ''
        elif j < n:      # 全文開頭的空白／頁碼
            rep = ''
            b = starts[j]
        else:            # 全文結尾
            rep = ''
        if text[a:b] != rep:
            edits.append((a, b, rep))
            hits['R11_source_footer'] += run.count('source')
            hits['R11_page_number'] += run.count('page')
            hits['R11_blank_lines'] += int(blanks >= 2)
        i = j
    out, last = [], 0
    for a, b, r in edits:
        out.append(text[last:a]); out.append(r); last = b
    out.append(text[last:])
    return CuadClean(''.join(out), hits, OffsetMap(edits, len(text)))


# ───────────────────────── Common Paper（R7、R8） ─────────────────────────
_SPAN_OPEN = re.compile(r'<span\b[^>]*>')
_SPAN_CLOSE = re.compile(r'</span>')
_LABEL = re.compile(r'</?label\b[^>]*>')
_BOLD = re.compile(r'\*\*')
_HASH = re.compile(r'^(#{1,6})\s+')
_TITLE_SPAN = re.compile(r'<span class="header_[23]"[^>]*>\s*(.+?)\s*</span>')
_TITLE_BOLD = re.compile(r'^\*\*"?(.+?)"?\*\*')
_LIST = re.compile(r'^( *)(\d+|[a-z]|[ivx]+)\.\s+')


def _clean_cp_line(line, hits):
    t, k = _SPAN_OPEN.subn('', line); hits['R7_span'] += k
    t, k = _SPAN_CLOSE.subn('', t)
    t, k = _LABEL.subn('', t); hits['R7_label'] += k
    t, k = _BOLD.subn('', t); hits['R7_bold'] += k
    t, k = _HASH.subn('', t); hits['R7_heading_hash'] += k
    u = html.unescape(t)
    hits['R7_html_entity'] += int(u != t)
    return u


def clean_commonpaper(md):
    """逐行去標記（保留行數與縮排，方便 parse_commonpaper 對位置）。"""
    hits = {'R7_span': 0, 'R7_label': 0, 'R7_bold': 0, 'R7_heading_hash': 0, 'R7_html_entity': 0}
    out = [_clean_cp_line(l, hits) for l in md.replace('\r\n', '\n').split('\n')]
    return CleanResult('\n'.join(out), hits)


def _num_of(tok):
    if tok.isdigit():
        return int(tok)
    if re.fullmatch(r'[ivx]+', tok) and tok not in ('i', 'v', 'x') or tok in ('ii', 'iii'):
        vals = {'i': 1, 'v': 5, 'x': 10}
        tot = 0
        for a, b in zip(tok, tok[1:] + ' '):
            tot += -vals[a] if b != ' ' and vals.get(b, 0) > vals[a] else vals[a]
        return tot
    return ord(tok) - 96 if len(tok) == 1 else None


def parse_commonpaper(md):
    """R8：把 Common Paper markdown 切成 Section；char_start/char_end 對應 clean_commonpaper(md).text。
    - ##／### 標題 → level 'part'（# 第一層是文件名稱，不成段，屬 preamble）
    - 縮排 0／4／8 格的編號清單 → 'article'／'item'／'subitem'；number_raw 是路徑（例：5.3.a），number_int 是最後一層
    - title：header_2／header_3 span 或行首 **粗體** 的文字，只取標題、不帶正文（R7 修正「標題被截到 120 字混進正文」）"""
    md = md.replace('\r\n', '\n')
    hits = {'R7_span': 0, 'R7_label': 0, 'R7_bold': 0, 'R7_heading_hash': 0, 'R7_html_entity': 0}
    raw_lines = md.split('\n')
    clean_lines = [_clean_cp_line(l, hits) for l in raw_lines]
    full = '\n'.join(clean_lines)
    secs, path, open_ = [], [], {}
    pos = 0
    levels = ('part', 'article', 'item', 'subitem')
    for raw, cl in zip(raw_lines, clean_lines):
        start = pos
        pos += len(cl) + 1
        mh = _HASH.match(raw)
        if mh:
            if len(mh.group(1)) == 1:
                continue
            open_ = {}
            path = []
            ttl = cl.strip()
            secs.append(Section(len(secs), None, 'part', None, '', ttl, '', start, -1,
                                'definition' if ttl.lower().startswith('definition') else None, []))
            open_['part'] = secs[-1].idx
            continue
        ml = _LIST.match(raw)
        if not ml:
            continue
        depth = min(len(ml.group(1)) // 4, 2)
        tok = ml.group(2)
        level = levels[1 + depth]
        path = path[:depth] + [tok]
        for lv in levels[1 + depth:]:
            open_.pop(lv, None)
        par = None
        for lv in reversed(levels[:1 + depth]):
            if lv in open_:
                par = open_[lv]
                break
        body = raw[ml.end():]
        mt = _TITLE_SPAN.match(body) or _TITLE_BOLD.match(body)
        ttl = _clean_cp_line(mt.group(1), dict.fromkeys(hits, 0)).strip().rstrip('.:').strip() if mt else ''
        ind = len(cl) - len(cl.lstrip(' '))
        kind = 'definition' if ttl.lower().startswith('definition') else None
        secs.append(Section(len(secs), par, level, _num_of(tok), '.'.join(path), ttl, '', start + ind, -1, kind, []))
        open_[level] = secs[-1].idx
    _finalize(full, secs)
    return secs


def _finalize(full, secs):
    ends = [len(full)] * len(secs)
    stack = []

    def is_desc(i, anc):
        p = secs[i].parent_idx
        while p is not None:
            if p == anc:
                return True
            p = secs[p].parent_idx
        return False
    for s in secs:
        while stack and not is_desc(s.idx, stack[-1]):
            ends[stack.pop()] = s.char_start
        stack.append(s.idx)
    for s in secs:
        e = ends[s.idx]
        while e > s.char_start and full[e - 1].isspace():
            e -= 1
        s.char_end = e
        s.text = full[s.char_start:e]
