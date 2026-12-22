-- 狀態庫（data/state/state.sqlite）：跨版本保存、只能新增。重建正式庫不會動到它。
-- 依據：量化書／阿穩「第一次的值不覆寫、另記 revisions」；稽核 B7#9 版本紀錄；REQ-15/16/17。
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS build_run (
  id           INTEGER PRIMARY KEY,
  started_at   TEXT NOT NULL,
  finished_at  TEXT,
  status       TEXT NOT NULL CHECK (status IN ('running','published','rejected','failed')),
  kb_version   TEXT,
  git_commit   TEXT,
  gates        TEXT CHECK (gates IS NULL OR json_valid(gates)),
  error        TEXT
);
-- 每次發布時，所有「規則依據原文」的指紋；下次建庫拿來比，找出改過的法條／公告
CREATE TABLE IF NOT EXISTS basis_fingerprint (
  kb_version   TEXT NOT NULL,
  ref_kind     TEXT NOT NULL CHECK (ref_kind IN ('law_article','section_key')),
  ref_id       TEXT NOT NULL,      -- 法條 id；或段落的穩定鍵 <document_id>#<number_path>
  sha256       TEXT NOT NULL,
  PRIMARY KEY (kb_version, ref_kind, ref_id)
);
CREATE TABLE IF NOT EXISTS change_event (
  id           INTEGER PRIMARY KEY,
  build_run_id INTEGER NOT NULL REFERENCES build_run(id),
  kind         TEXT NOT NULL CHECK (kind IN ('changed','added','removed')),
  ref_kind     TEXT NOT NULL,
  ref_id       TEXT NOT NULL,
  old_sha256   TEXT,
  new_sha256   TEXT,
  affected_rules TEXT NOT NULL CHECK (json_valid(affected_rules))
);
-- 人工審核紀錄：只能新增
CREATE TABLE IF NOT EXISTS review_log (
  id          INTEGER PRIMARY KEY,
  at          TEXT NOT NULL,
  reviewer    TEXT NOT NULL,
  rule_id     TEXT NOT NULL,
  kb_version  TEXT NOT NULL,
  action      TEXT NOT NULL CHECK (action IN ('approve','edit','reject','retire','comment')),
  before_json TEXT CHECK (before_json IS NULL OR json_valid(before_json)),
  after_json  TEXT CHECK (after_json IS NULL OR json_valid(after_json)),
  note        TEXT
);
CREATE TRIGGER IF NOT EXISTS review_log_no_update BEFORE UPDATE ON review_log BEGIN SELECT RAISE(ABORT, 'review_log 只能新增'); END;
CREATE TRIGGER IF NOT EXISTS review_log_no_delete BEFORE DELETE ON review_log BEGIN SELECT RAISE(ABORT, 'review_log 只能新增'); END;
CREATE TRIGGER IF NOT EXISTS change_event_no_update BEFORE UPDATE ON change_event BEGIN SELECT RAISE(ABORT, 'change_event 只能新增'); END;
CREATE TRIGGER IF NOT EXISTS change_event_no_delete BEFORE DELETE ON change_event BEGIN SELECT RAISE(ABORT, 'change_event 只能新增'); END;
CREATE TRIGGER IF NOT EXISTS fp_no_update BEFORE UPDATE ON basis_fingerprint BEGIN SELECT RAISE(ABORT, 'basis_fingerprint 只能新增'); END;
CREATE TRIGGER IF NOT EXISTS fp_no_delete BEFORE DELETE ON basis_fingerprint BEGIN SELECT RAISE(ABORT, 'basis_fingerprint 只能新增'); END;
-- 規則內容歷史（每版一筆內容指紋，有變才新增）
CREATE TABLE IF NOT EXISTS rule_history (
  rule_id      TEXT NOT NULL,
  kb_version   TEXT NOT NULL,
  content_sha  TEXT NOT NULL,
  content_json TEXT NOT NULL CHECK (json_valid(content_json)),
  PRIMARY KEY (rule_id, kb_version)
);
