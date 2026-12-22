"""清理後品質檢查（cleaning.md §3.4）。每次 build 後跑；超過門檻就讓主程式失敗。

用法：
    counts = check_batch([(doc_id, clean_text, sections), ...])
    # 也可帶第 4 欄 meta={'excluded': bool, 'R4_decisions': CleanResult.stats['R4_decisions']}
    fails  = evaluate(counts, thresholds=DEFAULT_THRESHOLDS, whitelist=...)
    drift  = compare_hits(prev_hits, cur_hits, tol=0.2)                     # 規則命中數漂移告警

counts 的每一項都是「數字」＋「明細」（*_examples / *_list），明細供報告與人工白名單使用。
"""
import collections
import hashlib
import re

from .patterns import CJK, heading_kind
from .zh import _page_like, _bare_page_numbers
from .segment_zh import rule_units

__all__ = ['check_batch', 'evaluate', 'compare_hits', 'DEFAULT_THRESHOLDS', 'hard_wraps', 'page_lines']

_SP1 = re.compile(f'[{CJK}] [{CJK}]')
_SPN = re.compile(f'[{CJK}] {{2,}}[{CJK}]')
_PUA = re.compile('[\ue000-\uf8ff]')
_COMPAT = re.compile('[\uf900-\ufaff\u2f00-\u2fdf\U0002f800-\U0002fa1f]')
_HEAD_GAP = re.compile(rf'^\s*(第[{CJK}\d]{{1,8}}[條點]|[壹貳參叁肆伍陸柒捌玖拾]+、) ')
_BAD_RULE_START = re.compile(r'^(或|及|與|至|之|規定|所定|第[〇零一二三四五六七八九十百]+[條點項款])')

DEFAULT_THRESHOLDS = {
    'page_lines': 0,
    'cjk_single_space': 0,
    'pua_chars': 0,
    'compat_chars': 0,
    'numbering_unwhitelisted': 0,
    'rule_bad_start': 0,
    'rule_with_page_line': 0,
    'duplicate_docs_not_excluded': 0,
}


def page_lines(text):
    lines = text.split('\n')
    return sorted({i for i, l in enumerate(lines) if _page_like(l)} | _bare_page_numbers(lines))


def hard_wraps(text):
    """cleaning.md a1.py 的定義：前一行以中文字結尾、下一行（去空白後）以中文字開頭，且下一行不是條號／項次。回傳處數。
    清理後剩下的處數「為什麼沒接」由 clean_zh 的 stats['R4_decisions'] 提供（判斷當下的實體行，品質檢查無法事後重算）。"""
    n = 0
    lines = text.split('\n')
    for a, b in zip(lines, lines[1:]):
        a2, b2 = a.rstrip(), b.strip()
        if a2 and b2 and re.match(f'[{CJK}]', a2[-1]) and re.match(f'[{CJK}]', b2[0]) and heading_kind(b) is None:
            n += 1
    return n


def check_batch(batch):
    c = collections.Counter()
    ex = collections.defaultdict(list)
    docs_with = collections.defaultdict(set)
    numbering = []
    hashes = collections.defaultdict(list)
    for row in batch:
        doc_id, text, sections = row[0], row[1] or '', row[2] or []
        meta = row[3] if len(row) > 3 and row[3] else {}
        c['docs'] += 1
        if not text.strip():
            c['no_text_docs'] += 1
            ex['no_text_docs'].append(doc_id)
            continue
        norm = re.sub(r'\s', '', text)
        hashes[hashlib.sha256(norm.encode()).hexdigest()].append((doc_id, bool(meta.get('excluded'))))
        pl = page_lines(text)
        if pl:
            c['page_lines'] += len(pl); docs_with['page_lines'].add(doc_id)
            lines = text.split('\n')
            ex['page_lines'] += [(doc_id, lines[i].strip()) for i in pl[:2]]
        for line in text.split('\n'):
            body = _HEAD_GAP.sub('', line, count=1)
            k = len(_SP1.findall(body))
            if k:
                c['cjk_single_space'] += k; docs_with['cjk_single_space'].add(doc_id)
                if len(ex['cjk_single_space']) < 8:
                    m = _SP1.search(body); ex['cjk_single_space'].append((doc_id, body[max(0, m.start() - 6):m.end() + 6]))
            c['cjk_multi_space_layout'] += len(_SPN.findall(line))
        tot = hard_wraps(text)
        c['hard_wraps'] += tot
        if tot:
            docs_with['hard_wraps'].add(doc_id)
        for k, v in (meta.get('R4_decisions') or {}).items():
            c['R4_' + k] += v
        for name, rx in (('pua_chars', _PUA), ('compat_chars', _COMPAT)):
            k = rx.findall(text)
            if k:
                c[name] += len(k); docs_with[name].add(doc_id)
                ex[name] += [(doc_id, hex(ord(x))) for x in k[:3]]
        for s in sections:
            for f in s.flags:
                if f in ('number_dup', 'number_jump', 'number_back') and s.level == 'article':
                    numbering.append((doc_id, s.idx, s.number_raw, f, s.title[:30]))
                    c['numbering_' + f] += 1
                elif f in ('number_dup', 'number_jump', 'number_back'):
                    c['item_' + f] += 1
                elif f == 'restart' and s.level == 'article':
                    c['article_restart'] += 1
        if meta.get('excluded'):  # 已人工排除（例：修正對照表）的文件不產生規則，不檢查規則名稱
            continue
        units = [u for u in rule_units(sections) if u.section_kind in ('must', 'must_not', 'definition')]
        c['rule_units'] += len(units)
        for u in units:
            if _BAD_RULE_START.match(u.title or ''):
                c['rule_bad_start'] += 1; ex['rule_bad_start'].append((doc_id, u.number_raw, u.title[:30]))
            if page_lines(u.text):
                c['rule_with_page_line'] += 1; ex['rule_with_page_line'].append((doc_id, u.number_raw))
    dups = [v for v in hashes.values() if len(v) > 1]
    c['duplicate_doc_groups'] = len(dups)
    c['duplicate_docs_not_excluded'] = sum(1 for g in dups if sum(1 for _, e in g if not e) > 1)
    ex['duplicate_doc_groups'] = [[d for d, _ in g] for g in dups]
    for k, v in docs_with.items():
        c['docs_with_' + k] = len(v)
    return {'counts': dict(c), 'examples': dict(ex), 'numbering_list': numbering}


def evaluate(result, thresholds=None, whitelist=()):
    """回傳未通過的檢查（字串清單）。whitelist：已經人工確認的條號異常 {(doc_id, number_raw, flag)}。"""
    th = dict(DEFAULT_THRESHOLDS, **(thresholds or {}))
    c = dict(result['counts'])
    wl = set(whitelist)
    c['numbering_unwhitelisted'] = sum(1 for d, _, raw, f, _ in result['numbering_list'] if (d, raw, f) not in wl)
    fails = []
    for k, lim in th.items():
        v = c.get(k, 0)
        if v > lim:
            fails.append(f'{k}={v} > {lim}')
    return fails


def compare_hits(prev, cur, tol=0.2):
    """規則命中數與上次 build 相比，變動超過 ±tol 就告警（cleaning.md §3.4 資料漂移）。prev 為空時不告警。"""
    warn = []
    for k in sorted(set(prev or {}) | set(cur or {})):
        a, b = (prev or {}).get(k, 0), (cur or {}).get(k, 0)
        if not prev:
            continue
        if a == 0 and b == 0:
            continue
        if a == 0 or abs(b - a) / a > tol:
            warn.append(f'{k}: {a} → {b}')
    return warn
