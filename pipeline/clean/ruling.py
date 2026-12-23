"""行政函釋清理（有名字、可重跑；命中數寫進建庫報告）。原文 text_raw 一律保留。

R-RUL-HTML      RSS 描述是 HTML：<br>、</p> → 換行，去其他標籤，HTML 實體還原
R-RUL-INDENT    銀行局 XML 每行前面的排版縮排（全形／半形空白）去掉
R-RUL-WRAP      兩個中文字中間的硬斷行（下一行不是 一、(一)、１、壹 等項次開頭）接回
R-RUL-PREFIX    去開頭的「全文內容：」欄名
R-RUL-BLANK     多重空行壓成一行、頭尾空白去掉
文號：DOC_DIGITS 取文號中最後一段 5 位以上數字，跨來源比對同一則函釋（例 金管銀票 10340004690 ↔ 金管銀票字第10340004690號）。
"""
import html
import re

_TAG = re.compile(r'<[^>]+>')
_BR = re.compile(r'<\s*br\s*/?\s*>|</\s*p\s*>', re.I)
_INDENT = re.compile(r'^[ \t\u3000]+', re.M)
_ENUM = r'(?:[一二三四五六七八九十]+[、 　]|[（(][一二三四五六七八九十0-9０-９]+[)）]|[0-9０-９]+[、.．]|[壹貳參肆伍陸柒捌玖拾]+[、 　]|說\s*明|主\s*旨|附\s*件|正\s*本|副\s*本)'
_WRAP = re.compile(r'(?<=[\u4e00-\u9fff，、；：（）「」『』])\n(?!' + _ENUM + r')(?=[\u4e00-\u9fff，。、；：）」』])')
_BLANK = re.compile(r'\n{3,}')
_DIGITS = re.compile(r'\d{5,}')


def clean(text: str, is_html: bool = False):
    hits = {}

    def sub(name, pat, rep, s):
        s2, n = pat.subn(rep, s)
        hits[name] = hits.get(name, 0) + n
        return s2

    t = text or ''
    if is_html:
        t = sub('R-RUL-HTML', _BR, '\n', t)
        t = sub('R-RUL-HTML', _TAG, '', t)
        t2 = html.unescape(t)
        hits['R-RUL-HTML'] += t2 != t
        t = t2
    t = t.replace('\r\n', '\n')
    t = sub('R-RUL-INDENT', _INDENT, '', t)
    t = sub('R-RUL-PREFIX', re.compile(r'^\s*全文內容：'), '', t)
    t = sub('R-RUL-WRAP', _WRAP, '', t)
    t = sub('R-RUL-BLANK', _BLANK, '\n\n', t)
    return t.strip(), hits


def doc_digits(doc_no):
    m = _DIGITS.findall(doc_no or '')
    return m[-1] if m else None


# 「廢止…第XXXX號令／函」：標題本身以廢止開頭時，標題裡除了自己文號以外的文號都是被廢止的對象
_REPEAL_NO = re.compile(r'([\u4e00-\u9fff（）()]{1,15}字第\s*(\d{5,})\s*號)')


def repealed_doc_nos(title: str, own_digits):
    """R-FSC-REPEAL-TITLE：回傳 [(文號原樣, 數字)]。只處理標題以「廢止」開頭的公告。"""
    if not (title or '').startswith('廢止'):
        return []
    out = []
    for raw, d in _REPEAL_NO.findall(title):
        raw = re.sub(r'^.*[年月日]', '', raw)          # 「…5月28日金管證二字第…」→ 去掉日期尾巴
        if d != own_digits and d not in [x[1] for x in out]:
            out.append((raw, d))
    return out
