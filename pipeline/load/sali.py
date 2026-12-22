"""SALI LMSS：契約類型（Agreements 子樹）、條款類型（Contractual Clause 子樹）。
中文名：OWL 的 zh-cn altLabel（機器翻譯，轉台灣繁體）→ 再以 data/curation/sali_type_zh_tw.tsv 校訂（標示來源）。"""
import csv, re, collections
import xml.etree.ElementTree as ET
import opencc
from .common import snapshot, CURATION, clause_zh

T2 = opencc.OpenCC('s2twp')
csv.field_size_limit(10 ** 9)
LAB = 'http://www.w3.org/2000/01/rdf-schema#label'
DEF = 'http://www.w3.org/2004/02/skos/core#definition'
NS = {'owl': 'http://www.w3.org/2002/07/owl#', 'rdf': 'http://www.w3.org/1999/02/22-rdf-syntax-ns#', 'skos': 'http://www.w3.org/2004/02/skos/core#'}
XL = '{http://www.w3.org/XML/1998/namespace}lang'


def q(s):
    return (s or '').strip().strip("'")


def owl_zh(path):
    out = {}
    for c in ET.parse(path).getroot().iter('{%s}Class' % NS['owl']):
        e = c.get('{%s}about' % NS['rdf'])
        for a in c.findall('skos:altLabel', NS):
            if (a.get(XL) or '').lower().startswith('zh') and a.text:
                out[e] = T2.convert(a.text.strip())
                break
    return out


def run(kb):
    s = snapshot(kb, 'sali')
    zh = owl_zh(s.path('LMSS.owl'))
    rows = list(csv.DictReader(open(s.path('LMSS.csv'), encoding='utf-8-sig')))
    by = {r['Entity']: r for r in rows}
    parents = {e: [x for x in re.split(r'[\t|]', r['Superclass(es)'] or '') if x.strip()] for e, r in by.items()}
    kids = collections.defaultdict(list)
    for e, ps in parents.items():
        for x in ps:
            kids[x].append(e)
    name = {q(r[LAB]): e for e, r in by.items()}
    override = {r['label_en']: r['label_zh_tw'] for r in csv.DictReader(open(CURATION / 'sali_type_zh_tw.tsv', encoding='utf-8'), delimiter='\t')}
    czh = clause_zh('sali')
    sid = lambda e: 'sali:' + e.rsplit('/', 1)[-1]
    out = {}
    for table, root in (('contract_type', 'Agreements'), ('clause_type', 'Contractual Clause')):
        members, stack = [name[root]], list(kids.get(name[root], []))
        while stack:
            x = stack.pop()
            if x not in members:
                members.append(x)
                stack += kids.get(x, [])
        keep, order, seen = set(members), [], set()

        def visit(e):
            if e in seen:
                return
            seen.add(e)
            for pp in parents.get(e, []):
                if pp in keep:
                    visit(pp)
            order.append(e)
        for e in sorted(members):
            visit(e)
        dup = collections.Counter(q(by[e][LAB]) for e in order)
        n = 0
        for e in order:
            r = by[e]
            label = q(r[LAB])
            if dup[label] > 1 and table == 'clause_type':
                label = f'{label} [{e.rsplit("/", 1)[-1][:6]}]'   # SALI 偶有同名不同義的條款，標上代碼區分
            par = next((pp for pp in parents.get(e, []) if pp in keep), None)
            if table == 'contract_type':
                lz, src = (override[label], 'kb-curation') if label in override else (zh.get(e), 'sali-owl')
                assert lz, f'契約類型缺中文名：{label}（請補 data/curation/sali_type_zh_tw.tsv）'
                kb.execute('INSERT INTO contract_type (id,source_id,parent_id,label_en,label_zh,label_zh_source,definition) VALUES (?,?,?,?,?,?,?)',
                           (sid(e), 'sali', sid(par) if par else None, label, lz, src, q(r.get(DEF)) or None))
            else:
                lz, src = (zh[e], 'sali-owl') if zh.get(e) else (czh.get(label), 'kb-curation')
                assert lz, f'條款類型缺中文名：{label}（請補 data/curation/clause_type_zh_tw.tsv）'
                kb.execute('INSERT INTO clause_type (id,source_id,parent_id,label_en,label_zh,label_zh_source,definition) VALUES (?,?,?,?,?,?,?)',
                           (sid(e), 'sali', sid(par) if par else None, label, lz, src, q(r.get(DEF)) or None))
            n += 1
        out[table] = n
    return out
