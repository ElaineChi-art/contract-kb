"""行政函釋：銀行局行政函釋全文（fscbank，含上游廢止註記）＋金管會最新法令函釋 RSS（fsc，每週快照累積）→ ruling。
RSS 中標題以「廢止」開頭的公告 → ruling_repeal（R-FSC-REPEAL-TITLE）；被廢止的文號若本庫有收錄，該函釋標 repealed（repeal_notice）。"""
import email.utils, re, urllib.parse
from collections import Counter
from .common import snapshot, snapshots_all
from pipeline.clean import ruling as R
from pipeline.fetch import fsc as F, fscbank as B


def _ymd(s):
    s = (s or '').strip()
    return f'{s[:4]}-{s[4:6]}-{s[6:8]}' if re.fullmatch(r'\d{8}', s) else None


def run(kb):
    hits = Counter()
    out = {}
    # ── 銀行局 ──
    s = snapshot(kb, 'fscbank')
    upd, items = B.parse(s.path('banking.xml'))
    seen, n_dup = {}, 0
    rows = []
    for it in items:
        doc_no = (it['發文文號'] or '').strip()
        digits = R.doc_digits(doc_no)
        key = (doc_no, (it['發文日期'] or '').strip(), it['全文內容'] or '')
        if key in seen:                                     # 上游同一則重複列兩次：只收一次
            n_dup += 1
            continue
        base = f'fscbank:{digits or R.doc_digits(it["發文日期"])}'
        k = sum(1 for v in seen.values() if v == base) + 1
        seen[key] = base
        rid = base if k == 1 else f'{base}~{k}'
        clean, h = R.clean(it['全文內容'] or '')
        hits.update(h)
        note = (it['廢止註記'] or '').strip() or None
        rows.append((rid, 'fscbank', s.id, it['發文機關'].strip(), _ymd(it['發文日期']), it['發文日期'].strip(), doc_no, digits,
                     None, None, it['全文內容'] or '', clean, note, 1 if note else 0, 'upstream_note' if note else None, _ymd(it['更新日期'])))
    kb.executemany('INSERT INTO ruling VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', rows)
    out['fscbank'] = {'rulings': len(rows), 'upstream_duplicates_skipped': n_dup, 'repealed_upstream_note': sum(r[13] for r in rows),
                      'UpdateDate': upd}
    # ── 金管會 RSS：合併所有快照，同一則（dataserno）取最新快照的內容 ──
    from pipeline import raw
    if not raw.latest_id('fsc'):                       # 從未抓成功（例：雲端被對方擋）：照常建庫，關卡提示、報告寫明
        out['fsc'] = '尚無成功快照，本次不含金管會 RSS'
        out['clean_hits'] = dict(sorted(hits.items()))
        return out
    snaps = snapshots_all(kb, 'fsc')
    latest = {}
    for sn in snaps:
        for it in F.parse(sn.path('feed.xml')):
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(it['link'].replace('&amp;', '&')).query)
            serno = (q.get('dataserno') or [None])[0]
            if not serno:
                raise ValueError(f'RSS 連結沒有 dataserno：{it["link"]}')
            latest[serno] = (sn, it)
    rss = []
    for serno, (sn, it) in sorted(latest.items()):
        clean, h = R.clean(it['description'], is_html=True)
        hits.update(h)
        m = re.search(r'發文字號：\s*([^\n]+?)\s*(?:\n|$)', clean) or re.search(r'[（(]([^()（）]*字第\s*\d+\s*號)[)）]\s*$', it['title'])
        doc_no = m.group(1).strip() if m else None
        if doc_no:                                      # 描述裡「發文字號：…號速別：普通件…」換行被接起來時，只留文號本身
            m2 = re.search(r'[^\s：:]*?字第\s*\d+\s*號', doc_no)
            doc_no = m2.group(0) if m2 else doc_no
        t = email.utils.parsedate_to_datetime(it['pubDate']) if it['pubDate'] else None
        rss.append((f'fsc:{serno}', 'fsc', sn.id, '金融監督管理委員會', t.date().isoformat() if t else None, it['pubDate'], doc_no,
                    R.doc_digits(doc_no), it['title'], it['link'].replace('&amp;', '&'), it['description'], clean, None, 0, None, None))
    kb.executemany('INSERT INTO ruling VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', rss)
    # ── 廢止公告 → 被廢止的函釋 ──
    n_rep = n_match = 0
    for rid, title, digits in [(r[0], r[8], r[7]) for r in rss]:
        for raw_no, d in R.repealed_doc_nos(title, digits):
            hits['R-FSC-REPEAL-TITLE'] += 1
            tgt = kb.execute("SELECT id FROM ruling WHERE doc_no_digits=? AND id<>? ORDER BY id LIMIT 1", (d, rid)).fetchone()
            kb.execute('INSERT INTO ruling_repeal VALUES (?,?,?,?)', (rid, raw_no, d, tgt[0] if tgt else None))
            n_rep += 1
            if tgt:
                n_match += 1
                kb.execute("UPDATE ruling SET repealed=1, repeal_source=coalesce(repeal_source,'repeal_notice') WHERE id=?", (tgt[0],))
    out['fsc'] = {'snapshots': len(snaps), 'rulings': len(rss), 'repeal_notices_cited': n_rep, 'matched_in_kb': n_match}
    out['clean_hits'] = dict(sorted(hits.items()))
    return out
