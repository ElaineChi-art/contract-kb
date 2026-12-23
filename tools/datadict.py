"""從 schema/v2.sql 自動產生：docs/02_資料字典.md、docs/03_ER圖.md（Mermaid）。
依《資料庫系統設計與實務》頁70–89（欄位屬性）、《系統分析與設計》IMG_1127（資料字典格式）。schema 一改就重跑，文件不會過時。"""
import re, sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SQL = (ROOT / 'schema' / 'v2.sql').read_text(encoding='utf-8')

# 表的中文說明（給非工程師看）
TABLE_ZH = {
    'jurisdiction': '準據法代碼表', 'party_role': '我方立場代碼表', 'source': '資料源', 'source_snapshot': '資料源快照（每次下載一筆）',
    'raw_file': '原始檔（快照內每個檔案）', 'contract_type': '契約類型', 'clause_type': '條款類型', 'clause_type_map': '條款類型對照（CUAD↔SALI）',
    'confusable_pair': '容易混淆的契約類型組', 'type_signal': '類型辨識特徵', 'document': '文件（範本／公告／真實合約）',
    'document_text': '文件全文（原文＋清理後）', 'clean_hit': '清理紀錄（每份文件每條清理規則改幾處）', 'section': '段落（條／點／項／款）',
    'annotation': '律師標註（CUAD）', 'gold': '標準答案（評估用）', 'law': '法規', 'law_article': '法條', 'clause_stat': '條款出現率',
    'rule': '審閱規則', 'rule_scope': '規則適用範圍', 'rule_basis': '規則依據（逐字引文）', 'confirm_question': '套用前要先確認的問題',
    'relation_type': '多約關係種類', 'cross_check': '多約交叉檢查', 'cross_check_clause': '交叉檢查要比的條款', 'rule_cross_check': '規則↔交叉檢查',
    'kb_meta': '版本資訊',
    'ruling': '行政函釋（金管會 RSS＋銀行局全文）', 'ruling_repeal': '函釋廢止公告 → 被廢止文號',
    'nli_hypothesis': 'ContractNLI 假設（17 個）', 'nli_document': 'ContractNLI 文件（對應 document）', 'nli_span': 'ContractNLI 段落位置',
    'nli_label': 'ContractNLI 判定（蘊含／矛盾／未提及）', 'nli_evidence': 'ContractNLI 證據段落',
    'acord_query': 'ACORD 律師查詢', 'acord_clause': 'ACORD 條款', 'acord_pair': 'ACORD 查詢×條款評分（0–4＝1–5 星）',
    'maud_question': 'MAUD 題目', 'maud_answer': 'MAUD 答案選項與標籤', 'maud_text': 'MAUD 交易要點原文（去重）', 'maud_example': 'MAUD 例題',
    'ledgar_label': 'LEDGAR 主題標籤（僅供訓練評測）', 'ledgar_provision': 'LEDGAR 條款（僅供訓練評測）',
}


def comments():
    """抓 schema 裡每個欄位後面的 -- 註解。"""
    out, table = {}, None
    for line in SQL.split('\n'):
        m = re.match(r'CREATE TABLE (\w+)', line)
        if m:
            table = m.group(1)
            continue
        if table and line.startswith(')'):
            table = None
            continue
        m = re.match(r'\s+(\w+)\s+\w+.*?--\s*(.+)$', line)
        if table and m:
            out[(table, m.group(1))] = m.group(2).strip()
    return out


def main():
    c = sqlite3.connect(':memory:')
    c.executescript(SQL)
    com = comments()
    tables = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY rowid")]
    L = ['# 資料字典（自動產生，勿手改）', '', '> 由 `tools/datadict.py` 從 `schema/v2.sql` 產生。PK＝主鍵、FK＝外鍵、必填＝NOT NULL。', '']
    er = ['```mermaid', 'erDiagram']
    for t in tables:
        L += [f'## {t}　{TABLE_ZH.get(t, "")}', '', '| 欄位 | 型態 | PK | 必填 | 預設 | 外鍵 → | 說明 |', '|---|---|---|---|---|---|---|']
        fks = {r[3]: f'{r[2]}.{r[4]}' for r in c.execute(f'PRAGMA foreign_key_list("{t}")')}
        cols = list(c.execute(f'PRAGMA table_info("{t}")'))
        for _, name, typ, notnull, dflt, pk in cols:
            L.append(f"| {name} | {typ} | {'✓' if pk else ''} | {'✓' if notnull or pk else ''} | {dflt or ''} | {fks.get(name, '')} | {com.get((t, name), '')} |")
        uniq = [r[1] for r in c.execute(f'PRAGMA index_list("{t}")') if r[2] and r[3] == 'u']
        for u in uniq:
            L.append(f"\n唯一鍵：{', '.join(r[2] for r in c.execute(f'PRAGMA index_info(\"{u}\")'))}")
        L.append('')
        er.append(f'  {t} {{')
        for _, name, typ, notnull, dflt, pk in cols:
            tag = ' PK' if pk else (' FK' if name in fks else '')
            er.append(f'    {(typ or "TEXT").split("(")[0]} {name}{tag}')
        er.append('  }')
    for t in tables:
        seen = set()
        for r in c.execute(f'PRAGMA foreign_key_list("{t}")'):
            if (r[2], t) in seen:
                continue
            seen.add((r[2], t))
            er.append(f'  {r[2]} ||--o{{ {t} : "{r[3]}"')
    er.append('```')
    views = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='view'")]
    L += ['## 檢視（view，衍生值即時計算）', ''] + [f'- `{v}`' for v in views]
    (ROOT / 'docs' / '02_資料字典.md').write_text('\n'.join(L) + '\n', encoding='utf-8')
    (ROOT / 'docs' / '03_ER圖.md').write_text('# ER 圖（自動產生）\n\n實線＝已宣告的外鍵。舊版藏在文字／JSON 裡的關聯，v2 已全部改成外鍵。\n\n' + '\n'.join(er) + '\n', encoding='utf-8')
    print(f'{len(tables)} 張表、{len(views)} 個檢視 → docs/02_資料字典.md、docs/03_ER圖.md')


if __name__ == '__main__':
    main()
