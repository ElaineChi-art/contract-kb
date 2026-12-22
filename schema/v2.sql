-- 契約知識庫 schema v2（2026-12-22）
-- 依據：docs/01_需求與範圍.md；資料庫設計稽核的 14 項修正。
-- 原則：第三正規化；每表有主鍵；關聯一律宣告外鍵（不藏在文字／JSON）；日期 ISO-8601；值域用 CHECK 或代碼表。
-- 命名：表名單數小寫底線；主鍵 id；外鍵「<表>_id」；日期欄以 _on（日）／_at（時間）結尾；中文欄只出現在 view。
PRAGMA foreign_keys = ON;

-- ───────── 代碼表 ─────────
CREATE TABLE jurisdiction (
  code     TEXT PRIMARY KEY CHECK (code GLOB '[A-Z][A-Z]*' OR code GLOB '[A-Z][A-Z]-[A-Z]*'),
  name_zh  TEXT NOT NULL,
  name_en  TEXT NOT NULL
);
CREATE TABLE party_role (
  code     TEXT PRIMARY KEY,
  name_zh  TEXT NOT NULL
);

-- ───────── 來源與原始層 ─────────
CREATE TABLE source (
  id               TEXT PRIMARY KEY,
  publisher        TEXT NOT NULL,
  title            TEXT NOT NULL,
  homepage_url     TEXT NOT NULL CHECK (homepage_url LIKE 'http%' OR homepage_url LIKE 'local:%'),
  license          TEXT NOT NULL CHECK (license <> ''),
  redistributable  INTEGER NOT NULL CHECK (redistributable IN (0,1)),
  update_frequency TEXT NOT NULL
);
CREATE TABLE source_snapshot (
  id               TEXT PRIMARY KEY,                    -- <source_id>@<snapshot_id>
  source_id        TEXT NOT NULL REFERENCES source(id),
  snapshot_id      TEXT NOT NULL,
  fetched_at       TEXT NOT NULL CHECK (fetched_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T*'),
  upstream_version TEXT,
  provenance       TEXT NOT NULL CHECK (provenance IN ('pipeline','legacy-manual-download','local-curation')),
  manifest_sha256  TEXT NOT NULL CHECK (length(manifest_sha256) = 64),
  UNIQUE (source_id, snapshot_id)
);
CREATE TABLE raw_file (
  id           INTEGER PRIMARY KEY,
  snapshot_id  TEXT NOT NULL REFERENCES source_snapshot(id),
  name         TEXT NOT NULL,
  url          TEXT,
  sha256       TEXT NOT NULL CHECK (length(sha256) = 64),
  bytes        INTEGER NOT NULL CHECK (bytes >= 0),
  UNIQUE (snapshot_id, name)
);

-- ───────── 分類 ─────────
CREATE TABLE contract_type (
  id              TEXT PRIMARY KEY,
  source_id       TEXT NOT NULL REFERENCES source(id),
  parent_id       TEXT REFERENCES contract_type(id) CHECK (parent_id IS NULL OR parent_id <> id),
  label_en        TEXT NOT NULL,
  label_zh        TEXT NOT NULL,
  label_zh_source TEXT NOT NULL CHECK (label_zh_source IN ('sali-owl','kb-curation')),
  definition      TEXT,
  UNIQUE (source_id, label_en)
);
CREATE TABLE clause_type (
  id         TEXT PRIMARY KEY,
  source_id  TEXT NOT NULL REFERENCES source(id),
  parent_id  TEXT REFERENCES clause_type(id) CHECK (parent_id IS NULL OR parent_id <> id),
  label_en   TEXT NOT NULL,
  label_zh   TEXT,
  label_zh_source TEXT CHECK (label_zh_source IN ('sali-owl','kb-curation')),
  definition TEXT,
  CHECK ((label_zh IS NULL) = (label_zh_source IS NULL)),
  UNIQUE (source_id, label_en)
);
CREATE TABLE clause_type_map (
  clause_type_a TEXT NOT NULL REFERENCES clause_type(id),
  clause_type_b TEXT NOT NULL REFERENCES clause_type(id),
  relation      TEXT NOT NULL CHECK (relation IN ('exact','broader','narrower','related')),
  PRIMARY KEY (clause_type_a, clause_type_b),
  CHECK (clause_type_a <> clause_type_b)
);
CREATE TABLE confusable_pair (
  contract_type_a     TEXT NOT NULL REFERENCES contract_type(id),
  contract_type_b     TEXT NOT NULL REFERENCES contract_type(id),
  distinguishing_test TEXT NOT NULL,
  source_id           TEXT NOT NULL REFERENCES source(id),
  PRIMARY KEY (contract_type_a, contract_type_b),
  CHECK (contract_type_a < contract_type_b)
);
CREATE TABLE type_signal (
  id               INTEGER PRIMARY KEY,
  contract_type_id TEXT NOT NULL REFERENCES contract_type(id),
  kind             TEXT NOT NULL CHECK (kind IN ('title','phrase','negative')),
  pattern          TEXT NOT NULL CHECK (substr(pattern,1,2) <> '(?'),
  flags            TEXT NOT NULL DEFAULT 'i' CHECK (flags IN ('','i')),
  lang             TEXT NOT NULL CHECK (lang IN ('en','zh')),
  weight           REAL NOT NULL,
  note             TEXT NOT NULL,
  source_id        TEXT NOT NULL REFERENCES source(id)
);

-- ───────── 文件與清理層 ─────────
CREATE TABLE document (
  id               TEXT PRIMARY KEY,
  source_id        TEXT NOT NULL REFERENCES source(id),
  raw_file_id      INTEGER REFERENCES raw_file(id),
  kind             TEXT NOT NULL CHECK (kind IN ('template','mandatory_items','real_contract','law_text')),
  contract_type_id TEXT REFERENCES contract_type(id),
  title            TEXT NOT NULL,
  jurisdiction     TEXT REFERENCES jurisdiction(code),
  url              TEXT,
  published_on     TEXT CHECK (published_on IS NULL OR date(published_on) IS published_on),
  published_on_raw TEXT,
  extract_status   TEXT NOT NULL CHECK (extract_status IN ('ok','no_text','superseded_format')),
  excluded_reason  TEXT,
  quality_note     TEXT,                         -- 自動偵測的版面問題（例：多欄表格欄位交錯），規則需人工核對
  CHECK (extract_status = 'ok' OR excluded_reason IS NOT NULL)
);
CREATE TABLE document_text (
  document_id       TEXT PRIMARY KEY REFERENCES document(id) ON DELETE CASCADE,
  text_raw          TEXT NOT NULL,
  text_clean        TEXT NOT NULL,
  raw_sha256        TEXT NOT NULL CHECK (length(raw_sha256) = 64),
  extractor         TEXT NOT NULL,
  extractor_version TEXT NOT NULL
);
CREATE TABLE clean_hit (                       -- 每份文件每條清理規則改了幾處（資料血緣）
  document_id TEXT NOT NULL REFERENCES document(id) ON DELETE CASCADE,
  rule_name   TEXT NOT NULL,
  hits        INTEGER NOT NULL CHECK (hits >= 0),
  PRIMARY KEY (document_id, rule_name)
);
CREATE TABLE section (                         -- 切段：條／點 → 項 → 款（兩層以上）
  id           INTEGER PRIMARY KEY,
  document_id  TEXT NOT NULL REFERENCES document(id) ON DELETE CASCADE,
  idx          INTEGER NOT NULL CHECK (idx >= 0),
  parent_id    INTEGER REFERENCES section(id),
  level        TEXT NOT NULL CHECK (level IN ('part','article','item','subitem','heading')),
  number_int   INTEGER,
  number_raw   TEXT,
  title        TEXT,
  section_kind TEXT CHECK (section_kind IS NULL OR section_kind IN ('must','must_not','definition')),
  char_start   INTEGER NOT NULL CHECK (char_start >= 0),
  char_end     INTEGER NOT NULL,
  text         TEXT NOT NULL,                  -- = document_text.text_clean[char_start:char_end]（測試強制）
  clause_type_id TEXT REFERENCES clause_type(id),
  label_source TEXT CHECK (label_source IS NULL OR label_source IN ('heading-exact','heading-synonym')),
  dup_of       INTEGER REFERENCES section(id),
  rule_unit    INTEGER NOT NULL DEFAULT 0 CHECK (rule_unit IN (0,1)),   -- 應記載事項中「一條規則」的單位（排除附件項次）
  UNIQUE (document_id, idx),
  CHECK (char_end > char_start),
  CHECK ((clause_type_id IS NULL) = (label_source IS NULL)),
  CHECK (rule_unit = 0 OR section_kind IN ('must','must_not'))
);
CREATE TABLE annotation (                      -- 律師標註（CUAD），位置對 text_raw
  id             INTEGER PRIMARY KEY,
  document_id    TEXT NOT NULL REFERENCES document(id) ON DELETE CASCADE,
  clause_type_id TEXT NOT NULL REFERENCES clause_type(id),
  char_start     INTEGER NOT NULL CHECK (char_start >= 0),
  char_end       INTEGER NOT NULL,
  text           TEXT NOT NULL,
  label_source   TEXT NOT NULL CHECK (label_source IN ('cuad-lawyer')),
  UNIQUE (document_id, clause_type_id, char_start, char_end),
  CHECK (char_end > char_start)
);
CREATE TABLE gold (                            -- 驗收用標準答案（分類器評估）
  id          INTEGER PRIMARY KEY,
  document_id TEXT NOT NULL REFERENCES document(id) ON DELETE CASCADE,
  task        TEXT NOT NULL CHECK (task IN ('type_classify')),
  answer      TEXT NOT NULL,
  UNIQUE (document_id, task)
);

-- ───────── 法規 ─────────
CREATE TABLE law (
  id           TEXT PRIMARY KEY,                -- TW:民法
  jurisdiction TEXT NOT NULL REFERENCES jurisdiction(code),
  name         TEXT NOT NULL,
  level        TEXT NOT NULL CHECK (level IN ('law','order')),
  category     TEXT,
  modified_on  TEXT CHECK (modified_on IS NULL OR date(modified_on) IS modified_on),
  abandoned    INTEGER NOT NULL CHECK (abandoned IN (0,1)),
  snapshot_id  TEXT NOT NULL REFERENCES source_snapshot(id),
  UNIQUE (jurisdiction, name)
);
CREATE TABLE law_article (
  id          TEXT PRIMARY KEY,                 -- TW:民法:247-1
  law_id      TEXT NOT NULL REFERENCES law(id),
  article_no  TEXT NOT NULL CHECK (article_no GLOB '[0-9]*'),
  text        TEXT NOT NULL,
  is_deleted  INTEGER NOT NULL CHECK (is_deleted IN (0,1)),
  UNIQUE (law_id, article_no)
);

-- ───────── 統計（取代寫在句子裡的數字）─────────
CREATE TABLE clause_stat (
  contract_type_id TEXT NOT NULL REFERENCES contract_type(id),
  clause_type_id   TEXT NOT NULL REFERENCES clause_type(id),
  n_docs           INTEGER NOT NULL CHECK (n_docs > 0),
  k_with_clause    INTEGER NOT NULL CHECK (k_with_clause BETWEEN 0 AND n_docs),
  PRIMARY KEY (contract_type_id, clause_type_id)
);

-- ───────── 規則 ─────────
CREATE TABLE rule (
  id               TEXT PRIMARY KEY,            -- DA-001、EY-xxxxxxxx-M001
  title_zh         TEXT NOT NULL,               -- 只寫規則本身；類型名稱由 view 合併
  origin           TEXT NOT NULL CHECK (origin IN ('official','playbook')),
  clause_type_id   TEXT REFERENCES clause_type(id),
  check_kind       TEXT NOT NULL CHECK (check_kind IN ('deterministic','ai_with_quote','human')),
  check_spec       TEXT NOT NULL CHECK (json_valid(check_spec)),
  pos_preferred    TEXT, pos_fallback TEXT, pos_unacceptable TEXT, escalate_when TEXT,
  severity         TEXT NOT NULL CHECK (severity IN ('high','medium','low','info')),
  status           TEXT NOT NULL CHECK (status IN ('draft','reviewed','official','needs_recheck','retired')),
  review_note      TEXT,
  CHECK (origin = 'playbook' OR status IN ('official','needs_recheck','retired')),
  CHECK (status <> 'official' OR origin = 'official'),
  CHECK (coalesce(pos_preferred, pos_fallback, pos_unacceptable, escalate_when) IS NOT NULL)
);
CREATE TABLE rule_scope (
  id                  INTEGER PRIMARY KEY,
  rule_id             TEXT NOT NULL REFERENCES rule(id) ON DELETE CASCADE,
  universal           INTEGER NOT NULL DEFAULT 0 CHECK (universal IN (0,1)),
  contract_type_id    TEXT REFERENCES contract_type(id),
  jurisdiction        TEXT REFERENCES jurisdiction(code),
  party_role          TEXT REFERENCES party_role(code),
  include_descendants INTEGER NOT NULL DEFAULT 0 CHECK (include_descendants IN (0,1)),
  valid_from          TEXT CHECK (valid_from IS NULL OR date(valid_from) IS valid_from),
  valid_to            TEXT CHECK (valid_to IS NULL OR date(valid_to) IS valid_to),
  CHECK (universal = 1 OR contract_type_id IS NOT NULL),
  CHECK (universal = 0 OR (contract_type_id IS NULL AND jurisdiction IS NULL AND party_role IS NULL)),
  CHECK (valid_from IS NULL OR valid_to IS NULL OR valid_from <= valid_to),
  UNIQUE (rule_id, contract_type_id, jurisdiction, party_role)
);
CREATE TABLE rule_basis (                      -- 恰好指向一種依據：法條／文件段落／統計
  id                    INTEGER PRIMARY KEY,
  rule_id               TEXT NOT NULL REFERENCES rule(id) ON DELETE CASCADE,
  role                  TEXT NOT NULL CHECK (role IN ('governing_law','market_effect','reference')),
  law_article_id        TEXT REFERENCES law_article(id),
  section_id            INTEGER REFERENCES section(id),
  stat_contract_type_id TEXT,
  stat_clause_type_id   TEXT,
  quote                 TEXT NOT NULL CHECK (length(quote) > 0),
  quote_sha256          TEXT NOT NULL CHECK (length(quote_sha256) = 64),
  FOREIGN KEY (stat_contract_type_id, stat_clause_type_id) REFERENCES clause_stat(contract_type_id, clause_type_id),
  CHECK ((law_article_id IS NOT NULL) + (section_id IS NOT NULL) + (stat_clause_type_id IS NOT NULL) = 1),
  CHECK ((stat_contract_type_id IS NULL) = (stat_clause_type_id IS NULL)),
  CHECK (stat_clause_type_id IS NULL OR role = 'reference')
);
CREATE TABLE confirm_question (                -- 規則套用前要先問的事（取代自由文字 prerequisite 的重複）
  rule_id  TEXT NOT NULL REFERENCES rule(id) ON DELETE CASCADE,
  question TEXT NOT NULL,
  PRIMARY KEY (rule_id, question)
);

-- ───────── 多約交叉檢查 ─────────
CREATE TABLE relation_type (
  id          TEXT PRIMARY KEY,
  label_zh    TEXT NOT NULL,
  description TEXT NOT NULL
);
CREATE TABLE cross_check (
  id               TEXT PRIMARY KEY,
  relation_type_id TEXT NOT NULL REFERENCES relation_type(id),
  title_zh         TEXT NOT NULL,
  check_kind       TEXT NOT NULL CHECK (check_kind IN ('deterministic','ai_with_quote','human')),
  check_spec       TEXT NOT NULL CHECK (json_valid(check_spec)),
  severity         TEXT NOT NULL CHECK (severity IN ('high','medium','low','info'))
);
CREATE TABLE cross_check_clause (
  cross_check_id TEXT NOT NULL REFERENCES cross_check(id) ON DELETE CASCADE,
  clause_type_id TEXT NOT NULL REFERENCES clause_type(id),
  PRIMARY KEY (cross_check_id, clause_type_id)
);
CREATE TABLE rule_cross_check (
  rule_id        TEXT NOT NULL REFERENCES rule(id) ON DELETE CASCADE,
  cross_check_id TEXT NOT NULL REFERENCES cross_check(id),
  PRIMARY KEY (rule_id, cross_check_id)
);

-- ───────── 版本 ─────────
CREATE TABLE kb_meta (
  key   TEXT PRIMARY KEY CHECK (key IN ('kb_version','built_at','schema_version','git_commit','content_digest','snapshots')),
  value TEXT NOT NULL
);

-- ───────── 索引（常用查詢：選規則、依類型找文件、依據反查）─────────
CREATE INDEX ix_rule_scope_type   ON rule_scope(contract_type_id);
CREATE INDEX ix_rule_scope_rule   ON rule_scope(rule_id);
CREATE INDEX ix_rule_basis_rule   ON rule_basis(rule_id);
CREATE INDEX ix_rule_basis_law    ON rule_basis(law_article_id);
CREATE INDEX ix_rule_basis_sec    ON rule_basis(section_id);
CREATE INDEX ix_document_type     ON document(contract_type_id);
CREATE INDEX ix_document_source   ON document(source_id);
CREATE INDEX ix_section_doc       ON section(document_id, idx);
CREATE INDEX ix_section_parent    ON section(parent_id);
CREATE INDEX ix_annotation_doc    ON annotation(document_id, clause_type_id);
CREATE INDEX ix_contract_type_par ON contract_type(parent_id);

-- ───────── 衍生值用 view 算，不存欄位 ─────────
CREATE VIEW contract_type_status AS
SELECT t.id AS contract_type_id,
       CASE WHEN EXISTS (SELECT 1 FROM rule_scope s JOIN rule r ON r.id=s.rule_id WHERE s.contract_type_id=t.id AND r.status='official') THEN 'official'
            WHEN EXISTS (SELECT 1 FROM rule_scope s JOIN rule r ON r.id=s.rule_id WHERE s.contract_type_id=t.id AND r.status='reviewed') THEN 'reviewed'
            WHEN EXISTS (SELECT 1 FROM rule_scope s WHERE s.contract_type_id=t.id) THEN 'draft'
            ELSE 'none' END AS playbook_status
FROM contract_type t;

-- 段落穩定鍵：文件＋條號路徑（例 part2>item3），重建後整數 id 會變，但這個鍵不變；變動偵測用它比對
CREATE VIEW section_key AS
WITH RECURSIVE k(section_id, document_id, stable_key) AS (
  SELECT id, document_id, level || coalesce(number_int, 'i' || idx) FROM section WHERE parent_id IS NULL
  UNION ALL
  SELECT s.id, s.document_id, k.stable_key || '>' || s.level || coalesce(s.number_int, 'i' || s.idx)
  FROM section s JOIN k ON s.parent_id = k.section_id
)
SELECT section_id, document_id, stable_key FROM k;
