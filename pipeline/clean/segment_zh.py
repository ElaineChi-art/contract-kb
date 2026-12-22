"""中文條文兩層切段（cleaning.md R1＋R2）。

R1 兩層：條／點是段，「一、」「（一）」是段內子項（parent_idx 指向所屬條）。
R2 條次判定看上下文：
   - 行首「第X條」後面緊接「之、第、及、或、至、規定、約定、、、，」等（patterns.REF_AFTER）→ 引用，不算新條。
   - 前一行沒有以句末標點（。：；」等）或空行結束，**而且**號碼不是遞增（前一條＋1，或重新起算 1）→ 不算新條，併回上一段。
   項次（一、）、款次（（一））用同一套上下文判定。

層級：part（壹貳參、或無編號的「○○應記載事項／不得記載事項」大標）> article（第N條／第N點）> item（一、）> subitem（（一））。
- item 在條底下時是條的子項；條底下出現既不是 1、也不是上一項＋1 的項次（例：第二十五條之後的「二、委託養護…範本」）
  表示已離開該條，改掛在 part／頂層。
- 第一個標題之前的文字（文件標題、公告文號）不屬於任何 Section；需要時用 preamble(full, sections) 取。

位置：char_start/char_end 是相對於「傳入的全文」（clean 後）的位置，`text == full[char_start:char_end]` 恆成立；
text 包含本身與所有子項，尾端不含空白換行。
"""
import re
from dataclasses import dataclass, field

from .patterns import ARTICLE, PART, ITEM, SUBITEM, SEC_MUST, SEC_MUST_NOT, DOC_TITLE_MIXED, DEFINITION, COMMA_AFTER, is_reference

_CONTRACT_TITLE = re.compile(r'^[^。，；：:;,]{2,40}(範本|契約書|定型化契約|約款)$')
_ANNEX_HEAD = re.compile(r'^(?:第[〇零一二三四五六七八九十百\d]{1,6}[條點])?【?(附件|附表|附錄)([一二三四五六七八九十\d]*)】?(?:[：:、\s（(].{0,30})?$')
# 公告後面附的表單／範本標題（獨立一行、沒有句讀）：之後的編號屬於表單，不是應記載／不得記載事項
_FORM_HEAD = re.compile(r'^(?![□☐■（(一二三四五六七八九十第])[^。，；：:;,]{0,45}(同意書|委託書|聲明書|切結書|申請書|確認書|範本|契約書)$')

__all__ = ['Section', 'segment_zh', 'cn2int', 'preamble', 'rule_units', 'in_annex']

LEVELS = ('part', 'article', 'item', 'subitem')
_D = {'〇': 0, '零': 0, '一': 1, '壹': 1, '二': 2, '貳': 2, '兩': 2, '三': 3, '參': 3, '叁': 3, '四': 4, '肆': 4,
      '五': 5, '伍': 5, '六': 6, '陸': 6, '七': 7, '柒': 7, '八': 8, '捌': 8, '九': 9, '玖': 9}
_U = {'十': 10, '拾': 10, '百': 100, '佰': 100, '千': 1000, '仟': 1000}
SENT_END = '。：；」』！？:;'


def cn2int(s):
    """中文數字→整數：十＝10、二十一＝21、一百零三＝103、一百十五＝115、一〇三＝103、壹拾貳＝12；阿拉伯數字直接轉。
    無法解析回 None。"""
    if s is None:
        return None
    s = re.sub(r'\s', '', str(s))
    if not s:
        return None
    if s.isdigit():
        return int(s)
    total, cur, prev_digit = 0, 0, False
    for ch in s:
        if ch in _D:
            cur = cur * 10 + _D[ch] if prev_digit else _D[ch]
            prev_digit = True
        elif ch in _U:
            total += (cur or 1) * _U[ch]
            cur, prev_digit = 0, False
        else:
            return None
    return total + cur


@dataclass
class Section:
    idx: int
    parent_idx: object  # int | None
    level: str          # part / article / item / subitem
    number_int: object  # int | None（無編號大標為 None）
    number_raw: str     # 原文編號（去空白），例：第二十一條、十一、（三）、貳、；無編號大標為 ''
    title: str
    text: str
    char_start: int
    char_end: int
    section_kind: object = None  # 'must' | 'must_not' | 'definition' | None
    flags: list = field(default_factory=list)  # 'number_jump' / 'number_dup' / 'number_back' / 'restart'


def _title(rest):
    """條名／項名：條號後面的括號標題優先（「第三條（費用繳納）」→ 費用繳納）；否則截到句末標點或換行，不硬截字數。"""
    r = rest.lstrip(' \t、')
    m = re.match(r'[（(]([^（）()\n]{1,40})[）)]', r)
    if m:
        return m.group(1).strip()
    first = r.split('\n', 1)[0]
    m = re.search('[。；：！？:;]', first)
    return (first[:m.start()] if m else first).strip()


def _match_heading(line):
    """(level, number_raw, number_int, end_of_heading_in_line) 或 None。"""
    m = ARTICLE.match(line)
    if m and not is_reference(line[m.end():]):
        raw = re.sub(r'\s', '', m.group(1)).replace('点', '點')
        level = 'article_comma' if COMMA_AFTER.match(line[m.end():]) else 'article'
        return level, raw, cn2int(m.group(2)), m.end()
    st = line.strip()
    k = re.sub(r'\s', '', line)
    m = _ANNEX_HEAD.match(st)
    if m and len(k) <= 34 and not re.search('[，。；]', st):
        return 'annex', re.sub(r'^第\S+?[條點]', '', m.group(1) + m.group(2)), cn2int(m.group(2)) if m.group(2) else None, len(line)
    m = PART.match(line)
    if m:
        return 'part', re.sub(r'\s', '', m.group(1)), cn2int(m.group(2)), m.end()
    m = ITEM.match(line)
    if m:
        return 'item', re.sub(r'\s', '', m.group(1)), cn2int(m.group(2)), m.end()
    m = SUBITEM.match(line)
    if m:
        raw = re.sub(r'\s', '', m.group(1)).replace('(', '（').replace(')', '）')
        return 'subitem', raw, cn2int(m.group(2)), m.end()
    if k and _FORM_HEAD.match(k):
        return 'form', '', None, len(line)
    if k and DOC_TITLE_MIXED.match(k):
        return 'doc_title', '', None, len(line)
    if k and (SEC_MUST_NOT.match(k) or SEC_MUST.match(k)):
        return 'part', '', None, len(line)
    return None


def _kind_of_heading(text):
    k = re.sub(r'\s', '', text)
    if '不得記載' in k and '應記載' not in k.replace('不得記載', ''):
        return 'must_not'
    if '應記載' in k:
        return 'must'
    return None


def _default_mode(title):
    if not title:
        return None
    t = re.sub(r'\s', '', title)
    if '應記載' in t:
        return 'must'
    if '不得記載' in t:
        return 'must_not'
    return None


def segment_zh(text, title=None):
    """切段。title（選填）是文件標題，用來決定應記載／不得記載的預設模式：
    標題含「應記載」→ 先視為 must，遇到「不得記載事項」大標再切 must_not；只含「不得記載」→ must_not；其餘（範本）→ None。
    沒給 title 時，若全文開頭有「○○應記載及不得記載事項」標題行，效果相同。"""
    full = text or ''
    # 逐行（含位置）
    lines, pos = [], 0
    for l in full.split('\n'):
        lines.append((pos, l))
        pos += len(l) + 1

    mode = _default_mode(title)
    secs = []            # Section（char_end 稍後算）
    open_ = {}           # level -> idx of currently open section
    last_num = {}        # key (parent_idx, level) -> last number
    last_article = None  # 上一個被接受的條號（跨 part 連續計算，重新起算 1 也接受）
    prev_line_end = ''   # 前一個非空行的最後一個字元
    prev_blank = True
    inline = None        # 句中清單：(所屬段 idx, 外層上一個號碼, 清單上一個號碼)。「下列情形之一：」後重新從一、起算的項＝該段的子項

    def parent_for(level):
        if level == 'part':
            return None
        if level == 'article':
            return open_.get('part')
        if level == 'item':
            return open_.get('article', open_.get('part'))
        return open_.get('item', open_.get('article', open_.get('part')))

    def close_from(level):
        i = LEVELS.index(level)
        for lv in LEVELS[i:]:
            open_.pop(lv, None)

    for ln, (start, line) in enumerate(lines):
        if not line.strip():
            prev_blank = True
            continue
        h = _match_heading(line)
        accepted = False
        if h and h[0] == 'item' and mode is None and _CONTRACT_TITLE.match(line[h[3]:].strip()):
            # 範本裡「一、委託養護（長期照護）定型化契約（定有期限）範本」是子契約的名稱，不是項次：升為 part
            h = ('part',) + h[1:]
        if h:
            level, raw, num, hend = h
            sentence_ok = prev_blank or (prev_line_end != '' and prev_line_end in SENT_END)
            if level == 'doc_title':
                if mode is None:
                    mode = 'must'
                h = None
            elif level == 'form':        # 只在應記載／不得記載事項、且已有條文之後才算附件開始；範本裡的契約名稱照舊
                accepted = mode is not None and bool(secs)
                h = (('annex',) + h[1:]) if accepted else None
            elif level in ('part', 'annex'):
                accepted = True
            elif level in ('article', 'article_comma'):
                seq_ok = num is not None and (last_article is None and num == 1 or last_article is not None and num in (last_article + 1, 1))
                back_or_dup = num is not None and last_article is not None and num <= last_article and num != 1
                if level == 'article_comma':  # 「第X條、」：只有遞增且前一行句末結束才算條次
                    accepted = seq_ok and sentence_ok
                else:
                    # R2：句末結束或號碼遞增才算新條；號碼倒退／重複（非重新起算）一律視為引用或表頭重複，併回上一段
                    accepted = (sentence_ok or seq_ok) and not back_or_dup
                h = (('article',) + h[1:]) if accepted else h
                if not accepted:
                    _absorb(secs, open_, f'absorbed:{raw}')
            elif level == 'item' and inline and num is not None and num == inline[2] + 1 and (
                    num != inline[1] + 1 or (inline[3] and line.rstrip()[-1:] in '。；')):
                # 句中清單的下一項；號碼同時也可能是外層下一項時，看句型：清單項是整句（。；結尾）、外層是標題行
                h = ('subitem',) + h[1:]
                accepted = True
            else:
                if level == 'item' and inline:
                    inline = None                 # 回到外層編號
                par = parent_for(level)
                if (level == 'item' and num == 1 and prev_line_end in ('：', ':') and not prev_blank and 'item' in open_
                        and (open_.get('article') is None or secs[open_['item']].parent_idx != open_.get('article'))
                        and last_num.get((secs[open_['item']].parent_idx, 'item'), 0) >= 1):
                    inline = (open_['item'], last_num[(secs[open_['item']].parent_idx, 'item')], 0, line.rstrip()[-1:] in '。；')
                    h = ('subitem',) + h[1:]
                    accepted = True
                # 條底下的項：只有 1 或上一項＋1 才算該條的子項，否則離開該條
                if level == 'item' and 'article' in open_ and not accepted:
                    ln_ = last_num.get((open_['article'], 'item'))
                    if not (num == 1 or (ln_ is not None and num == ln_ + 1)):
                        if sentence_ok:
                            open_.pop('article', None); open_.pop('item', None); open_.pop('subitem', None)
                            par = parent_for(level)
                        else:
                            h = None
                if h and not accepted:
                    ln_ = last_num.get((par, level))
                    seq_ok = num is not None and (num == 1 or (ln_ is not None and num == ln_ + 1))
                    accepted = sentence_ok or seq_ok
                if not accepted:
                    _absorb(secs, open_, f'absorbed:{raw}')
        if h and accepted:
            level, raw, num, hend = h
            annex = level == 'annex'
            if annex:  # 附件：當成 part（無應記載／不得記載屬性），關閉前面所有層級，之後的項次不再算規則
                level = 'part'
            if level == 'part':
                close_from('part')
                par = None
                inline = None
            elif inline and level == 'subitem' and raw.endswith('、'):
                close_from('subitem')
                par = inline[0]
                inline = (inline[0], inline[1], num, inline[3])
            else:
                close_from(level)
                par = parent_for(level)
            # 編號旗標
            flags = []
            key = (par, level) if level != 'article' else ('article',)
            prevn = last_article if level == 'article' else last_num.get(key)
            if num is not None and prevn is not None:
                if num == prevn:
                    flags.append('number_dup')
                elif num == 1 and prevn != 0:
                    flags.append('restart')
                elif num < prevn:
                    flags.append('number_back')
                elif num > prevn + 1:
                    flags.append('number_jump')
            if num is not None:
                if level == 'article':
                    last_article = num
                else:
                    last_num[key] = num
            if annex:
                ttl = re.sub(r'^[：:、\s]+', '', line.strip()[len(raw):]).strip()
            else:
                ttl = _title(line[hend:]) if raw else re.sub(r'\s', '', line).rstrip(':：')
            # section_kind：part 由大標決定並更新模式；直接掛在 part／頂層的條、項取當下模式，
            # 再看本身是否以「不得記載／不得約定」開頭（沿用 structure.py）或是定義條；更深的子項繼承所屬條／項。
            if annex:
                kind = mode = None
            elif level == 'part':
                kind = _kind_of_heading(line) or mode
                mode = kind
            elif par is not None and secs[par].level != 'part':
                kind = secs[par].section_kind
            else:
                kind = mode
                body = re.sub(r'\s', '', line[hend:])
                if body.startswith(('不得記載', '不得約定')):
                    kind = 'must_not'
                elif DEFINITION.match(ttl or ''):
                    kind = 'definition'
            if annex:
                flags.append('annex')
            s = Section(idx=len(secs), parent_idx=par, level=level, number_int=num, number_raw=raw, title=ttl,
                        text='', char_start=start + (len(line) - len(line.lstrip(' \t\u3000'))), char_end=-1,
                        section_kind=kind, flags=flags)
            secs.append(s)
            open_[level] = s.idx
        prev_blank = False
        prev_line_end = line.rstrip()[-1:] if line.strip() else ''

    # char_end：下一個「不是自己後代」的 Section 開始處；尾端去空白
    n = len(secs)
    ends = [len(full)] * n
    stack = []
    for s in secs:
        while stack and not _is_desc(secs, s.idx, stack[-1]):
            ends[stack.pop()] = s.char_start
        stack.append(s.idx)
    for s in secs:
        e = ends[s.idx]
        while e > s.char_start and full[e - 1].isspace():
            e -= 1
        s.char_end = e
        s.text = full[s.char_start:e]
    return secs


def _absorb(secs, open_, flag):
    """被否決的標題候選記在吸收它的那一段上，供品質報告列出（人工可複核）。"""
    for lv in reversed(LEVELS):
        if lv in open_:
            secs[open_[lv]].flags.append(flag)
            return


def _is_desc(secs, i, anc):
    p = secs[i].parent_idx
    while p is not None:
        if p == anc:
            return True
        p = secs[p].parent_idx
    return False


def preamble(full, sections):
    """第一個 Section 之前的文字（文件標題、公告文號等）。"""
    return (full[:sections[0].char_start] if sections else full).strip()


def in_annex(sections, s):
    """s 是否位在「附件／附表／附錄」大標底下（附件的項次不是規則）。"""
    p = s.parent_idx
    while p is not None:
        if sections[p].level == 'part' and ('annex' in sections[p].flags or sections[p].number_raw.startswith(('附件', '附表', '附錄'))):
            return True
        p = sections[p].parent_idx
    return False


def rule_units(sections, include_annex=False):
    """應記載／不得記載事項的「一條規則」單位：有條／點的文件取條／點；否則取直接掛在 part 或頂層的項（一、）；
    都沒有時，取有應記載／不得記載屬性、且大標底下有內文的 part（整份只有一段的公告）。不含子項。
    預設排除附件底下的項次（include_annex=True 可取回，供報表統計）。"""
    arts = [s for s in sections if s.level == 'article']
    if arts:
        return arts
    items = [s for s in sections if s.level == 'item' and (s.parent_idx is None or sections[s.parent_idx].level == 'part')
             and (include_annex or not in_annex(sections, s))]
    if items:
        return items
    # 整份只有一段沒有編號的條文（例：電影片映演業禁止攜帶外食定型化契約不得記載事項）：大標底下的內文就是一條規則
    return [s for s in sections if s.level == 'part' and s.section_kind in ('must', 'must_not') and '\n' in s.text.strip()]
