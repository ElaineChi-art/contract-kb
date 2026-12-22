"""全國法規資料庫：法規（law）＋逐條（law_article）。已廢止法規保留並標 abandoned；條文「（刪除）」標 is_deleted。"""
import json, re, zipfile
from .common import snapshot
from pipeline.clean.dates import to_iso


def norm_no(s):
    return re.sub(r'\s+', '', s or '').replace('第', '').replace('條', '')


def run(kb):
    s = snapshot(kb, 'moj')
    out = {}
    for zf, jf, level in (('ChLaw.zip', 'ChLaw.json', 'law'), ('ChOrder.zip', 'ChOrder.json', 'order')):
        d = json.loads(zipfile.ZipFile(s.path(zf)).read(jf).decode('utf-8-sig'))
        nlaw = nart = 0
        for law in d['Laws']:
            name = law['LawName'].strip()
            lid = f'TW:{name}'
            if kb.execute('SELECT 1 FROM law WHERE id=?', (lid,)).fetchone():
                raise ValueError(f'法規名稱重複：{name}（法律與命令同名？）')
            mod_raw = (law.get('LawModifiedDate') or '').strip()
            kb.execute('INSERT INTO law (id,jurisdiction,name,level,category,modified_on,abandoned,snapshot_id) VALUES (?,?,?,?,?,?,?,?)',
                       (lid, 'TW', name, level, law.get('LawCategory'), to_iso(mod_raw) if mod_raw else None,
                        1 if (law.get('LawAbandonNote') or '').strip() else 0, s.id))
            nlaw += 1
            for a in law.get('LawArticles', []):
                if a.get('ArticleType') != 'A' or not a.get('ArticleNo'):
                    continue
                no = norm_no(a['ArticleNo'])
                txt = (a['ArticleContent'] or '').replace('\r\n', '\n').strip()
                deleted = 1 if re.fullmatch(r'[（(]\s*刪除\s*[)）]', txt) else 0
                kb.execute('INSERT INTO law_article (id,law_id,article_no,text,is_deleted) VALUES (?,?,?,?,?)',
                           (f'{lid}:{no}', lid, no, txt, deleted))
                nart += 1
        out[level] = {'laws': nlaw, 'articles': nart, 'update_date': d.get('UpdateDate')}
    return out
