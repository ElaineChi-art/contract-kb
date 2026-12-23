"""把正式庫輸出成可放在靜態網站（GitHub Pages）的雲端瀏覽頁。

做法：瀏覽器內跑 SQLite（web/vendor 的 sql.js-httpvfs），資料庫切成小檔放網站上，
查詢時只用 HTTP Range 抓需要的頁面，不必整個下載。不需要伺服器、不花錢。

  python tools/web_export.py --kb data/build/kb.sqlite --state data/state/state.sqlite --out site

輸出：
  site/index.html、app.js、vendor/    瀏覽頁本體（從 web/ 複製）
  site/catalog.json                    中文總覽、搜尋表單、預存查詢、資料表清單
  site/config.json                     資料庫切片設定（每版一個資料夾，避免瀏覽器快取到舊版切片）
  site/db/<版本指紋>/kb.sqlite.000…   資料庫切片
"""
import argparse, hashlib, json, os, re, shutil, sqlite3, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pipeline.catalog import VIEWS, SEARCH  # noqa: E402

CHUNK = int(os.environ.get('KB_CHUNK_MB', '32')) * 1024 * 1024   # 每個切片 32MB（GitHub 單檔上限 100MB）；測試可用小切片強制跨界
# GitHub Pages 會把 octet-stream 等型別 gzip 壓縮，Range 就讀到壓縮後的位元組（資料庫變亂碼）；
# image/png 不壓縮（2026-12-23 實測），所以切片檔名加 .png。部署後 workflow 會再驗一次。
SUFFIX = '.png'
STATE_TABLES = ('build_run', 'change_event', 'rule_history', 'basis_fingerprint', 'review_log')


def build_db(kb: Path, state: Path, dst: Path):
    src = sqlite3.connect(f'file:{kb}?mode=ro', uri=True)
    out = sqlite3.connect(str(dst), uri=True)   # uri=True 才能用唯讀方式 ATTACH 狀態庫
    src.backup(out)
    src.close()
    out.execute('ATTACH DATABASE ? AS st', (f'file:{state}?mode=ro',))
    have = {r[0] for r in out.execute("SELECT name FROM st.sqlite_master WHERE type='table'")}
    copied = []
    for t in STATE_TABLES:
        if t in have:
            out.execute(f'CREATE TABLE "state_{t}" AS SELECT * FROM st."{t}"')
            copied.append(t)
    out.commit()
    out.execute('DETACH DATABASE st')
    out.execute('PRAGMA journal_mode=DELETE')
    # 不可 VACUUM：law_article 沒有整數主鍵，VACUUM 會重編隱藏的 rowid，外部內容全文索引（law_fts）就對錯條文
    for t in ('section_fts', 'rule_fts', 'law_fts', 'ruling_fts'):
        out.execute(f"INSERT INTO {t}({t}, rank) VALUES('integrity-check', 1)")   # rank=1：連同內容表一起比對，不一致直接報錯
    page = out.execute('PRAGMA page_size').fetchone()[0]
    meta = dict(out.execute('SELECT key, value FROM kb_meta'))
    tables = [r[0] for r in out.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view') ORDER BY name")]
    out.close()
    return page, meta, tables, copied


def catalog(meta, tables, copied):
    md = json.loads((ROOT / 'viewer' / 'metadata.json').read_text(encoding='utf-8'))
    queries = []
    for dbname in ('kb', 'state'):
        for name, q in md['databases'][dbname].get('queries', {}).items():
            sql = q['sql']
            if dbname == 'state':
                for t in copied:
                    sql = re.sub(rf'\b{t}\b', f'state_{t}', sql)
            params = list(dict.fromkeys(re.findall(r':([^\s,()\'|=<>]+)', sql)))
            queries.append({'name': name, 'sql': sql, 'params': params, 'description': q.get('description', '')})
    tmeta = md['databases']['kb']['tables']
    shown = [{'name': t, 'title': tmeta.get(t, {}).get('title', t)} for t in tables
             if not tmeta.get(t, {}).get('hidden') and not t.startswith(('sqlite_', 'state_')) and '_fts' not in t]
    shown += [{'name': f'state_{t}', 'title': f'狀態庫：{t}'} for t in copied]
    return {'version': meta.get('kb_version'), 'built_at': meta.get('built_at'),
            'views': [{'name': v, 'title': n, 'description': d} for v, n, d in VIEWS],
            'searches': [{'query': q, 'param': p, 'label': lab, 'example': ex} for q, p, lab, ex in SEARCH],
            'queries': queries, 'tables': shown}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--kb', default=str(ROOT / 'data/build/kb.sqlite'))
    ap.add_argument('--state', default=str(ROOT / 'data/state/state.sqlite'))
    ap.add_argument('--out', default=str(ROOT / 'site'))
    a = ap.parse_args(argv)
    out = Path(a.out)
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(ROOT / 'web', out)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        db = Path(tmp) / 'web.sqlite'
        page, meta, tables, copied = build_db(Path(a.kb), Path(a.state), db)
        cat = catalog(meta, tables, copied)
        # 驗證每個預存查詢在輸出的資料庫上都能執行（參數給空字串；FTS 查詢給一個常見詞）
        con = sqlite3.connect(db)
        for q in cat['queries']:
            args = {p: ('契約' if 'MATCH' in q['sql'] else '') for p in q['params']}
            con.execute('EXPLAIN ' + q['sql'], args)
        con.close()
        # 資料夾名＝網頁資料庫本身的指紋：只要位元組有變（含每週的建庫紀錄），網址就不同，瀏覽器不會混用新舊切片
        h = hashlib.sha256()
        with open(db, 'rb') as f:
            for b in iter(lambda: f.read(1 << 20), b''):
                h.update(b)
        tag = h.hexdigest()[:12]
        ddir = out / 'db' / tag
        ddir.mkdir(parents=True)
        size = db.stat().st_size
        n = 0
        with open(db, 'rb') as f:
            while True:
                b = f.read(CHUNK)
                if not b:
                    break
                (ddir / f'kb.sqlite.{n:03d}{SUFFIX}').write_bytes(b)
                n += 1
    cfg = {'serverMode': 'chunked', 'requestChunkSize': page, 'databaseLengthBytes': size,
           'serverChunkSize': CHUNK, 'urlPrefix': f'db/{tag}/kb.sqlite.', 'urlSuffix': SUFFIX, 'suffixLength': 3, 'cacheBust': tag}
    (out / 'config.json').write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding='utf-8')
    (out / 'catalog.json').write_text(json.dumps(cat, ensure_ascii=False, indent=1), encoding='utf-8')
    (out / '.nojekyll').write_text('')
    print(f'雲端瀏覽頁 → {out}（資料庫 {size/1e6:.0f}MB，{n} 個切片，版本 {cat["version"]}）')


if __name__ == '__main__':
    main()
