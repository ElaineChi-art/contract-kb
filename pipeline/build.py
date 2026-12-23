"""一鍵建庫與發布：python3 -m pipeline.build [--force-publish]

流程（REQ-14/15/16/18）：
  1. 在暫存檔建新庫（正式庫不動）
  2. 依序執行載入步驟（任何一步出錯 → 整次失敗，舊庫照常可用）
  3. 品質關卡（gates）；任何「擋」項目失敗 → 不發布
  4. 與上一版比對依據原文指紋 → 變動報告；受影響的草稿／已審規則標 needs_recheck
  5. 備份舊庫到 data/build/history/（保留 3 版（硬碟空間有限））→ 原子替換 → 狀態庫記錄
"""
import gzip, argparse, datetime, hashlib, json, os, shutil, sqlite3, subprocess, sys, time, traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / 'data' / 'build'
KB = BUILD / 'kb.sqlite'
HIST = BUILD / 'history'
REPORTS = ROOT / 'docs' / 'reports'
SCHEMA_VERSION = '2'

from pipeline import state, gates
from pipeline.load import common


def connect(path):
    c = sqlite3.connect(path)
    c.execute('PRAGMA foreign_keys=ON')
    c.create_function('sha256', 1, lambda s: hashlib.sha256(s.encode('utf-8')).hexdigest() if s is not None else None, deterministic=True)
    return c


def steps():
    from pipeline.load import sali, cuad, moj, ey, commonpaper, curation, stats, official, playbook, views
    from pipeline.load import contractnli, acord, maud, ruling, ledgar
    return [('來源登記', common.run_registry), ('SALI 分類', sali.run), ('CUAD 真實合約', cuad.run), ('全國法規', moj.run),
            ('行政院範本與公告', ey.run), ('Common Paper', commonpaper.run), ('ContractNLI 保密契約', contractnli.run),
            ('ACORD 條款檢索', acord.run), ('MAUD 併購問答', maud.run), ('金管會行政函釋', ruling.run),
            ('LEDGAR（僅供訓練評測）', ledgar.run), ('人工整理', curation.run),
            ('條款出現率', stats.run), ('官方規則', official.run), ('經銷代理規則（草稿）', playbook.run), ('檢視與搜尋', views.run)]


def git_commit():
    try:
        return subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    except Exception:
        return None


def content_digest(kb):
    """內容指紋：結構定義＋所有資料表依主鍵排序後的內容（全文索引只算「索引了哪些列」，不含時間戳）。同樣輸入 → 同樣指紋（可重現）。"""
    h = hashlib.sha256()
    for (sql,) in kb.execute("SELECT sql FROM sqlite_master WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%' ORDER BY type, name"):
        h.update(sql.encode('utf-8'))           # 結構（表、檢視、索引、限制）改了也算新版
    for (t,) in kb.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE '%fts%' AND name NOT LIKE 'sqlite_%' AND name NOT IN ('kb_meta') ORDER BY name"):
        h.update(t.encode())
        for row in kb.execute(f'SELECT * FROM "{t}" ORDER BY 1,2'):
            h.update(repr(row).encode('utf-8'))
    # 全文索引：二進位內部結構不穩定不納入，但「哪些列有進索引」要納入（docsize 表一列對一筆被索引的資料）
    for (t,) in kb.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE '%\\_fts\\_docsize' ESCAPE '\\' ORDER BY name"):
        h.update(t.encode())
        for (rid,) in kb.execute(f'SELECT id FROM "{t}" ORDER BY id'):
            h.update(str(rid).encode())
    return h.hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--force-publish', action='store_true', help='關卡失敗仍發布（只在人工確認後使用，會記錄）')
    ap.add_argument('--no-publish', action='store_true', help='只建庫與檢查，不替換正式庫')
    a = ap.parse_args(argv)

    BUILD.mkdir(parents=True, exist_ok=True)
    st = state.connect()
    run_id = state.start_run(st, git_commit())
    ts = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    tmp = BUILD / f'.tmp-{ts}.sqlite'
    log = []
    try:
        kb = connect(tmp)
        kb.executescript((ROOT / 'schema' / 'v2.sql').read_text(encoding='utf-8'))
        common.reset_cache()
        for name, fn in steps():
            t0 = time.time()
            res = fn(kb)
            kb.commit()
            log.append({'step': name, 'seconds': round(time.time() - t0, 1), 'result': res})
            print(f'✓ {name}（{time.time() - t0:.1f}s）', json.dumps(res, ensure_ascii=False)[:300], flush=True)

        prev = connect(KB) if KB.exists() else None
        rows, blocked = gates.run_all(kb, prev)
        prev_version = state.last_published(st)
        changes, fp = state.diff_against_previous(st, kb, prev_version)
        # 受影響的「人工規則」→ needs_recheck（官方規則由新公告重新產生，只列入變動報告）
        recheck = sorted({r for c in changes if c[0] == 'changed' or (c[0] == 'added' and c[1] == 'basis_status') for r in c[5]
                          if kb.execute("SELECT origin FROM rule WHERE id=?", (r,)).fetchone()[0] == 'playbook'})
        for r in recheck:
            kb.execute("UPDATE rule SET status='needs_recheck', review_note=coalesce(review_note||'；','')||'依據原文已變更，需重新確認' WHERE id=?", (r,))
        digest = content_digest(kb)
        version = f"{datetime.date.today():%Y.%m.%d}-{digest[:8]}"
        snaps = [r[0] for r in kb.execute('SELECT id FROM source_snapshot ORDER BY id')]
        kb.executemany('INSERT INTO kb_meta VALUES (?,?)', [('kb_version', version), ('built_at', state.now()), ('schema_version', SCHEMA_VERSION),
                                                           ('git_commit', git_commit() or 'uncommitted'), ('content_digest', digest),
                                                           ('snapshots', json.dumps(snaps, ensure_ascii=False))])
        kb.commit()
        kb.execute('PRAGMA optimize')
        report = write_report(version, log, rows, blocked, changes, recheck)
        if prev:
            prev.close()
        kb.close()

        if blocked and not a.force_publish:
            rej = BUILD / 'rejected'
            rej.mkdir(exist_ok=True)
            shutil.move(tmp, rej / f'kb-{version}.sqlite')
            _keep_last(rej)
            state.finish_run(st, run_id, 'rejected', version, rows, f'{len(blocked)} 項品質關卡未過')
            print(f'✗ 未發布：{len(blocked)} 項品質關卡未過，見 {report}')
            for b in blocked:
                print('   ❌', b['name'], b['value'])
            return 2
        if a.no_publish:
            state.finish_run(st, run_id, 'rejected', version, rows, '--no-publish')
            print(f'（--no-publish）新庫在 {tmp}，報告 {report}')
            return 0
        cur_digest = cur_version = None
        if KB.exists():
            old = connect(KB)
            cur_version, cur_digest = _version_of(old), _meta(old, 'content_digest')
            old.close()
        if cur_digest == digest:                 # 內容與現行版完全相同：不換檔、不多存一份備份
            tmp.unlink()
            state.finish_run(st, run_id, 'published', cur_version, rows, '內容指紋與現行版相同，沿用現行版（未換檔）')
            print(f'✓ 內容無變動，沿用現行版 {cur_version}；報告 {report}')
            return 0
        HIST.mkdir(exist_ok=True)
        if KB.exists():                          # 上一版壓縮保留，供立即回滾（tools/rollback.py）；更早版本用原始快照＋git 重建
            gz = HIST / f'kb-{cur_version}.sqlite.gz'
            part = gz.with_name(gz.name + '.part')
            with open(KB, 'rb') as f, gzip.open(part, 'wb', compresslevel=1) as g:
                shutil.copyfileobj(f, g, 1 << 20)
            part.replace(gz)
        kb = connect(tmp)
        rule_rows = [(rid, dict(zip(('title', 'status', 'pref', 'fb', 'bad', 'esc'), rest)))
                     for rid, *rest in kb.execute('SELECT id,title_zh,status,pos_preferred,pos_fallback,pos_unacceptable,escalate_when FROM rule')]
        kb.close()
        # 狀態紀錄與換檔一起成功：先寫狀態（不提交）→ 原子換檔 → 提交；換檔失敗則狀態一併撤回
        state.record_publish(st, run_id, version, fp, changes, rule_rows, commit=False)
        os.replace(tmp, KB)
        st.commit()
        for old in sorted(HIST.glob('kb-*.sqlite*'), key=lambda p: p.stat().st_mtime)[:-KEEP_HISTORY]:
            old.unlink()
        state.finish_run(st, run_id, 'published', version, rows, ('強制發布：' + str(len(blocked))) if blocked else None)
        print(f'✓ 已發布 {version}；報告 {report}')
        return 0
    except Exception as e:
        st.rollback()                            # 撤回未提交的發布紀錄
        state.finish_run(st, run_id, 'failed', None, None, traceback.format_exc()[-4000:])
        if tmp.exists():
            fail = BUILD / 'failed'
            fail.mkdir(exist_ok=True)
            shutil.move(tmp, fail / tmp.name)
            _keep_last(fail)
        print('✗ 建庫失敗（正式庫未受影響）：', e)
        traceback.print_exc()
        return 1


KEEP_HISTORY = 1   # 硬碟有限：只留上一版（壓縮約 190MB）


def _meta(c, key):
    cols = {r[1] for r in c.execute("PRAGMA table_info(kb_meta)")}
    if {'key', 'value'} <= cols:
        r = c.execute("SELECT value FROM kb_meta WHERE key=?", (key,)).fetchone()
        return r[0] if r else None
    return None


def _version_of(c):
    """舊正式庫的版本號；v1（無 kb_meta 或欄位不同）一律記為 legacy。"""
    cols = {r[1] for r in c.execute("PRAGMA table_info(kb_meta)")}
    if {'key', 'value'} <= cols:
        r = c.execute("SELECT value FROM kb_meta WHERE key='kb_version'").fetchone()
        if r:
            return r[0]
    return 'legacy'


def _keep_last(d, n=1):
    """失敗／未發布的庫只留最近 n 份（硬碟空間有限，REQ-15）。"""
    for p in sorted(d.glob('*.sqlite'), key=lambda p: p.stat().st_mtime)[:-n]:
        p.unlink()


def write_report(version, log, rows, blocked, changes, recheck):
    REPORTS.mkdir(parents=True, exist_ok=True)
    p = REPORTS / f'build-{version}.md'
    L = [f'# 建庫報告 {version}', '', f'- 結果：{"❌ 未通過（不發布）" if blocked else "✅ 通過"}',
         f'- 依據原文變動：{len(changes)} 處；需重新確認的人工規則：{len(recheck)} 條', '', '## 品質關卡', gates.report_md(rows), '',
         '## 各步驟', '| 步驟 | 秒 | 結果 |', '|---|---|---|']
    for s in log:
        L.append(f"| {s['step']} | {s['seconds']} | {json.dumps(s['result'], ensure_ascii=False)[:400]} |")
    if changes:
        L += ['', '## 依據原文變動（與上一版比）', '| 種類 | 依據 | 受影響規則 |', '|---|---|---|']
        for kind, rk, ri, o, n, rules in changes[:500]:
            L.append(f"| {kind} | {ri} | {', '.join(rules[:10])}{' …' if len(rules) > 10 else ''} |")
    p.write_text('\n'.join(L) + '\n', encoding='utf-8')
    return p


if __name__ == '__main__':
    sys.exit(main())
