"""產生瀏覽頁的中文首頁（viewer/templates/index.html）。Datasette 網址把中文編成 ~XX，這裡統一算好。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def t(s):
    return ''.join(c if (c.isascii() and (c.isalnum() or c in '_-')) else ''.join(f'~{b:02X}' for b in c.encode()) for c in s)


sys.path.insert(0, str(ROOT))
from pipeline.catalog import VIEWS, SEARCH  # noqa: E402

cards = '\n'.join(f'<a class="card" href="/kb/{t(v)}"><b>{name}</b><span>{d}</span></a>' for v, name, d in VIEWS)
forms = '\n'.join(f'''<form class="s" action="/kb/{t(q)}" method="get"><label>{lab}</label>
<input name="{p}" placeholder="例：{ex}" required><button>查</button></form>''' for q, p, lab, ex in SEARCH)
html = '''{% extends "base.html" %}
{% block title %}契約知識庫（本機）{% endblock %}
{% block extra_head %}<style>
.wrap{max-width:1100px} h1{margin-bottom:.2em} .sub{color:#555;margin-top:0}
h2{margin-top:1.6em;border-left:6px solid #276890;padding-left:.5em}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:12px}
.card{display:block;border:1px solid #ccd;border-radius:8px;padding:12px 14px;text-decoration:none;color:#222;background:#fff}
.card:hover{border-color:#276890;box-shadow:0 1px 4px rgba(0,0,0,.12)} .card b{display:block;font-size:1.1em;color:#276890;margin-bottom:4px}
.card span{font-size:.92em;color:#555;display:block} a.card:link,a.card:visited{text-decoration:none}
form.s{display:flex;gap:8px;align-items:center;margin:8px 0} form.s label{width:11em;font-weight:600}
form.s input{flex:1;max-width:420px;padding:6px 8px;font-size:1em} form.s button{padding:6px 16px}
#ver{background:#fff;border:1px solid #ccd;border-radius:8px;padding:10px 14px} .muted{color:#777;font-size:.9em}
</style>{% endblock %}
{% block content %}<div class="wrap">
<h1>契約知識庫</h1><p class="sub">資料只在這台電腦（127.0.0.1），不上傳任何地方。</p>
<h2>一眼看完</h2><div class="grid">
''' + cards + '''
</div>
<h2>找東西</h2>
''' + forms + '''
<h2>系統狀態</h2><div id="ver">讀取中…</div>
<p><a href="/state/''' + t('建庫紀錄') + '''">每次自動建庫的結果</a>　·　<a href="/state/''' + t('依據原文變動') + '''">依據原文變動（哪些規則要重看）</a>　·　<a href="/kb/''' + t('版本資訊') + '''">版本詳細</a></p>
<p class="muted">工程用：<a href="/kb">正式庫全部資料表</a>　·　<a href="/state">狀態庫資料表</a></p>
<script>
fetch('/kb/''' + t('版本資訊') + '''.json?_shape=objects').then(r=>r.json()).then(j=>{
 const m=Object.fromEntries(j.rows.map(r=>[r['項目'],r['值']]));
 fetch('/state/''' + t('建庫紀錄') + '''.json?_shape=objects&_size=1').then(r=>r.json()).then(s=>{
  const b=s.rows[0]||{};
  document.getElementById('ver').innerHTML='目前版本 <b>'+m.kb_version+'</b>，建於 '+(m.built_at||'')+
   '<br>最近一次自動建庫：'+(b['開始']||'')+'，結果 <b>'+(b['結果']||'')+'</b>'+(b['備註']?'（'+b['備註']+'）':'');
 });
}).catch(()=>{document.getElementById('ver').textContent='讀不到版本資訊';});
</script>
</div>{% endblock %}'''
(ROOT / 'viewer' / 'templates' / 'index.html').write_text(html, encoding='utf-8')
print('ok')
