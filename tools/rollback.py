"""回滾到上一版正式庫：python3 tools/rollback.py [版本號]
從 data/build/history/kb-<版本>.sqlite.gz 解壓到暫存檔，檢查完整性後原子替換 kb.sqlite，並寫入狀態庫紀錄。"""
import gzip, os, shutil, sqlite3, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pipeline import state

HIST = ROOT / 'data' / 'build' / 'history'
KB = ROOT / 'data' / 'build' / 'kb.sqlite'


def main():
    cands = sorted(HIST.glob('kb-*.sqlite.gz'), key=lambda p: p.stat().st_mtime)
    if len(sys.argv) > 1:
        cands = [p for p in cands if p.name == f'kb-{sys.argv[1]}.sqlite.gz']
    if not cands:
        print('找不到可回滾的版本；更早版本請用原始快照＋git commit 重建（python3 -m pipeline.build）')
        return 1
    src = cands[-1]
    tmp = KB.with_name('.rollback.sqlite')
    with gzip.open(src, 'rb') as g, open(tmp, 'wb') as f:
        shutil.copyfileobj(g, f, 1 << 20)
    c = sqlite3.connect(tmp)
    ok = c.execute('PRAGMA integrity_check').fetchone()[0]
    c.close()
    if ok != 'ok':
        tmp.unlink()
        print('✗ 備份檔損壞，未回滾：', ok)
        return 1
    os.replace(tmp, KB)
    ver = src.name[3:-len('.sqlite.gz')]
    st = state.connect()
    rid = state.start_run(st, 'rollback')
    state.finish_run(st, rid, 'published', ver, None, f'回滾自 {src.name}')
    print(f'✓ 已回滾到 {ver}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
