-- contract-kb 知識庫結構（所有契約類型共用）
-- 原則：每筆資料都可追到來源；規則必須有適用範圍；寧可不檢查，也不套錯規則。
PRAGMA foreign_keys = ON;

-- ① 來源：任何資料都必須掛在一個來源底下
CREATE TABLE source (
  id            TEXT PRIMARY KEY,              -- 例：sali-lmss、cuad-v1、moj-chlaw
  publisher     TEXT NOT NULL,                 -- 發布機關／組織
  title         TEXT NOT NULL,
  url           TEXT NOT NULL,
  license       TEXT NOT NULL,                 -- 授權（SPDX 或政府開放授權）
  redistributable INTEGER NOT NULL CHECK (redistributable IN (0,1)), -- 0＝只能本機（例：課程範本）
  retrieved_at  TEXT NOT NULL,                 -- ISO 8601
  version       TEXT,                          -- 來源自己標的版本／更新日
  sha256        TEXT NOT NULL                  -- 原始檔指紋
);

-- ② 法條（全國法規資料庫等），逐條、帶版本
CREATE TABLE law_article (
  id            TEXT PRIMARY KEY,              -- 例：TW:民法:103
  source_id     TEXT NOT NULL REFERENCES source(id),
  jurisdiction  TEXT NOT NULL,                 -- TW、SG、MY、US-NY…
  law_name      TEXT NOT NULL,
  article_no    TEXT NOT NULL,
  text          TEXT NOT NULL,                 -- 逐字原文
  amended_on    TEXT,                          -- 法規最後修正日
  sha256        TEXT NOT NULL,                 -- 條文指紋：變了就觸發規則重審
  UNIQUE (jurisdiction, law_name, article_no)
);

-- ③ 契約類型（對應 SALI 代碼），樹狀
CREATE TABLE contract_type (
  id            TEXT PRIMARY KEY,              -- 例：sali:RBRk57HnoeUG7VzVl0wovTe
  source_id     TEXT NOT NULL REFERENCES source(id),
  parent_id     TEXT REFERENCES contract_type(id),
  label_en      TEXT NOT NULL,
  label_zh      TEXT,
  definition    TEXT,
  playbook_status TEXT NOT NULL DEFAULT 'none' CHECK (playbook_status IN ('none','draft','reviewed','official')),
  label_zh_source TEXT                          -- sali-owl（機器翻譯）／kb-curation（本庫依台灣用語校訂）
);
-- 類型辨識特徵：判斷類型時必須有證據
CREATE TABLE type_signal (
  id            INTEGER PRIMARY KEY,
  contract_type_id TEXT NOT NULL REFERENCES contract_type(id),
  kind          TEXT NOT NULL CHECK (kind IN ('title','party_role','clause','phrase','negative')),
  pattern       TEXT NOT NULL,                 -- 正規表示式（不內嵌旗標）
  flags         TEXT NOT NULL DEFAULT 'i',      -- JS／Python 共用旗標
  lang          TEXT NOT NULL DEFAULT 'en',
  weight        REAL NOT NULL,
  note          TEXT,
  source_id     TEXT NOT NULL REFERENCES source(id)
);
-- 容易混淆的類型組（例：代理 vs 經銷）→ 不確定就停下來問
CREATE TABLE confusable_pair (
  a TEXT NOT NULL REFERENCES contract_type(id),
  b TEXT NOT NULL REFERENCES contract_type(id),
  distinguishing_test TEXT NOT NULL,           -- 區分方式（例：以誰的名義、是否買斷）
  source_id TEXT NOT NULL REFERENCES source(id),
  PRIMARY KEY (a,b)
);

-- ④ 條款類型（SALI、CUAD），可互相對應
CREATE TABLE clause_type (
  id            TEXT PRIMARY KEY,              -- 例：sali:…、cuad:Governing Law
  source_id     TEXT NOT NULL REFERENCES source(id),
  parent_id     TEXT REFERENCES clause_type(id),
  label_en      TEXT NOT NULL,
  label_zh      TEXT,
  definition    TEXT
);
CREATE TABLE clause_type_map (
  a TEXT NOT NULL REFERENCES clause_type(id),
  b TEXT NOT NULL REFERENCES clause_type(id),
  relation TEXT NOT NULL CHECK (relation IN ('exact','broader','narrower','related')),
  PRIMARY KEY (a,b)
);

-- ⑤ 範本與真實合約（逐段，段落標條款類型）
CREATE TABLE document (
  id            TEXT PRIMARY KEY,
  source_id     TEXT NOT NULL REFERENCES source(id),
  kind          TEXT NOT NULL CHECK (kind IN ('template','mandatory_items','real_contract','stat_table')),
  contract_type_id TEXT REFERENCES contract_type(id),
  title         TEXT NOT NULL,
  jurisdiction  TEXT,
  url           TEXT,
  effective_on  TEXT,
  sha256        TEXT NOT NULL,
  excluded_reason TEXT                         -- 不納入統計的原因（人工逐份檢視）
);
CREATE TABLE segment (
  id            INTEGER PRIMARY KEY,
  document_id   TEXT NOT NULL REFERENCES document(id),
  seq           INTEGER NOT NULL,
  heading       TEXT,
  text          TEXT NOT NULL,
  clause_type_id TEXT REFERENCES clause_type(id),
  label_source  TEXT,                          -- 誰標的：cuad-lawyer、rule、human
  UNIQUE (document_id, seq)
);

-- ⑥ 審閱規則（Playbook）。沒有適用範圍就不准存在。
CREATE TABLE rule (
  id            TEXT PRIMARY KEY,              -- 例：DIST-TERR-001
  title_zh      TEXT NOT NULL,
  clause_type_id TEXT REFERENCES clause_type(id),
  check_kind    TEXT NOT NULL CHECK (check_kind IN ('deterministic','ai_with_quote','human')),
  check_spec    TEXT NOT NULL,                 -- JSON：程式怎麼檢查／AI 要找什麼／人要看什麼
  pos_preferred TEXT, pos_fallback TEXT, pos_unacceptable TEXT, escalate_when TEXT,
  severity      TEXT NOT NULL CHECK (severity IN ('high','medium','low','info')),
  prerequisite  TEXT,                          -- 套用前須先確認的事項（例：是否屬民法代辦商）
  status        TEXT NOT NULL CHECK (status IN ('draft','reviewed','official','needs_recheck','retired')),  -- official＝官方公告原文機械轉換
  reviewed_by   TEXT, reviewed_on TEXT,
  version       INTEGER NOT NULL DEFAULT 1
);
-- 適用範圍：每條規則至少一筆；欄位 NULL＝不限（但 contract_type 不准 NULL，除非 universal=1）
CREATE TABLE rule_scope (
  rule_id       TEXT NOT NULL REFERENCES rule(id),
  universal     INTEGER NOT NULL DEFAULT 0 CHECK (universal IN (0,1)),
  contract_type_id TEXT REFERENCES contract_type(id),
  jurisdiction  TEXT,                          -- 準據法
  party_role    TEXT,                          -- principal/agent/supplier/distributor/…
  valid_from    TEXT, valid_to TEXT,
  include_descendants INTEGER NOT NULL DEFAULT 0 CHECK (include_descendants IN (0,1)), -- 預設精確比對；子類型要逐條明示
  CHECK (universal = 1 OR contract_type_id IS NOT NULL),
  CHECK (party_role IS NULL OR party_role IN ('supplier','distributor','principal','agent'))
);
-- 依據：每條規則至少一筆，且要附逐字引文（程式會核對引文確實在來源中）
CREATE TABLE rule_basis (
  rule_id       TEXT NOT NULL REFERENCES rule(id),
  kind          TEXT NOT NULL CHECK (kind IN ('law','template','market_stat','case','course')),
  role          TEXT NOT NULL CHECK (role IN ('governing_law','market_effect','reference')),
                -- governing_law：僅於準據法相同時適用（範圍必須限該法域）；market_effect：依市場效果適用，與準據法無關；reference：僅供參考，不得作為立場依據
  ref_id        TEXT NOT NULL,                 -- law_article.id / document.id / 統計表 id
  quote         TEXT NOT NULL,                 -- 逐字引文
  quote_sha256  TEXT NOT NULL,
  basis_sha256  TEXT                           -- 建立時依據全文指紋；不一致＝來源變了
);

-- ⑦ 多約關係與交叉檢查
CREATE TABLE relation_type (
  id TEXT PRIMARY KEY,                         -- same_party_multi_territory, master_child, amendment, upstream_downstream, renewal, group
  label_zh TEXT NOT NULL,
  description TEXT NOT NULL
);
CREATE TABLE cross_check (
  id TEXT PRIMARY KEY,
  relation_type_id TEXT NOT NULL REFERENCES relation_type(id),
  title_zh TEXT NOT NULL,
  clause_type_ids TEXT NOT NULL,               -- JSON array：要拿哪些條款互相比
  check_kind TEXT NOT NULL CHECK (check_kind IN ('deterministic','ai_with_quote','human')),
  check_spec TEXT NOT NULL,
  severity TEXT NOT NULL CHECK (severity IN ('high','medium','low','info'))
);

-- ⑧ 測試答案（公開的放這裡；她的真實案件只在本機另一個檔）
CREATE TABLE gold (
  id INTEGER PRIMARY KEY,
  source_id TEXT NOT NULL REFERENCES source(id),
  document_id TEXT REFERENCES document(id),
  task TEXT NOT NULL,                          -- clause_extract / type_classify / cross_conflict
  label TEXT NOT NULL,
  answer TEXT NOT NULL                         -- JSON
);

-- ⑨ 審閱紀錄（每次審閱套用了哪些規則、為什麼、誰確認）
CREATE TABLE review_log (
  id INTEGER PRIMARY KEY,
  at TEXT NOT NULL,
  contract_fingerprint TEXT NOT NULL,          -- 只存指紋，不存契約內容
  kb_version TEXT NOT NULL,
  decided_type TEXT, decided_by TEXT,          -- 類型是程式判斷還是人確認
  rules_applied TEXT NOT NULL,                 -- JSON
  rules_excluded TEXT NOT NULL,                -- JSON：被排除的規則與原因
  confirmed_by TEXT
);

CREATE TABLE kb_meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
