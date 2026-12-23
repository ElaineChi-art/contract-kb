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
    'contractnli': ('Stanford NLP／Hitachi America', 'ContractNLI：607 份保密契約 × 17 個假設（蘊含／矛盾／未提及＋證據段落）', 'https://stanfordnlp.github.io/contract-nli/', 'CC-BY-4.0', 1, '一次性資料集（2022-02-11 後未更新）'),
    'acord':       ('The Atticus Project', 'ACORD：律師查詢 × 條款配對與 1–5 星評分', 'https://huggingface.co/datasets/theatticusproject/acord', 'CC-BY-4.0', 1, '一次性資料集'),
    'maud':        ('The Atticus Project', 'MAUD v1：併購協議交易要點問答', 'https://huggingface.co/datasets/theatticusproject/maud', 'CC-BY-4.0', 1, '一次性資料集'),
    'fsc':         ('金融監督管理委員會', '最新法令函釋（RSS，最新 20 則；本庫每週累積）', 'https://data.gov.tw/dataset/10294', '政府資料開放授權條款-第1版', 1, '不定期'),
    'fscbank':     ('金融監督管理委員會銀行局', '銀行局行政函釋全文資料集（含廢止註記）', 'https://data.gov.tw/dataset/135272', '政府資料開放授權條款-第1版', 1, '每月'),
    'ledgar':      ('Tuggener et al.（LexGLUE 收錄）', 'LEDGAR：SEC 合約條款 100 類主題標籤（僅供訓練評測）', 'https://huggingface.co/datasets/coastalcph/lex_glue',
                    '待確認：HF 卡片 YAML 標 cc-by-4.0，但卡片 Licensing Information 寫 More Information Needed', 1, '一次性資料集'),
    'curation':    ('contract-kb', '本庫人工整理（類型對應、中文用語、排除清單、審閱規則草稿）', 'local:data/curation', 'CC-BY-4.0', 1, '隨本庫版本'),
}

# 授權狀態與出處註記（CC BY 4.0 與政府資料開放授權都要求註明出處）。未列者＝已確認、可當審閱依據。
LICENSE_STATUS = {'ledgar': ('unconfirmed', 'training_eval_only')}
ATTRIBUTION = {
    'sali': 'SALI Alliance, Legal Matter Standard Specification (LMSS), MIT License.',
    'cuad': 'The Atticus Project, Contract Understanding Atticus Dataset (CUAD) v1, CC BY 4.0.',
    'ey': '資料來源：行政院消費者保護會（政府資料開放平臺），依政府資料開放授權條款－第1版提供。',
    'moj': '資料來源：法務部全國法規資料庫，依政府資料開放授權條款－第1版提供。',
    'commonpaper': 'Common Paper Standard Agreements, CC BY 4.0.',
    'contractnli': 'Koreeda & Manning (2021), ContractNLI: A Dataset for Document-level NLI for Contracts, Findings of EMNLP 2021; Hitachi America, Ltd.; CC BY 4.0.',
    'acord': 'Wang et al., ACORD: Atticus Clause Retrieval Dataset, The Atticus Project, CC BY 4.0.',
    'maud': 'The Atticus Project, Merger Agreement Understanding Dataset (MAUD) v1, CC BY 4.0.',
    'fsc': '資料來源：金融監督管理委員會「最新法令函釋」（政府資料開放平臺 10294），依政府資料開放授權條款－第1版提供。',
    'fscbank': '資料來源：金融監督管理委員會銀行局「行政函釋全文資料集」（政府資料開放平臺 135272），依政府資料開放授權條款－第1版提供。',
    'ledgar': 'Tuggener et al. (2020), LEDGAR, LREC 2020；經 Chalkidis et al. (2022) LexGLUE 收錄。授權待確認，僅供訓練評測。',
    'curation': 'contract-kb 本庫整理，CC BY 4.0。',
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


def snapshots_all(kb, raw_dir):
    """滾動式來源（RSS）：登記本機所有快照（舊→新），回傳 [Snap]；最後一個就是 LATEST。"""
    from pipeline import raw
    latest = snapshot(kb, raw_dir)
    out = []
    for sid in raw.list_snapshots(raw_dir):
        m = raw.manifest(raw_dir, sid)
        if f"{raw_dir}@{sid}" == latest.id:
            out.append(latest)
            continue
        if raw.verify(raw_dir, sid):
            raise ValueError(f'{raw_dir} 快照 {sid} 指紋不符，不可使用')
        key = f"{raw_dir}@{sid}"
        prov = {'fetch': 'pipeline'}.get(m.get('provenance') or 'fetch', m.get('provenance'))
        kb.execute('INSERT INTO source_snapshot (id,source_id,snapshot_id,fetched_at,upstream_version,provenance,manifest_sha256) VALUES (?,?,?,?,?,?,?)',
                   (key, raw_dir, sid, _iso(m['fetched_at']), _uv(m.get('upstream_version')), prov, sha(json.dumps(m, ensure_ascii=False, sort_keys=True))))
        d = raw.source_dir(raw_dir) / sid
        s = Snap(key, d, upstream_version=_uv(m.get('upstream_version')), manifest=m)
        for f in m['files']:
            cur = kb.execute('INSERT INTO raw_file (snapshot_id,name,url,sha256,bytes) VALUES (?,?,?,?,?)', (key, f['name'], f.get('url'), f['sha256'], f['bytes']))
            s.files[f['name']] = (d / f['name'], cur.lastrowid, f.get('url'))
        out.append(s)
    out.sort(key=lambda s: raw._sort_key(s.id.split('@', 1)[1]))
    return out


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
        st, scope = LICENSE_STATUS.get(sid, ('confirmed', 'review'))
        kb.execute('''INSERT INTO source (id,publisher,title,homepage_url,license,redistributable,update_frequency,license_status,use_scope,attribution)
                      VALUES (?,?,?,?,?,?,?,?,?,?)''', (sid, pub, title, url, lic, red, freq, st, scope, ATTRIBUTION.get(sid)))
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
