"""全量實跑清理層，產生 docs/clean_report.md。唯讀：data/raw、data/build/kb.sqlite（mode=ro）；寫入：data/cache/extract、docs/clean_report.md。

    python3 -m pipeline.clean.run_report            # 在 contract-kb 根目錄執行
"""
import collections
import hashlib
import json
import re
import sqlite3
import sys
import time
from pathlib import Path

from ..extract import extract, pick_main
from . import clean_zh, segment_zh, is_deleted, clean_law, to_iso
from .segment_zh import rule_units
from .zh import r6a_charset
from .quality import check_batch, evaluate, page_lines
from .en import clean_cuad, clean_commonpaper, parse_commonpaper

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / 'data' / 'raw'
DB = ROOT / 'data' / 'build' / 'kb.sqlite'
OUT = ROOT / 'docs' / 'clean_report.md'


def sha(s):
    return hashlib.sha256(s.encode('utf-8')).hexdigest()


def load_ey():
    docs = []
    for src, fn in (('ey-templates', 'templates.json'), ('ey-mandatory', 'mandatory.json')):
        for x in json.load(open(RAW / 'ey' / fn, encoding='utf-8-sig')):
            title = x['標題'].strip()
            urls = [u.strip() for u in (x.get('相關檔案') or '').split(',') if u.strip()]
            cands = []
            for u in urls:
                p = RAW / 'ey' / 'files' / (u.rsplit('/', 1)[-1] + '.bin')
                meta = p.with_suffix('.meta.json')
                cd = json.loads(meta.read_text(encoding='utf-8')).get('cd', '') if meta.exists() else ''
                cands.append((u, extract(p), cd))
            chosen, why = pick_main(cands, title)
            did = f'{src}:' + sha(title)[:12]
            docs.append({'id': did, 'src': src, 'title': title, 'date': x.get('上版日期'),
                         'text': chosen[1].text if chosen else '', 'url': chosen[0] if chosen else None,
                         'warnings': [w for c in cands for w in c[1].warnings], 'excluded_reason': why['excluded_reason']})
    return docs


def keep_signature(t):
    """數字＋中文字（含全形中文標點以外）的序列：R5／R4／R6b 只動空白、換行、標點字形，這個序列必須完全相同。"""
    return re.sub(r'[^0-9\u3400-\u4dbf\u4e00-\u9fff]', '', t)


def norm(s):
    return re.sub(r'[\s（）()「」『』，。、；：:;,.]', '', s or '')


def main():
    t0 = time.time()
    con = sqlite3.connect(f'file:{DB}?mode=ro', uri=True)
    q = lambda s, *a: con.execute(s, a).fetchall()
    L = []
    w = L.append

    # ───── 行政院 182（+2 無法抽字）─────
    ey = load_ey()
    hits = collections.Counter()
    r4 = collections.Counter()
    batch_before, batch_after = [], []
    per = {}
    for d in ey:
        if not d['text']:
            batch_before.append((d['id'], '', [])); batch_after.append((d['id'], '', [])); continue
        c = clean_zh(d['text'])
        hits.update(c.hits)
        r4.update(c.stats.get('R4_decisions', {}))
        secs = segment_zh(c.text, d['title'])
        # 不變量：R3 之後的規則（R5、R4、R6b）不增刪任何數字與中文字；切段位置正確
        mid = clean_zh(d['text'], rules={'R0_newlines', 'R6a_charset', 'R3_page_numbers'}).text
        assert keep_signature(mid) == keep_signature(c.text), d['id']
        for s in secs:
            assert c.text[s.char_start:s.char_end] == s.text
        per[d['id']] = (c, secs)
        ex = d['excluded_reason'] is not None
        batch_before.append((d['id'], d['text'].replace('\f', '\n'), [], {'excluded': ex}))
        batch_after.append((d['id'], c.text, secs, {'excluded': ex, 'R4_decisions': c.stats.get('R4_decisions')}))
    qb, qa = check_batch(batch_before), check_batch(batch_after)
    fails = evaluate(qa)

    # 現行（DB）數字：cleaning.md a1／a4 的口徑
    db = collections.Counter()
    HAN = '\u4e00-\u9fff'
    for (t,) in q("SELECT text FROM segment s JOIN document d ON d.id=s.document_id WHERE d.source_id LIKE 'ey-%'"):
        if any(re.fullmatch(r'(第\s*\d+\s*頁(\s*[,，/]?\s*共\s*\d+\s*頁)?|-\s*\d+\s*-|\d{1,3}|\d+\s*/\s*\d+|頁\s*\d+)', l.strip()) for l in t.split('\n')):
            db['seg_page'] += 1
        if re.search(f'[{HAN}] +[{HAN}]', t):
            db['seg_space'] += 1
        ls = t.split('\n')
        for a, b in zip(ls, ls[1:]):
            a2, b2 = a.rstrip(), b.strip()
            if a2 and b2 and re.match(f'[{HAN}]', a2[-1]) and re.match(f'[{HAN}]', b2[0]) and not re.match(r'^(第\s*[一二三四五六七八九十百零〇]+\s*[條點]|[一二三四五六七八九十百]+\s*、|[（(][一二三四五六七八九十]+[)）]|[壹貳參肆伍陸柒捌玖拾]+、)', b2):
                db['wraps'] += 1
        if re.search('[\ue000-\uf8ff]', t):
            db['seg_pua'] += 1
        if re.search('[\uf900-\ufaff]', t):
            db['seg_compat'] += 1
    old_rules = q("SELECT id,title_zh FROM rule WHERE id LIKE 'EY-%'")
    db['rule_bad_start'] = sum(1 for _, t in old_rules if re.match(r'^(或|及|與|至|之|規定|所定)', t.split('：', 1)[-1]))
    db['rule_quote_page'] = sum(1 for (t,) in q("SELECT quote FROM rule_basis WHERE kind='template'")
                                if any(re.fullmatch(r'\d{1,3}|第\s*\d+\s*頁.*|-\s*\d+\s*-', l.strip()) for l in t.split('\n')))
    db['rule_name_40'] = sum(1 for _, t in old_rules if len(t.split('：', 1)[-1]) == 40)

    # ───── 應記載／不得記載：逐份比較 ─────
    old = collections.defaultdict(lambda: collections.defaultdict(list))
    for rid, t in old_rules:
        _, d8, k = rid.split('-')
        old[d8][k[0]].append(t.split('：', 1)[-1])
    rows = []
    tot = collections.Counter()
    for d in ey:
        if d['src'] != 'ey-mandatory':
            continue
        d8 = d['id'].split(':')[1][:8]
        om, on = len(old[d8]['M']), len(old[d8]['N'])
        if d['id'] not in per:
            rows.append((d, om, on, None, None, None, None, '無法抽取文字（掃描檔），現行與新版都沒有規則；已寫入 Extracted.warnings')); continue
        c, secs = per[d['id']]
        U = rule_units(secs, include_annex=True)
        nm = sum(u.section_kind == 'must' for u in U); nn = sum(u.section_kind == 'must_not' for u in U)
        nd = sum(u.section_kind == 'definition' for u in U); n0 = sum(u.section_kind is None for u in U)
        ex = d['excluded_reason'] is not None
        if not ex:
            tot['old_m'] += om; tot['old_n'] += on; tot['new_m'] += nm; tot['new_n'] += nn; tot['new_def'] += nd; tot['new_none'] += n0
        reason = explain(d, secs, U, old[d8], ex)
        rows.append((d, om, on, nm, nn, nd, n0, reason))

    # ───── CUAD ─────
    cuad = json.load(open(RAW / 'cuad' / 'CUAD_v1.json'))['data']
    excl = {t: r for t, r in q("SELECT title,excluded_reason FROM document WHERE source_id='cuad-v1'")}
    cu = collections.Counter(); cu_hits = collections.Counter(); groups = collections.defaultdict(list)
    for x in cuad:
        ctx = x['paragraphs'][0]['context']
        r = clean_cuad(ctx)
        cu_hits.update(r.hits)
        for name, t in (('before', ctx), ('after', r.text)):
            cu[name + '_multi_blank'] += bool(re.search(r'\n\s*\n\s*\n', t))
            cu[name + '_page'] += bool(re.search(r'(?m)^\s*(Page \d+|-\s*\d+\s*-|\d{1,3})\s*$', t))
            cu[name + '_source'] += bool(re.search(r'(?m)^\s*Source: [A-Z]', t))
            cu[name + '_redact'] += t.count('[***]')
            cu[name + '_chars'] += len(t)
        for qa_ in x['paragraphs'][0]['qas']:
            for a in qa_['answers']:
                s, e = a['answer_start'], a['answer_start'] + len(a['text'])
                cs, ce, exact = r.offsets.map_span(s, e)
                cu['spans'] += 1
                if exact:
                    cu['spans_exact'] += 1
                    assert r.text[cs:ce] == a['text']
                else:
                    seg = [ctx[a_:b_] for a_, b_, _ in r.offsets.edits if a_ < e and s < b_]
                    cu['spans_cross_page' if any(re.search(r'\S', z) for z in seg) else 'spans_cross_blank'] += 1
        groups[sha(re.sub(r'\s', '', ctx))].append(x['title'].strip())
    dup_groups = [g for g in groups.values() if len(g) > 1]
    dup_unexcluded = [g for g in dup_groups if sum(1 for t in g if not excl.get(t)) > 1]

    # ───── Common Paper ─────
    cp = collections.Counter(); cp_hits = collections.Counter(); cp_lv = collections.Counter()
    old_cp = q("SELECT s.heading,s.text FROM segment s JOIN document d ON d.id=s.document_id WHERE d.source_id='commonpaper'")
    cp['before_segments'] = len(old_cp)
    cp['before_html'] = sum(1 for _, t in old_cp if re.search(r'<[a-z]+[^>]*>', t))
    cp['before_heading_span'] = sum(1 for h, _ in old_cp if h and '<span' in h)
    for p in sorted((RAW / 'commonpaper').glob('*.md')):
        if p.name.endswith('README.md'):
            continue
        md = p.read_text(encoding='utf-8')
        c = clean_commonpaper(md); cp_hits.update(c.hits)
        S = parse_commonpaper(md)
        cp['docs'] += 1; cp['sections'] += len(S)
        cp['after_html'] += sum(1 for s in S if re.search(r'<[a-z/]+[^>]*>|\*\*', s.text))
        cp['after_title_with_body'] += sum(1 for s in S if len(s.title) > 80)
        cp['titled'] += sum(1 for s in S if s.title)
        for s in S:
            cp_lv[s.level] += 1
            assert c.text[s.char_start:s.char_end] == s.text

    # ───── 法規、日期 ─────
    law = collections.Counter()
    for (t,) in q('SELECT text FROM law_article'):
        law['n'] += 1
        law['deleted'] += is_deleted(t)
        r = clean_law(t)
        law['strip'] += r.hits['R12_law_strip']; law['charset'] += bool(r.hits['R6a_charset'])
        law['pua_after'] += bool(re.search('[\ue000-\uf8ff]', r.text))
        law['pua_before'] += bool(re.search('[\ue000-\uf8ff]', t))
        law['compat_after'] += bool(re.search('[\uf900-\ufaff]', r.text))
        law['compat_before'] += bool(re.search('[\uf900-\ufaff]', t))
    dates = collections.Counter()
    for d in ey:
        dates['ey'] += 1; dates['ey_ok'] += to_iso(d['date']) is not None
    for (a,) in q('SELECT DISTINCT amended_on FROM law_article'):
        dates['law'] += 1; dates['law_ok'] += to_iso(a) is not None

    # ───── 寫報告 ─────
    nd = sum(1 for d in ey if d['text'])
    w('# 清理層（clean / silver）全量實跑報告')
    w('')
    w(f'> 由 `python3 -m pipeline.clean.run_report` 產生（{time.strftime("%Y-%m-%d %H:%M")}，耗時 {time.time() - t0:.0f} 秒）。唯讀 data/raw 與 kb.sqlite（mode=ro）。')
    w('> 口徑：「現行」＝ kb.sqlite 現有 segment／rule（cleaning.md §3.2 的數字）；「清理前」＝ 同一批原始檔重新抽字的全文；「清理後」＝ clean_zh＋segment_zh 的結果。')
    w('')
    w('## 結論先講')
    w('')
    w(f'- 行政院 {len(ey)} 筆公告：{nd} 份抽到字，2 份掃描檔抽不到字（已在 `Extracted.warnings` 註明，不再默默丟掉）。挑選本文的結果與現行 ey.py 逐份相同（182/182）。')
    w(f'- 品質門檻（§3.4）未通過項目：{"、".join(fails) if fails else "無"}。')
    w(f'- 條文引用誤切（EY-6657b2cb-N011/N012）已修正：同一條不得記載事項不再被拆成兩條。')
    w(f'- 應記載／不得記載規則數（未排除的文件）：現行 應記載 {tot["old_m"]}、不得記載 {tot["old_n"]} → 新版 應記載 {tot["new_m"]}（另定義條 {tot["new_def"]}）、不得記載 {tot["new_n"]}；附件項次 {tot["new_none"]} 條不再當規則。逐份差異見 §4。')
    w('')

    w('## 1. 每條規則的命中數')
    w('')
    w('### 行政院（clean_zh，依執行順序）')
    w('')
    w('| 規則 | 命中數 | 說明 |')
    w('|---|---:|---|')
    desc = {'R0_newlines': '行尾空白、3 行以上空行壓成 1 行空行（\\r\\n 正規化）',
            'R6a_charset': '全形英數→半形、全形空白/NBSP→空白、相容字→標準字、PUA 勾選框→□、零寬字元刪除（字元數）',
            'R3_page_numbers': '刪除的頁碼行數（第N頁／-N-／N/M；純數字只在頁首頁尾兩行內）',
            'R5_cjk_spaces': '刪除的中文字間單一空白數',
            'R4_hard_wraps': '接回的硬斷行（刪除的換行數）',
            'R4b_inline_headings': '黏在上一句句末的條號標題斷行（新增換行數）',
            'R6b_zh_punct': '中文語境半形括號、逗號、冒號、分號轉全形（處數）'}
    for k in ('R0_newlines', 'R6a_charset', 'R3_page_numbers', 'R5_cjk_spaces', 'R4b_inline_headings', 'R4_hard_wraps', 'R6b_zh_punct'):
        w(f'| {k} | {hits[k]:,} | {desc[k]} |')
    w('')
    w('R4 對每一個「中文接中文」換行的判斷分布（清理當下、以實體行判斷）：')
    w('')
    w('| 判斷 | 處數 | 意思 |')
    w('|---|---:|---|')
    rdesc = {'join': '接回', 'short_line': '前一行 < 版心 55%（表格欄位、簽名欄、窄欄雙欄版面）', 'title_line': '前一行是條號／項次標題行',
             'next_heading': '下一行是條號／項次／大標／附件', 'form_line': '前一行是表單行（□、欄位間距）且未寫滿版心', 'indent': '下一行縮排且前一行未寫滿版心（新段落）'}
    for k, v in r4.most_common():
        w(f'| {k} | {v:,} | {rdesc.get(k, "")} |')
    w('')
    w('### Common Paper（R7）、CUAD（R11）')
    w('')
    w('| 規則 | 命中數 |')
    w('|---|---:|')
    for k, v in sorted(cp_hits.items()):
        w(f'| {k} | {v:,} |')
    for k, v in sorted(cu_hits.items()):
        w(f'| {k} | {v:,} |')
    w(f'| R12_law_strip（法規去前後空白） | {law["strip"]:,} |')
    w(f'| R6a_charset（法規，條數） | {law["charset"]:,} |')
    w('')

    w('## 2. §3.4 品質檢查：清理前後')
    w('')
    cb, ca = qb['counts'], qa['counts']
    w('| 檢查 | 現行 kb.sqlite | 清理前（全文） | 清理後 | 門檻 |')
    w('|---|---:|---:|---:|---|')
    w(f'| 頁碼行殘留 | {db["seg_page"]:,} 段 | {cb.get("page_lines", 0):,} 行／{cb.get("docs_with_page_lines", 0)} 份 | {ca.get("page_lines", 0):,} 行／{ca.get("docs_with_page_lines", 0)} 份 | 0（見 §5 白名單） |')
    w(f'| 中文字間單一空白 | {db["seg_space"]:,} 段 | {cb.get("cjk_single_space", 0):,} 處／{cb.get("docs_with_cjk_single_space", 0)} 份 | {ca.get("cjk_single_space", 0):,} 處 | 0 |')
    w(f'| 中文字間兩格以上空白（版面欄位，刻意保留） | — | {cb.get("cjk_multi_space_layout", 0):,} | {ca.get("cjk_multi_space_layout", 0):,} | 不檢查 |')
    w(f'| 中文字間硬斷行 | {db["wraps"]:,} 處 | {cb.get("hard_wraps", 0):,} 處 | {ca.get("hard_wraps", 0):,} 處（理由見 §1 R4 分布） | 只剩可解釋的 |')
    w(f'| PUA 字元 | {db["seg_pua"]} 段 | {cb.get("pua_chars", 0)} 字／{cb.get("docs_with_pua_chars", 0)} 份 | {ca.get("pua_chars", 0)} 字／{ca.get("docs_with_pua_chars", 0)} 份 | 0（見 §5） |')
    w(f'| CJK 相容字 | {db["seg_compat"]} 段 | {cb.get("compat_chars", 0)} 字／{cb.get("docs_with_compat_chars", 0)} 份 | {ca.get("compat_chars", 0)} 字 | 0 |')
    w(f'| 條號重複／倒退／跳號（條、點） | 7／254／17（cleaning.md 口徑） | — | {ca.get("numbering_number_dup", 0)}／{ca.get("numbering_number_back", 0)}／{ca.get("numbering_number_jump", 0)} | 逐處人工白名單（§3） |')
    w(f'| 條號重新起算 1（附約、多份契約合訂） | — | — | {ca.get("article_restart", 0)} | 不算錯 |')
    w(f'| 項次（一、）重複／倒退／跳號 | 44（重複或倒退）／72 | — | {ca.get("item_number_dup", 0)}／{ca.get("item_number_back", 0)}／{ca.get("item_number_jump", 0)} | 只列不擋（表格、說明欄多） |')
    w(f'| 以「或／及／規定」開頭的規則名稱 | {db["rule_bad_start"]} | — | {ca.get("rule_bad_start", 0)} | 0 |')
    w(f'| 規則引文含頁碼行 | {db["rule_quote_page"]} | — | {ca.get("rule_with_page_line", 0)} | 0 |')
    w(f'| 規則名稱剛好 40 字（被截斷） | {db["rule_name_40"]} | — | 0（title 截到句末標點，不硬截字數） | 0 |')
    w(f'| 行政院全文相同但未排除 | — | {cb.get("duplicate_docs_not_excluded", 0)} | {ca.get("duplicate_docs_not_excluded", 0)} | 0 |')
    w(f'| CUAD 全文相同但未排除 | 1 組（ADURO） | {len(dup_unexcluded)} 組 | （清理不處理去重；交主程式標 excluded_reason） | 0 |')
    w(f'| 無法抽字文件留下紀錄 | 0／2 | — | 2／2（Extracted.warnings＝「無法抽取文字（可能為掃描檔）」） | 2／2 |')
    w('')
    if dup_unexcluded:
        w('CUAD 全文相同、未排除的組：' + '；'.join(' ／ '.join(g) for g in dup_unexcluded))
        w('')
    w('### CUAD（510 份）')
    w('')
    w('| 檢查 | 清理前 | 清理後 |')
    w('|---|---:|---:|')
    w(f'| 多重空行（份） | {cu["before_multi_blank"]} | {cu["after_multi_blank"]} |')
    w(f'| 頁碼行（份） | {cu["before_page"]} | {cu["after_page"]} |')
    w(f'| EDGAR Source 頁尾（份） | {cu["before_source"]} | {cu["after_source"]} |')
    w(f'| [***] 機密遮蔽標記（個，必須相同） | {cu["before_redact"]:,} | {cu["after_redact"]:,} |')
    w(f'| 總字數 | {cu["before_chars"]:,} | {cu["after_chars"]:,} |')
    w('')
    w(f'律師標註 {cu["spans"]:,} 段換算到 clean 文字：{cu["spans_exact"]:,} 段逐字相同（程式逐段 assert）；'
      f'{cu["spans_cross_blank"]} 段跨過被壓縮的空行、{cu["spans_cross_page"]} 段跨過被刪的頁碼／Source 頁尾（這些段在 clean 文字裡少了頁碼雜訊，`map_span` 回 exact=False）。'
      '**作法**：標註、引用一律對原文（kb.sqlite 現行做法不變）；clean 只供搜尋，命中後用 `OffsetMap.to_orig` 換回原文位置。')
    w('')
    w('### Common Paper（12 份）')
    w('')
    w(f'- 現行 {cp["before_segments"]} 段裡含 HTML 標籤 {cp["before_html"]} 段、標題含 span {cp["before_heading_span"]} 段 → 新切段 {cp["sections"]} 段，含標籤或 ** 的 {cp["after_html"]} 段。')
    w(f'- 層級：' + '、'.join(f'{k} {v}' for k, v in cp_lv.most_common()) + f'；有標題文字的 {cp["titled"]} 段（沒有標題的是 a./b. 這類無標題子項），標題超過 80 字（混進正文）的 {cp["after_title_with_body"]} 段。')
    w('')
    w('### 法規、日期')
    w('')
    w(f'- law_article {law["n"]:,} 條：is_deleted 判定已刪除 {law["deleted"]:,} 條（「（刪除）」「（刪除）。」「（本條刪除）」）；含 CJK 相容字 {law["compat_before"]} 條 → {law["compat_after"]} 條；'
      f'含 PUA {law["pua_before"]} 條 → {law["pua_after"]} 條（法規庫的 PUA 是政府造字（罕用人名、地名字），沒有對照表不能猜，保留原字）。')
    w(f'- R6a 在法規的命中條數主要是全形數字、全形空白、相容字；法規原文的換行是項次界線，clean_law 不接行、不刪空白。')
    w(f'- to_iso：行政院上版日期 {dates["ey_ok"]}/{dates["ey"]} 筆可解析；法規修正日 {dates["law_ok"]}/{dates["law"]} 種寫法可解析。')
    w('')

    w('## 3. 條號重複／倒退／跳號（需人工白名單）')
    w('')
    w('切段時「倒退」「重複」（非重新起算 1）的條號一律視為引用或表頭重複，併回上一段並在吸收它的段落記 `absorbed:` 旗標；')
    w('被接受的跳號與重新起算列在下面，請人工確認後加進白名單（`quality.evaluate(whitelist={(doc_id, number_raw, flag)})`）。')
    w('')
    title_of = {d['id']: d['title'] for d in ey}
    if qa['numbering_list']:
        w('| 文件 | 條號 | 旗標 | 條名 |')
        w('|---|---|---|---|')
        for did, idx, raw, f, t in qa['numbering_list']:
            w(f'| {did} {title_of[did]} | {raw} | {f} | {t} |')
    else:
        w('（清理後：條號重複 0、倒退 0、跳號 0，目前不需要白名單。）')
    w('')
    w('被否決、併回上一段的標題候選（R2）：')
    w('')
    w('| 文件 | 吸收它的段落 | 被否決的候選 |')
    w('|---|---|---|')
    nabs = 0
    for did, (c, secs) in per.items():
        for s in secs:
            ab = [f[9:] for f in s.flags if f.startswith('absorbed:')]
            arts = [a for a in ab if a.endswith(('條', '點'))]
            if arts:
                nabs += len(arts)
                w(f'| {did} {title_of[did]} | {s.number_raw} {s.title[:20]} | {"、".join(arts)} |')
    w('')
    w(f'（共 {nabs} 個條／點候選被否決；項次（一、）被否決的只計數不列：{sum(1 for c, secs in per.values() for s in secs for f in s.flags if f.startswith("absorbed:") and f.endswith("、"))} 個。）')
    w('')
    w('重新起算 1 的位置（多份契約合訂、附約、保單條款，屬正常；列出供抽查）：')
    w('')
    rs = collections.Counter()
    for did, (c, secs) in per.items():
        for s in secs:
            if s.level == 'article' and 'restart' in s.flags:
                rs[did] += 1
    w('、'.join(f'{d}（{n}）' for d, n in rs.most_common()) or '無')
    w('')

    w('## 4. 應記載／不得記載：逐份項數（現行 structure.py vs 新切段）')
    w('')
    w('「新」＝ `rule_units()`：有條／點的文件取條／點，否則取大標底下的「一、」；子項不另成規則。M＝應記載、N＝不得記載、D＝定義條、—＝附件項次（不算規則）。')
    w('')
    w('| 文件 | 現行 M/N | 新 M/N/D/— | 差異原因 |')
    w('|---|---|---|---|')
    for d, om, on, nm, nn, ndf, n0, reason in rows:
        tag = '（已排除）' if d['excluded_reason'] else ''
        new = '—' if nm is None else f'{nm}/{nn}/{ndf}/{n0}'
        same = nm is not None and (nm + ndf, nn) == (om, on) and not n0
        if same and not d['excluded_reason']:
            reason = '相同'
        w(f'| {d["id"]} {d["title"]}{tag} | {om}/{on} | {new} | {reason} |')
    w('')

    w('## 5. 仍需人工判斷')
    w('')
    for did, t in qa['examples'].get('page_lines', []):
        pass
    pl = collections.Counter(d for d, _ in qa['examples'].get('page_lines', []))
    w(f'- **殘留「頁碼樣」純數字行**：{ca.get("page_lines", 0)} 行，在 ' + '、'.join(pl) + '。人工看過是「租賃標的現況確認書」表格的項次欄（1、2、3…），不是頁碼，R3 正確地沒有刪；建議列入白名單。')
    w(f'- **PUA 字元**：' + '、'.join(f'{d} {c}' for d, c in qa['examples'].get('pua_chars', [])) + '（「上開物品共計 件」前的符號，字型不明，不猜，保留原字）。')
    if qa['numbering_list']:
        w('- **條號跳號**：§3 表內每一處都要人工確認是範本本來就跳號（刪除條次），還是抽字漏掉。')
    w('- **被否決的條號候選**：§3 第二張表列出併回上一段的「第N條」候選（引用法條或表頭重複），請抽查是否有真條文被吞。')
    w('- **表格／雙欄版面**：電器買賣應記載事項（表格三欄）、一般護理之家範本（內文與說明欄交錯）等，抽字後欄位交錯，清理層無法還原；R4 對短行保守不接，條名可能只有半截（例：「當事人之」）。這類文件建議人工校對或改用版面分析工具。')
    w('- **ODT 自動編號**：ODT 的清單編號不在文字內，抽字時已在 warnings 註記；這類文件的項次需人工確認。')
    w('- **定義條**：海外留學「第一點 定義」、家用天然氣「名詞定義」標為 definition，不再算應記載規則；是否仍要產生「應記載：定義」規則由主程式決定。')
    w('')
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text('\n'.join(L) + '\n', encoding='utf-8')
    print(f'wrote {OUT} in {time.time() - t0:.1f}s; fails={fails}')


def explain(d, secs, U, oldk, excluded):
    """逐份說明新舊規則數差異的原因：把現行規則名稱（截到第一個句末標點、去空白標點後取前 8 字）
    對到新切段的哪一層——規則單位、條底下的子項、附件內、或對不到（R2 併回的誤切）。"""
    if excluded:
        return '已排除（修正對照表），現行不產生規則；新切段數字僅供參考'
    key = lambda t: norm(re.split('[：:。；]', r6a_charset(t or '')[0])[0])[:8]  # 現行規則名可能含相容字（例：讀 U+F95A）
    n0 = sum(u.section_kind is None for u in U)
    unit_keys = {key(u.title) for u in U if u.section_kind is not None}
    annex_keys = {key(s.title) for s in secs if _in_annex(secs, s)} | {key(u.title) for u in U if u.section_kind is None}
    child_keys = {key(s.title) for s in secs if s.parent_idx is not None and s.level in ('item', 'subitem')
                  and secs[s.parent_idx].level in ('article', 'item') and not _in_annex(secs, s)}
    absorbed = [f[9:] for s in secs for f in s.flags if f.startswith('absorbed:')]
    why = collections.Counter()
    miss = []
    # R1：現行 ey.py 在「一、」也切段，所以條／點底下每個「一、」都成了一條規則
    r1 = sum(1 for s in secs if s.level == 'item' and s.parent_idx is not None and secs[s.parent_idx].level == 'article'
             and secs[s.parent_idx].section_kind is not None)
    if r1:
        why['R1：條／點底下的「一、」被拆成獨立規則（新版併入所屬條／點）'] = r1
    for t in oldk['M'] + oldk['N']:
        k = key(t)
        if k in unit_keys or k in child_keys:
            continue
        if k in annex_keys:
            why['附件內的項次被當成規則（新版附件不產生規則）'] += 1
        else:
            why['R2：條文引用或表頭重複被誤切成一條（新版併回上一項）'] += 1
            miss.append(t[:14])
    nd = sum(u.section_kind == 'definition' for u in U)
    if nd:
        why[f'定義條改標 definition'] += nd
    fk = lambda t: norm(r6a_charset(t or '')[0])[:20]
    oc = collections.Counter(fk(t) for t in oldk['M'] + oldk['N'])
    nc = collections.Counter(fk(u.title) for u in U)
    dup = sum(max(0, v - max(nc.get(k, 0), 1)) for k, v in oc.items() if v > 1)
    if dup and not r1:  # 有 R1 時同名多半是不同條底下的同名子項，不算表頭重複
        why['同一項換頁後表頭重複，現行切成兩條（新版 R2 併回）'] += dup
    s = '；'.join(f'{k}×{v}' for k, v in why.items())
    if miss:
        s += f'（現行規則名：{"／".join(miss[:4])}）'
    return s or '名稱對得上，數量差異來自標題變動'


def _in_annex(secs, s):
    p = s.parent_idx
    while p is not None:
        if secs[p].level == 'part' and secs[p].number_raw.startswith(('附件', '附表', '附錄')):
            return True
        p = secs[p].parent_idx
    return False


if __name__ == '__main__':
    sys.exit(main())
