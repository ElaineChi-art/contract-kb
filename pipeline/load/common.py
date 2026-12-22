"""載入步驟共用：讀原始層快照、登記 source_snapshot／raw_file，讓每筆資料都能追到原始檔。"""
import hashlib, json
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CURATION = ROOT / 'data' / 'curation'

# 資料源登記（REQ-02）：id → (raw 層目錄, 發布者, 名稱, 首頁, 授權, 可散布, 更新頻率)
SOURCES = {   # 一個原始層目錄＝一個資料源；文件種類另由 document.kind 區分
    'sali':        ('SALI Alliance', 'Legal Matter Standard Specification (LMSS)', 'https://github.com/sali-legal/LMSS', 'MIT', 1, '不定期（GitHub main 分支，無正式 release）'),
    'cuad':        ('The Atticus Project', 'Contract Understanding Atticus Dataset v1', 'https://www.atticusprojectai.org/cuad', 'CC-BY-4.0', 1, '一次性資料集'),
    'ey':          ('行政院消費者保護會', '定型化契約範本（開放資料 190）＋應記載及不得記載事項（開放資料 192）', 'https://www.ey.gov.tw/opendata/BF42D887A7B414E2/190', '政府資料開放授權條款-第1版', 1, '不定時'),
    'moj':         ('法務部全國法規資料庫', '中文法規（法律＋命令）', 'https://law.moj.gov.tw/api/Ch/Law/JSON', '政府資料開放授權條款-第1版', 1, '每月'),
    'commonpaper': ('Common Paper', 'Common Paper Standard Agreements', 'https://github.com/CommonPaper', 'CC-BY-4.0', 1, '改版另發新版本，舊版永久保留'),
    'curation':    ('contract-kb', '本庫人工整理（類型對應、中文用語、排除清單、審閱規則草稿）', 'local:data/curation', 'CC-BY-4.0', 1, '隨本庫版本'),
}

JURISDICTIONS = [('TW', '中華民國（台灣）', 'Taiwan'), ('SG', '新加坡', 'Singapore'), ('MY', '馬來西亞', 'Malaysia'),
                 ('HK', '香港', 'Hong Kong'), ('CN', '中華人民共和國', "People's Republic of China"), ('JP', '日本', 'Japan'),
                 ('GB-ENG', '英格蘭及威爾斯', 'England and Wales'), ('US-NY', '美國紐約州', 'New York'),
                 ('US-CA', '美國加州', 'California'), ('US-DE', '美國德拉瓦州', 'Delaware'), ('US', '美國（聯邦）', 'United States')]
PARTY_ROLES = [('supplier', '供應商'), ('distributor', '經銷商'), ('principal', '本人'), ('agent', '代理人')]


def sha(s):
    if isinstance(s, str):
        s = s.encode('utf-8')
    return hashlib.sha256(s).hexdigest()


@dataclass
class Snap:
    id: str
    dir: Path
    files: dict = field(default_factory=dict)   # name -> (Path, raw_file.id, url)
    upstream_version: str = None
    manifest: dict = None

    def path(self, name):
        return self.files[name][0]

    def file_id(self, name):
        return self.files[name][1]

    def url(self, name):
        return self.files[name][2]


_cache = {}


def snapshot(kb, raw_dir):
    """登記某原始層目錄的最新快照；同一次建庫只登記一次。"""
    if raw_dir in _cache:
        return _cache[raw_dir]
    from pipeline import raw
    d = raw.latest(raw_dir)
    m = raw.manifest(raw_dir)
    sid = f"{raw_dir}@{m['snapshot_id']}"
    msha = sha(json.dumps(m, ensure_ascii=False, sort_keys=True))
    prov = {'fetch': 'pipeline'}.get(m.get('provenance') or 'fetch', m.get('provenance'))   # 原始層寫 fetch＝本管線自動抓取
    kb.execute('INSERT INTO source_snapshot (id,source_id,snapshot_id,fetched_at,upstream_version,provenance,manifest_sha256) VALUES (?,?,?,?,?,?,?)',
               (sid, raw_dir, m['snapshot_id'], _iso(m['fetched_at']), _uv(m.get('upstream_version')), prov, msha))
    s = Snap(sid, Path(d), upstream_version=_uv(m.get('upstream_version')), manifest=m)
    for f in m['files']:
        cur = kb.execute('INSERT INTO raw_file (snapshot_id,name,url,sha256,bytes) VALUES (?,?,?,?,?)',
                         (sid, f['name'], f.get('url'), f['sha256'], f['bytes']))
        s.files[f['name']] = (Path(d) / f['name'], cur.lastrowid, f.get('url'))
    _cache[raw_dir] = s
    return s


def reset_cache():
    _cache.clear()


def _uv(v):
    if v is None or isinstance(v, str):
        return v
    return json.dumps(v, ensure_ascii=False, sort_keys=True)[:2000]


def _iso(t):
    return t if 'T' in t else t[:4] + '-' + t[4:6] + '-' + t[6:8] + 'T' + t[9:11] + ':' + t[11:13] + ':' + t[13:15] + 'Z'


def run_registry(kb):
    for sid, (pub, title, url, lic, red, freq) in SOURCES.items():
        kb.execute('INSERT INTO source (id,publisher,title,homepage_url,license,redistributable,update_frequency) VALUES (?,?,?,?,?,?,?)',
                   (sid, pub, title, url, lic, red, freq))
    kb.executemany('INSERT INTO jurisdiction VALUES (?,?,?)', JURISDICTIONS)
    kb.executemany('INSERT INTO party_role VALUES (?,?)', PARTY_ROLES)
    # 本庫整理也登記成快照：指紋＝整理檔與規則程式的合併指紋（換了內容就是新版）
    files = sorted(p for p in CURATION.rglob('*') if p.is_file()) + sorted((ROOT / 'pipeline' / 'curation').glob('*.py'))
    digest = sha(''.join(sha(p.read_bytes()) for p in files))
    snap = 'curation@' + digest[:12]
    kb.execute('INSERT INTO source_snapshot (id,source_id,snapshot_id,fetched_at,upstream_version,provenance,manifest_sha256) VALUES (?,?,?,?,?,?,?)',
               (snap, 'curation', digest[:12], '1970-01-01T00:00:00Z', None, 'local-curation', digest))
    for p in files:
        kb.execute('INSERT INTO raw_file (snapshot_id,name,url,sha256,bytes) VALUES (?,?,?,?,?)',
                   (snap, str(p.relative_to(ROOT)), None, sha(p.read_bytes()), p.stat().st_size))
    return {'sources': len(SOURCES), 'curation_files': len(files)}


def clause_zh(source_id):
    """人工補的條款類型中文名（data/curation/clause_type_zh_tw.tsv）：官方沒有中文名時才用。"""
    import csv
    return {r['label_en']: r['label_zh_tw'] for r in csv.DictReader(open(CURATION / 'clause_type_zh_tw.tsv', encoding='utf-8'), delimiter='\t')
            if r['source_id'] == source_id}
