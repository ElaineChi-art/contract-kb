"""中文正文清理規則（cleaning.md §3.3 R3–R6、R12）。

設計原則
- 每條規則是具名函式 `rule(text) -> (new_text, hits:int)`，`clean_zh` 依固定順序（RULES）套用，回傳每條規則的命中數。
- 保守：寧可少改，不可改壞條文意思。數字、金額、日期、條號、括號內容不會被刪（test_clean.py 有逐字比對的不變量測試）。
- 不改 raw；這裡只產生 clean 版本供搜尋與比對，引用時仍用原文。

順序（固定，改順序會改變命中數）：
  R0  換行與行尾空白正規化（\\r\\n→\\n、行尾空白、3 行以上空行→1 行空行）
  R6a 字元白名單正規化（全形英數→半形、全形空白/NBSP→空白、相容字→標準字、PUA 勾選框→□、零寬與控制字元刪除）
  R3  去頁碼行（第N頁／共M頁、-N-、N/M、純數字頁碼；純數字只在「頁界」或「遞增頁碼鏈」上才刪）
  R5  只刪中文字（含全形中文標點）之間的「單一」空白；英數旁、兩格以上的版面空白不動
  R4b 黏在上一句句末的條號標題斷行（「…處理。第二十八條（旅客終止契約後之回程安排）」）
  R4  接回中文硬斷行（下一行是條號／項次／章節大標時不接；前一行太短像標題或表格欄位時不接）
  R6b 中文語境的半形標點轉全形（內容含中文的 ( ) 成對轉（）；中文字之間的 , : ; 轉，：；）
"""
import re
import unicodedata
from dataclasses import dataclass, field

from .patterns import CJK, heading_kind

__all__ = ['CleanResult', 'clean_zh', 'RULES', 'is_deleted', 'clean_law', 'join_decision',
           'r0_normalize_newlines', 'r6a_charset', 'r3_page_numbers', 'r5_cjk_spaces', 'r4b_inline_headings', 'r4_join_hard_wraps',
           'r6b_zh_punct', 'r12_law_strip']


@dataclass
class CleanResult:
    text: str
    hits: dict = field(default_factory=dict)   # rule_name -> 命中次數
    stats: dict = field(default_factory=dict)  # 規則的附帶統計，例：R4 不接的理由分布 {'R4_kept': {...}, 'line_width': W}


# ───────────────────────── R0 ─────────────────────────
def r0_normalize_newlines(text):
    """\\r\\n、\\r → \\n；去行尾空白；3 行以上連續空行壓成 1 行空行。保留換頁符 \\f 給 R3 判斷頁界。"""
    n = 0
    t = text.replace('\r\n', '\n').replace('\r', '\n')
    t, k = re.subn(r'[ \t\u00a0\u3000]+(?=\n|\f|$)', '', t)
    n += k
    t, k = re.subn(r'\n[ \t]*\n(?:[ \t]*\n)+', '\n\n', t)
    n += k
    return t, n


# ───────────────────────── R6a ─────────────────────────
# PUA：實測 contract-kb 出現的 6 個碼點（11 份文件），依上下文判定；其他 PUA 不動，交給 quality 報告人工看。
PUA_MAP = {
    '\uf098': '●',  # 2026-12-22 對照原 PDF 渲染確認：國內固定航線載客船舶乘客運送範本附件「●上開物品共計」
    '\uf06f': '□',  # Wingdings 'o'＝空心方框，出現在「由甲方以現金…／由乙方派員…」選項前
    '\uf0a3': '□',  # 出現在「(一)單純郵輪國外旅遊行程」等選項前
    '\ue09d': '□',  # 出現在「頭期款／分期付款」選項前
    '\uf0a8': '□',  # Wingdings 0xA8 方框
    '\uf0fe': '☑',  # Wingdings 0xFE 打勾方框
    '\uf0fd': '☒',  # Wingdings 0xFD 打叉方框
    '\uf0fc': '✓',  # Wingdings 0xFC 勾
    '\uf0d6': '√',  # Symbol 0xD6＝√，出現在「適用者請打 √」
    '\uf020': ' ',  # Symbol/Wingdings 字型的空白
}
_FW_ALNUM = {c: c - 0xFEE0 for c in list(range(0xFF10, 0xFF1A)) + list(range(0xFF21, 0xFF3B)) + list(range(0xFF41, 0xFF5B))}
_DROP = dict.fromkeys([0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF, 0x00AD] + [c for c in range(0x20) if c not in (9, 10, 12)] + [0x7F])
_SPACE = {0x3000: ' ', 0x00A0: ' ', 0x2002: ' ', 0x2003: ' ', 0x2009: ' ', 0x202F: ' '}


def _compat(ch):
    """CJK 相容表意字（U+F900–FAFF、U+2F800–2FA1F）與康熙部首（U+2F00–2FD5）→ 標準字；只在結果是單一中文字時才換。"""
    o = ord(ch)
    if 0xF900 <= o <= 0xFAFF or 0x2F800 <= o <= 0x2FA1F:
        r = unicodedata.normalize('NFC', ch)
    elif 0x2F00 <= o <= 0x2FD5 or 0x2E80 <= o <= 0x2EF3:
        r = unicodedata.normalize('NFKC', ch)
    else:
        return None
    return r if len(r) == 1 and r != ch and re.match(f'[{CJK}]', r) else None


def r6a_charset(text):
    """字元白名單正規化。不做整段 NFKC（NFKC 會把「，：（）」都轉半形，見 cleaning.md C11）。"""
    n = 0
    out = []
    for ch in text:
        o = ord(ch)
        if o in _FW_ALNUM:
            out.append(chr(_FW_ALNUM[o])); n += 1
        elif o in _SPACE:
            out.append(_SPACE[o]); n += 1
        elif o in _DROP:
            n += 1
        elif ch in PUA_MAP:
            out.append(PUA_MAP[ch]); n += 1
        else:
            r = _compat(ch)
            if r:
                out.append(r); n += 1
            else:
                out.append(ch)
    return ''.join(out), n


# ───────────────────────── R3 ─────────────────────────
_PAGE_LINE = re.compile(
    r'(第\s*[\d一二三四五六七八九十百]+\s*頁\s*(?:[，,、/／]?\s*共\s*\d+\s*頁)?'
    r'|共\s*\d+\s*頁\s*[，,、]?\s*第\s*\d+\s*頁'
    r'|[-－—–]\s*\d{1,3}\s*[-－—–]'
    r'|\d{1,3}\s*[/／]\s*\d{1,3}'
    r'|(?:Page|PAGE|頁次|頁)\s*[:：]?\s*\d{1,3}(?:\s*(?:of|/)\s*\d{1,3})?)')
_BARE = re.compile(r'\d{1,3}')


def _page_like(s):
    s = s.strip(' \t')
    if not s:
        return False
    if _PAGE_LINE.fullmatch(s):
        m = re.fullmatch(r'(\d{1,3})\s*[/／]\s*(\d{1,3})', s)
        return not m or int(m.group(1)) <= int(m.group(2))
    return False


_TABLE_HEAD = re.compile(r'^\s*項\s*次')


def _bare_page_numbers(lines, min_gap=15, table_window=100):
    """沒有 \f 頁界時（例如直接從 kb.sqlite 拿段落文字）的退路：純數字行要構成「遞增頁碼對」——
    n 之後至少隔 min_gap 行出現 n+1——才當頁碼。保守起見：
    - 表格裡相鄰的 1、2、3 不會被誤刪（距離不足 min_gap 行）；
    - 「項次」表頭之後 table_window 行內的純數字一律不刪（現況確認書的項次欄，實測是頁碼誤判的主要來源）。
    以行政院 182 份實測，對照 \f 頁界判定：刪對 1,040 行、誤刪 18 行（都在項次表格）、漏刪 33 行；所以正式管線一律用 \f。"""
    tab = [i for i, l in enumerate(lines) if _TABLE_HEAD.match(l)]
    cand = [(i, int(l.strip())) for i, l in enumerate(lines)
            if _BARE.fullmatch(l.strip(' \t')) and not any(0 < i - t <= table_window for t in tab)]
    hit = set()
    for a in range(len(cand)):
        i, v = cand[a]
        for b in range(a + 1, len(cand)):
            j, w = cand[b]
            if w == v + 1 and j - i >= min_gap:
                hit.add(i); hit.add(j)
                break
    return hit


def r3_page_numbers(text):
    """去頁碼行，以及頁碼行前後夾帶的空行（頁界不是段落界線）。命中數＝刪除的頁碼行數。"""
    if '\f' in text:
        pages = text.split('\f')
        drop_lines = []
        for pi, pg in enumerate(pages):
            ls = pg.split('\n')
            nz = [k for k, l in enumerate(ls) if l.strip()]
            edge = set(nz[:2] + nz[-2:])  # 每頁前兩個、後兩個非空行才可能是頁首頁尾
            drop = set()
            for k in nz:
                s = ls[k].strip(' \t')
                if _page_like(s) or (k in edge and _BARE.fullmatch(s) and int(s) <= len(pages) + 5):
                    drop.add(k)
            drop_lines.append(drop)
        lines, kill = [], set()
        for pi, pg in enumerate(pages):
            for k, l in enumerate(pg.split('\n')):
                if k in drop_lines[pi]:
                    kill.add(len(lines))
                lines.append(l)
    else:
        lines = text.split('\n')
        kill = {i for i, l in enumerate(lines) if _page_like(l)} | _bare_page_numbers(lines)
    if not kill:
        return text.replace('\f', '\n'), 0
    # 頁碼行與其緊鄰的空行一起移除（前後各自吃掉連續空行），兩側文字以單一換行相接
    keep = [True] * len(lines)
    for i in kill:
        keep[i] = False
        j = i - 1
        while j >= 0 and not lines[j].strip() and j not in kill:
            keep[j] = False; j -= 1
        j = i + 1
        while j < len(lines) and not lines[j].strip() and j not in kill:
            keep[j] = False; j += 1
    out = '\n'.join(l for l, k in zip(lines, keep) if k)
    return out, len(kill)


# ───────────────────────── R5 ─────────────────────────
_ZH_L = f'[{CJK}，。、；：！？）」』】〕]'   # 空白左邊
_ZH_R = f'[{CJK}，。、；：！？（「『【〔）」』]'  # 空白右邊
_R5 = re.compile(f'(?<={_ZH_L}) (?={_ZH_R})|(?<=[（「『【〔]) (?={_ZH_R})')
_HEAD_GAP = re.compile(rf'^([ \t]*(?:第[ \t]*[〇零一二三四五六七八九十百千兩\d][〇零一二三四五六七八九十百千兩\d \t]*?[ \t]*[條點]|[壹貳參叁肆伍陸柒捌玖拾]+[ \t]*、))([ \t]+)')


def r5_cjk_spaces(text):
    """只刪「單一」空白，且兩側都是中文字或全形中文標點（例：「行車時刻表 或尖」「五 、 乘 客」）。
    - 英數旁的空白不動（「新臺幣 5,000 元」「第 2 頁」）。
    - 兩格以上的空白不動（表格欄位、版面對齊，如「甲方     乙方」）。
    - 條號標題後面的分隔空白保留（「第一條 契約審閱期」不會變成「第一條契約審閱期」），但條號內部的空白會刪（「第 十 一 條」→「第十一條」）。"""
    n = 0
    out = []
    for line in text.split('\n'):
        m = _HEAD_GAP.match(line)
        if m:
            head, gap, rest = m.group(1), m.group(2), line[m.end():]
            h2, k1 = re.subn(r'(?<=[第〇零一二三四五六七八九十百千兩壹貳參叁肆伍陸柒捌玖拾]) (?=[〇零一二三四五六七八九十百千兩條點、])', '', head)
            r2, k2 = _R5.subn('', rest)
            out.append(h2 + gap + r2); n += k1 + k2
        else:
            l2, k = _R5.subn('', line)
            out.append(l2); n += k
    return '\n'.join(out), n


# ───────────────────────── R4b ─────────────────────────
_INLINE_HEAD = re.compile(r'(?<=[。；])[ \t]*(?=第[〇零一二三四五六七八九十百千兩\d]{1,8}[條點][（(][^（）()\n]{1,30}[）)][ \t]*(?:\n|$))')


def r4b_inline_headings(text):
    """PDF 抽字把條號標題黏在上一句句末：「…協助甲方處理。第二十八條（旅客終止契約後之回程安排）⏎」→ 在條號前斷行。
    只在「句末標點＋第N條＋（括號條名）＋行尾」時才斷，引用（「依第五條（…）規定」）不會符合。命中數＝新增的換行數。"""
    return _INLINE_HEAD.subn('\n', text)


# ───────────────────────── R4 ─────────────────────────
_END_JOIN = re.compile(f'[{CJK}，、]$')    # 前一行結尾：中文字或句中標點（句末標點、右括號不接）
_START_JOIN = re.compile(f'^[{CJK}（「『]')  # 下一行開頭：中文字或左括號


def _vis(s):
    return sum(1 for c in s if not c.isspace())


def _line_width(lines):
    """估計這份文件的版心寬（以非空白字元數）：非空行長度的第 80 百分位。"""
    ls = sorted(_vis(l) for l in lines if _vis(l) >= 6)
    if not ls:
        return 0
    return ls[min(len(ls) - 1, int(len(ls) * 0.8))]


def r4_decisions(text):
    """R4 對這段文字每一個「中文接中文」換行的判斷分布（不改文字）；clean_zh 用它把不接的理由記進 stats。"""
    import collections
    lines = text.split('\n')
    W = _line_width(lines)
    c = collections.Counter(join_decision(a, b, W) for a, b in zip(lines, lines[1:]))
    c.pop('not_cjk_wrap', None)
    return dict(c), W


def r4_join_hard_wraps(text):
    """接回 PDF 硬斷行：前一行以中文字（或「，、」）結尾、下一行以中文字開頭，就刪掉中間的 \\n。不接的情況：
    - 下一行是條號（非引用）、項次、款次、壹貳參、無編號章節大標、附件開頭（heading_kind 不為 None）
    - 前一行是沒寫滿版心的條號／項次標題行（「第五點 海外旅遊學習活動之費用及給付方式」）
    - 前一行太短（< 版心 55%），像標題、表格欄位或簽名欄（「契約當事人」）
    - 前一行未寫滿版心（< 90%）時，再加兩個保守條件：下一行縮排 ≥2 格（新段落）不接；前一行是表單行
      （含 □、兩格以上欄位間距）不接——「□否  □是，受損狀況___  □不知」後面接「所謂『重大事故』…」不可接。
      寫滿版心（≥ 90%）的行句子沒結束就換行，一定是硬斷行，照接。
    命中數＝刪除的換行數。"""
    lines = text.split('\n')
    if len(lines) < 2:
        return text, 0
    W = _line_width(lines)
    out = [lines[0]]
    n = 0
    for a, b in zip(lines, lines[1:]):  # a＝前一條「實體行」：寬度、標題、表單都看實體行，不看已接起來的整段
        if join_decision(a, b, W) == 'join':
            out[-1] = out[-1].rstrip(' \t') + b.lstrip(' \t')
            n += 1
        else:
            out.append(b)
    return '\n'.join(out), n


def join_decision(a, b, W):
    """R4 對相鄰兩行的判斷，回傳 'join' 或不接的理由（品質報告共用同一個函式，確保統計與清理一致）：
    'not_cjk_wrap'（不是中文接中文）、'next_heading'、'title_line'、'short_line'、'indent'、'form_line'。"""
    a_r, b_s = a.rstrip(' \t'), b.lstrip(' \t')
    if not (a_r and b_s and _END_JOIN.search(a_r) and _START_JOIN.match(b_s)):
        return 'not_cjk_wrap'
    if heading_kind(b) is not None:
        return 'next_heading'
    if _is_title_line(a_r, W):
        return 'title_line'
    v = _vis(a_r)
    if v < max(8, 0.55 * W):
        return 'short_line'
    if v >= 0.9 * W:  # 寫滿版心：句子沒結束卻換行，一定是硬斷行
        return 'join'
    if len(b) - len(b_s) >= 2:
        return 'indent'
    if _FORM_LINE.search(a_r):
        return 'form_line'
    return 'join'


_FORM_LINE = re.compile(r'□|☑|☒|\S {2,}\S|_{3,}\s*$')  # 勾選框、兩格以上的欄位間距、行尾填空線：表單／表格行


def _is_title_line(line, W):
    """前一行本身是條號／項次標題、標題後的文字沒有任何標點，而且符合其一：
    (1) 沒寫滿版心（< 85%）——「第五點 海外旅遊學習活動之費用及給付方式」；
    (2) 條號與文字之間有空白分隔——「第二十八條 附件效力及契約分存」（窄欄雙欄版面，寫滿也是標題）。
    這種行不要把下一行內文接上來。"""
    k = heading_kind(line)
    if k is None or k == 'annex':
        return False
    if k == 'section':
        return True
    m = _HEAD_TOKEN.match(line)
    rest = line[m.end():] if m else line
    if re.search('[，。；：、,;:]', rest):
        return False
    return _vis(line) < 0.85 * W or bool(re.match(r'[ \t]+\S', rest)) and k in ('article', 'part')


_HEAD_TOKEN = re.compile(r'^[ \t]*[★☆※＊*]?[ \t]*(?:第[ \t]*[〇零一二三四五六七八九十百千兩\d][〇零一二三四五六七八九十百千兩\d \t]*?[條點]'
                         r'|[壹貳參叁肆伍陸柒捌玖拾佰]+[ \t]*、|[〇零一二三四五六七八九十百千兩][〇零一二三四五六七八九十百千兩 \t]*?、'
                         r'|[（(][ \t]*[〇零一二三四五六七八九十百千兩 \t]+[）)])')


# ───────────────────────── R6b ─────────────────────────
_HALF_PAREN = re.compile(r'\(([^()\n]{0,80})\)')


def r6b_zh_punct(text):
    """中文語境的半形標點轉全形；只轉「內容含中文」的成對半形括號，以及兩側都是中文字的 , : ;。
    純英數括號（「(ABS)」「(VCD、DVD)」以外的英文縮寫）不動。"""
    n = 0

    def paren(m):
        nonlocal n
        inner = m.group(1)
        if re.search(f'[{CJK}]', inner):
            n += 1
            return '（' + inner + '）'
        return m.group(0)
    t = _HALF_PAREN.sub(paren, text)
    for a, b in ((',', '，'), (':', '：'), (';', '；')):
        t, k = re.subn(f'(?<=[{CJK}]){re.escape(a)}(?=[{CJK}])', b, t)
        n += k
    return t, n


RULES = [
    ('R0_newlines', r0_normalize_newlines),
    ('R6a_charset', r6a_charset),
    ('R3_page_numbers', r3_page_numbers),
    ('R5_cjk_spaces', r5_cjk_spaces),
    ('R4b_inline_headings', r4b_inline_headings),
    ('R4_hard_wraps', r4_join_hard_wraps),
    ('R6b_zh_punct', r6b_zh_punct),
]


def clean_zh(text, rules=None):
    """依固定順序套用規則；rules 可傳入名稱子集（例如只跑 R3）以便除錯，但正式管線一律全跑。"""
    hits, stats = {}, {}
    t = text or ''
    for name, fn in RULES:
        if rules is not None and name not in rules:
            hits[name] = 0
            continue
        if name == 'R4_hard_wraps':
            stats['R4_decisions'], stats['line_width'] = r4_decisions(t)
        t, k = fn(t)
        hits[name] = k
    t = t.replace('\f', '\n').strip('\n')
    return CleanResult(t, hits, stats)


# ───────────────────────── R12 法規 ─────────────────────────
_DELETED = re.compile(r'^[（(]?\s*(本條)?\s*(已)?刪除\s*[）)]?\s*[。.]?$')


def is_deleted(text):
    """法規條文是否為「已刪除」：（刪除）、（刪除）。、（本條刪除）、刪除。（全國法規資料庫實測 3,174 條這三種寫法）"""
    return bool(_DELETED.match((text or '').strip().replace('\u3000', '')))


def r12_law_strip(text):
    """法規條文：去前後空白（含全形空白）。命中數 0/1。"""
    t = (text or '').strip(' \t\r\n\u3000\u00a0')
    return t, int(t != (text or ''))


def clean_law(text):
    """法規條文的清理：R12 去前後空白＋R6a 字元正規化（全形數字、相容字、PUA）。不接行、不刪空白（法規原文的換行是項次界線）。"""
    hits = {}
    t = (text or '').replace('\r\n', '\n').replace('\r', '\n')
    t, hits['R12_law_strip'] = r12_law_strip(t)
    t, hits['R6a_charset'] = r6a_charset(t)
    return CleanResult(t, hits)
