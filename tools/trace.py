"""需求追蹤矩陣：docs/01 的每條 REQ ↔ 驗證它的測試。依《系統分析與設計》測試章「需求追蹤」做法；
測試檔一改就重跑，矩陣不會過時。沒有自動測試的需求明列「人工驗證方式」，不假裝有。"""
import ast, re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REQ = dict(re.findall(r'\*\*(REQ-\d+)\*\*\s*(.+)', (ROOT / 'docs' / '01_需求與範圍.md').read_text(encoding='utf-8')))
# 整個檔案驗證的需求（原始層、清理層的單元測試不逐一命名 REQ）
FILE_REQS = {'tests/test_raw.py': ['REQ-01', 'REQ-02', 'REQ-03', 'REQ-04'],
             'tests/test_clean.py': ['REQ-05', 'REQ-06', 'REQ-07', 'REQ-08', 'REQ-10']}
MANUAL = {
    'REQ-14': '建庫程式結構：暫存檔 → 關卡 → os.replace；故意讓關卡失敗時正式庫指紋不變（2026-12-22 實測：gate 失敗、例外中斷各一次）',
    'REQ-15': 'tools/rollback.py 實測回滾成功並寫入狀態庫（2026-12-22）；同輸入重建兩次得同版本號',
    'REQ-19': 'launchd 每週排程＋macOS 通知；data/logs 留最近 20 次紀錄',
    'REQ-20': 'Datasette 只綁 127.0.0.1；每個預存查詢以 JSON API 逐一呼叫＋截圖驗收（2026-12-22）',
}


def tests_in(path):
    tree = ast.parse((ROOT / path).read_text(encoding='utf-8'))
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.FunctionDef) and n.name.startswith('test'):
            out.append(n.name)
    return out


def main():
    cover = {r: [] for r in REQ}
    for path, reqs in FILE_REQS.items():
        n = len(tests_in(path))
        for r in reqs:
            cover[r].append(f'`{path}`（{n} 項）')
    for name in tests_in('tests/test_v2.py'):
        m = re.match(r'test_(REQ\d+)_(.+)', name)
        if m:
            r = 'REQ-' + m.group(1)[3:]
            cover.setdefault(r, []).append(f'`{m.group(2)}`')
    L = ['# 05 測試追蹤矩陣', '', '> 由 `tools/trace.py` 自動產生，勿手改。✅＝有自動測試；🖐＝人工驗證（寫明怎麼驗）；❌＝尚未驗證。', '',
         '| 需求 | 內容 | 驗證 | 狀態 |', '|---|---|---|---|']
    gaps = []
    for r in sorted(REQ, key=lambda x: int(x[4:])):
        if cover[r]:
            st, how = '✅', '、'.join(cover[r])
        elif r in MANUAL:
            st, how = '🖐', MANUAL[r]
        else:
            st, how = '❌', '—'
            gaps.append(r)
        L.append(f'| {r} | {REQ[r][:60]} | {how} | {st} |')
    L += ['', f'未驗證：{"、".join(gaps) if gaps else "無"}']
    (ROOT / 'docs' / '05_測試追蹤矩陣.md').write_text('\n'.join(L) + '\n', encoding='utf-8')
    print(f'{len(REQ)} 條需求；未驗證：{gaps}')


if __name__ == '__main__':
    main()
