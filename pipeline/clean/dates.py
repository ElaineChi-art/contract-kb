"""日期正規化：to_iso(s) -> 'YYYY-MM-DD' 或 None（無法確定就回 None，不猜）。

支援：
- ISO / 西元：2026-11-06、2026/11/6、2026.11.06、2026年11月6日、西元2026年11月6日
- 8 碼：20261106（年份 1900–2199）
- 民國：115年11月6日、中華民國103年11月12日、民國99年1月1日、一百十五年十一月六日
- 民國短橫：99-11-22、115-11-06、115/11/06、115.11.06（年份 1–3 位數一律視為民國年）
- 7 碼民國：1151106（3 位民國年＋月日）
不支援（回 None）：只有月日、兩段式（11/06）、6 碼（無法分辨 YYMMDD 與民國 YYYMMD）。
"""
import datetime
import re

from .segment_zh import cn2int

_ROC_MAX = 200  # 民國 200 年＝2111 年；超過視為無法判斷
_SP = re.compile(r'\s+')
_CN = '〇零一二三四五六七八九十百千兩'
_ZH_DATE = re.compile(rf'^(?:(中華民國|民國)|(西元|公元))?([\d{_CN}]{{1,6}})年([\d{_CN}]{{1,3}})月([\d{_CN}]{{1,3}})日$')
_SEP_DATE = re.compile(r'^(\d{1,4})([-/.])(\d{1,2})\2(\d{1,2})$')


def _num(s):
    if s.isdigit():
        return int(s)
    return cn2int(s)


def _mk(y, m, d):
    try:
        return datetime.date(y, m, d).isoformat()
    except (ValueError, TypeError):
        return None


def to_iso(s):
    if s is None:
        return None
    t = _SP.sub('', str(s)).translate(str.maketrans('０１２３４５６７８９／－．', '0123456789/-.'))
    t = re.sub(r'(T|\s)?00:00(:00)?(\.0+)?Z?$', '', t)  # 書上 IMG_2488：日期帶 T00:00:00
    if not t:
        return None
    m = _ZH_DATE.match(t)
    if m:
        roc, ad, y, mo, d = m.groups()
        y, mo, d = _num(y), _num(mo), _num(d)
        if None in (y, mo, d):
            return None
        if ad or (not roc and y >= 1000):
            return _mk(y, mo, d) if y >= 1000 else None
        if not 1 <= y <= _ROC_MAX:
            return None
        return _mk(y + 1911, mo, d)
    m = _SEP_DATE.match(t)
    if m:
        y, _, mo, d = m.groups()
        yi = int(y)
        if len(y) == 4:
            return _mk(yi, int(mo), int(d))
        return _mk(yi + 1911, int(mo), int(d)) if 1 <= yi <= _ROC_MAX else None
    if re.fullmatch(r'\d{8}', t):
        y = int(t[:4])
        return _mk(y, int(t[4:6]), int(t[6:])) if 1900 <= y <= 2199 else None
    if re.fullmatch(r'\d{7}', t):
        y = int(t[:3])
        return _mk(y + 1911, int(t[3:5]), int(t[5:])) if 1 <= y <= _ROC_MAX else None
    return None
