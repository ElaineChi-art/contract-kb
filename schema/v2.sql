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
  update_frequency TEXT NOT NULL,
  license_status   TEXT NOT NULL DEFAULT 'confirmed' CHECK (license_status IN ('confirmed','unconfirmed')),   -- 授權是否已確認
  use_scope        TEXT NOT NULL DEFAULT 'review' CHECK (use_scope IN ('review','training_eval_only')),     -- 可當審閱依據／僅供訓練評測
  attribution      TEXT,                                                                                    -- 依授權要註明的出處
  CHECK (license_status = 'confirmed' OR use_scope = 'training_eval_only')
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

-- ───────── 行政函釋（金管會最新法令函釋 RSS＋銀行局行政函釋全文）─────────
CREATE TABLE ruling (
  id             TEXT PRIMARY KEY,               -- fsc:<dataserno>／fscbank:<文號數字>[~n]
  source_id      TEXT NOT NULL REFERENCES source(id) CHECK (source_id IN ('fsc','fscbank')),
  snapshot_id    TEXT NOT NULL REFERENCES source_snapshot(id),
  issuer         TEXT NOT NULL,                  -- 發文機關
  issued_on      TEXT CHECK (issued_on IS NULL OR date(issued_on) IS issued_on),
  issued_on_raw  TEXT NOT NULL,                  -- 上游原字串（西元 yyyymmdd 或 RSS pubDate）
  doc_no         TEXT,                           -- 發文文號（原樣）
  doc_no_digits  TEXT CHECK (doc_no_digits IS NULL OR doc_no_digits GLOB '[0-9]*'),   -- 文號中的數字，跨來源比對用
  title          TEXT,
  url            TEXT,
  text_raw       TEXT NOT NULL,                  -- 上游全文原樣（RSS 為 HTML）
  text_clean     TEXT NOT NULL,                  -- 清理後（去 HTML、去排版空白），供搜尋與引文
  repeal_note_raw TEXT,                          -- 上游「廢止註記」原文
  repealed       INTEGER NOT NULL CHECK (repealed IN (0,1)),
  repeal_source  TEXT CHECK (repeal_source IS NULL OR repeal_source IN ('upstream_note','repeal_notice')),
  updated_on     TEXT CHECK (updated_on IS NULL OR date(updated_on) IS updated_on),
  CHECK ((repealed = 1) = (repeal_source IS NOT NULL)),
  CHECK (repeal_source IS NOT 'upstream_note' OR repeal_note_raw IS NOT NULL)
);
CREATE TABLE ruling_repeal (                   -- 「廢止…號令」公告 → 被廢止的文號（R-FSC-REPEAL-TITLE 規則解析）
  repealing_ruling_id TEXT NOT NULL REFERENCES ruling(id),
  cited_doc_no        TEXT NOT NULL,             -- 公告標題中被廢止的文號（原樣）
  cited_doc_digits    TEXT NOT NULL CHECK (cited_doc_digits GLOB '[0-9]*'),
  target_ruling_id    TEXT REFERENCES ruling(id),  -- 本庫有收錄該函釋時才有
  PRIMARY KEY (repealing_ruling_id, cited_doc_digits),
  CHECK (target_ruling_id IS NULL OR target_ruling_id <> repealing_ruling_id)
);

-- ───────── ContractNLI（NDA × 17 假設：蘊含／矛盾／未提及＋證據段落）─────────
CREATE TABLE nli_hypothesis (
  id                TEXT PRIMARY KEY CHECK (id GLOB 'nda-[0-9]*'),
  short_description TEXT NOT NULL,
  hypothesis        TEXT NOT NULL CHECK (length(hypothesis) > 0)
);
CREATE TABLE nli_document (                    -- 契約本文在 document／document_text（kind=real_contract）
  document_id   TEXT PRIMARY KEY REFERENCES document(id) ON DELETE CASCADE,
  upstream_id   INTEGER NOT NULL UNIQUE,
  split         TEXT NOT NULL CHECK (split IN ('train','dev','test')),
  document_type TEXT NOT NULL CHECK (document_type IN ('search-pdf','sec-text','sec-html')),
  file_name     TEXT NOT NULL
);
CREATE TABLE nli_span (                        -- 上游切好的句子／列舉項，位置對 document_text.text_raw
  document_id TEXT NOT NULL REFERENCES nli_document(document_id) ON DELETE CASCADE,
  idx         INTEGER NOT NULL CHECK (idx >= 0),
  char_start  INTEGER NOT NULL CHECK (char_start >= 0),
  char_end    INTEGER NOT NULL,
  PRIMARY KEY (document_id, idx),
  CHECK (char_end > char_start)
);
CREATE TABLE nli_label (
  document_id   TEXT NOT NULL REFERENCES nli_document(document_id) ON DELETE CASCADE,
  hypothesis_id TEXT NOT NULL REFERENCES nli_hypothesis(id),
  choice        TEXT NOT NULL CHECK (choice IN ('Entailment','Contradiction','NotMentioned')),
  PRIMARY KEY (document_id, hypothesis_id)
);
CREATE TABLE nli_evidence (
  document_id   TEXT NOT NULL,
  hypothesis_id TEXT NOT NULL,
  span_idx      INTEGER NOT NULL,
  PRIMARY KEY (document_id, hypothesis_id, span_idx),
  FOREIGN KEY (document_id, hypothesis_id) REFERENCES nli_label(document_id, hypothesis_id) ON DELETE CASCADE,
  FOREIGN KEY (document_id, span_idx) REFERENCES nli_span(document_id, idx)
);

-- ───────── ACORD（律師查詢 × 條款，1–5 星）─────────
CREATE TABLE acord_query (
  id              TEXT PRIMARY KEY,              -- 上游 _id（即查詢文字）
  text            TEXT NOT NULL CHECK (length(text) > 0),
  category        TEXT NOT NULL,
  parent_query_id TEXT REFERENCES acord_query(id),
  query_type      TEXT NOT NULL,
  split           TEXT NOT NULL CHECK (split IN ('train','valid','test')),
  CHECK (parent_query_id IS NULL OR parent_query_id <> id)
);
CREATE TABLE acord_clause (
  id   TEXT PRIMARY KEY CHECK (length(id) > 0),
  text TEXT NOT NULL CHECK (length(text) > 0)
);
CREATE TABLE acord_pair (
  query_id  TEXT NOT NULL REFERENCES acord_query(id),
  clause_id TEXT NOT NULL REFERENCES acord_clause(id),
  split     TEXT NOT NULL CHECK (split IN ('train','valid','test')),   -- 來自哪個 qrels 檔
  score     INTEGER NOT NULL CHECK (score BETWEEN 0 AND 4),            -- 0–4（＝律師評 1–5 星）
  PRIMARY KEY (query_id, clause_id)
);

-- ───────── MAUD（併購協議交易要點問答）─────────
CREATE TABLE maud_question (
  id          TEXT PRIMARY KEY,                  -- 上游 id（question＋subquestion 一組一號；多選題的子題為「題號-序號」）
  question    TEXT NOT NULL,
  subquestion TEXT,                              -- 多選題的選項；單選題為 NULL（上游寫 <NONE>）
  category    TEXT NOT NULL,
  text_type   TEXT NOT NULL
);
CREATE TABLE maud_answer (                     -- 每題出現過的答案與上游整數標籤（答案決定標籤；多選題的子題標籤是 0/1＝是否選到該子題）
  question_id TEXT NOT NULL REFERENCES maud_question(id),
  answer      TEXT NOT NULL CHECK (length(answer) > 0),
  label       INTEGER NOT NULL CHECK (label >= 0),
  PRIMARY KEY (question_id, answer)
);
CREATE TABLE maud_text (                       -- 交易要點原文，去重（同一段文字被多題共用）
  id   TEXT PRIMARY KEY CHECK (length(id) = 64),  -- sha256(text)
  text TEXT NOT NULL CHECK (length(text) > 0)
);
CREATE TABLE maud_example (
  id            TEXT PRIMARY KEY,                -- <split>:<CSV 資料列號>
  split         TEXT NOT NULL CHECK (split IN ('train','dev','test')),
  row_no        INTEGER NOT NULL CHECK (row_no >= 1),
  data_type     TEXT NOT NULL CHECK (data_type IN ('main','abridged','rare_answers')),
  contract_name TEXT CHECK (contract_name IS NULL OR contract_name GLOB 'contract_[0-9]*'),   -- 上游匿名合約代號；rare_answers 是律師改寫的反事實文字，為 NULL
  question_id   TEXT NOT NULL REFERENCES maud_question(id),
  answer        TEXT NOT NULL,
  text_id       TEXT NOT NULL REFERENCES maud_text(id),
  FOREIGN KEY (question_id, answer) REFERENCES maud_answer(question_id, answer),
  CHECK ((data_type = 'rare_answers') = (contract_name IS NULL)),
  UNIQUE (split, row_no)
);

-- ───────── LEDGAR（授權待確認：僅供訓練評測，不當審閱依據）─────────
CREATE TABLE ledgar_label (
  id   INTEGER PRIMARY KEY CHECK (id >= 0),
  name TEXT NOT NULL UNIQUE
);
CREATE TABLE ledgar_provision (
  id       TEXT PRIMARY KEY,                     -- <split>:<parquet 列號>
  split    TEXT NOT NULL CHECK (split IN ('train','validation','test')),
  row_no   INTEGER NOT NULL CHECK (row_no >= 0),
  label_id INTEGER NOT NULL REFERENCES ledgar_label(id),
  text     TEXT NOT NULL CHECK (length(text) > 0),
  UNIQUE (split, row_no)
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
CREATE TABLE rule_basis (                      -- 恰好指向一種依據：法條／文件段落／統計／行政函釋
  id                    INTEGER PRIMARY KEY,
  rule_id               TEXT NOT NULL REFERENCES rule(id) ON DELETE CASCADE,
  role                  TEXT NOT NULL CHECK (role IN ('governing_law','market_effect','reference')),
  law_article_id        TEXT REFERENCES law_article(id),
  section_id            INTEGER REFERENCES section(id),
  stat_contract_type_id TEXT,
  stat_clause_type_id   TEXT,
  ruling_id             TEXT REFERENCES ruling(id),          -- 行政函釋（金管會／銀行局）
  quote                 TEXT NOT NULL CHECK (length(quote) > 0),
  quote_sha256          TEXT NOT NULL CHECK (length(quote_sha256) = 64),
  FOREIGN KEY (stat_contract_type_id, stat_clause_type_id) REFERENCES clause_stat(contract_type_id, clause_type_id),
  CHECK ((law_article_id IS NOT NULL) + (section_id IS NOT NULL) + (stat_clause_type_id IS NOT NULL) + (ruling_id IS NOT NULL) = 1),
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
CREATE INDEX ix_annotation_type   ON annotation(clause_type_id);   -- 依條款類型查標註（網頁預存查詢，免全表掃描）
CREATE INDEX ix_contract_type_par ON contract_type(parent_id);
CREATE INDEX ix_rule_basis_ruling ON rule_basis(ruling_id);
CREATE INDEX ix_ruling_digits     ON ruling(doc_no_digits);
CREATE INDEX ix_nli_label_hyp     ON nli_label(hypothesis_id, choice);
CREATE INDEX ix_acord_pair_clause ON acord_pair(clause_id);
CREATE INDEX ix_maud_example_q    ON maud_example(question_id);
CREATE INDEX ix_maud_example_text ON maud_example(text_id);
CREATE INDEX ix_ledgar_label      ON ledgar_provision(label_id);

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

-- 依據效力（類似 KeyCite）：每筆規則依據現在是否仍有效。法規廢止＝repealed、條文刪除＝deleted、函釋廢止＝repealed；
-- 行政院公告段落與統計目前沒有上游廢止資訊，一律 current（docs/04 ADR-16）。
CREATE VIEW basis_status AS
SELECT b.id AS rule_basis_id, b.rule_id,
       CASE WHEN b.law_article_id IS NOT NULL THEN CASE WHEN l.abandoned = 1 THEN 'repealed' WHEN a.is_deleted = 1 THEN 'deleted' ELSE 'current' END
            WHEN b.ruling_id IS NOT NULL THEN CASE WHEN g.repealed = 1 THEN 'repealed' ELSE 'current' END
            ELSE 'current' END AS status,
       CASE WHEN b.law_article_id IS NOT NULL THEN CASE WHEN l.abandoned = 1 THEN '法規已廢止' WHEN a.is_deleted = 1 THEN '條文已刪除' END
            WHEN b.ruling_id IS NOT NULL AND g.repealed = 1 THEN coalesce('函釋已廢止（' || g.repeal_source || '）', '函釋已廢止') END AS reason
FROM rule_basis b LEFT JOIN law_article a ON a.id = b.law_article_id LEFT JOIN law l ON l.id = a.law_id
     LEFT JOIN ruling g ON g.id = b.ruling_id;
