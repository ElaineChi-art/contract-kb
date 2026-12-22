"""本庫人工整理（curation）：所有人工判斷集中在這裡。改這個檔＝產生新的 curation 快照版本（指紋改變）。"""
import re

RELATIONS = [
    ('same_party_multi_territory', '同一方、不同地區', '同一家公司與同一或不同相對人，就不同地區簽多份經銷／代理合約'),
    ('master_child', '主約＋子約', '主契約（MSA 等）與其下的工作說明書、訂單、附約'),
    ('amendment', '原約＋修正協議', '原契約與後續修正、補充、展延協議'),
    ('upstream_downstream', '上下游', '我方向上游取得權利或產品，再向下游授權或銷售'),
    ('renewal', '新舊約', '續約、換約、取代舊約'),
    ('group', '集團內', '母公司簽約、子公司或關係企業履行'),
]

# (id, relation, 標題, 條款類型[CUAD 類別], 檢查方式, 嚴重度, 規格)
CROSS = [
    ('X-TERR-OVERLAP', 'same_party_multi_territory', '地區重疊或獨家衝突', ['Exclusivity', 'Competitive Restriction Exception'], 'deterministic', 'high',
     {'compare': 'territory_sets', 'flag_if': 'intersection_nonempty_and_any_exclusive'}),
    ('X-DEF-DIFF', 'same_party_multi_territory', '同一定義詞內容不同', [], 'deterministic', 'medium', {'compare': 'defined_terms', 'flag_if': 'same_term_different_text'}),
    ('X-LAW-DIFF', 'same_party_multi_territory', '準據法或爭端解決不同', ['Governing Law'], 'deterministic', 'medium', {'compare': 'governing_law', 'flag_if': 'different'}),
    ('X-MASTER-TITLE', 'same_party_multi_territory', '標題或條款使其成為總約（Master）', [], 'ai_with_quote', 'high',
     {'look_for': ['title contains Master', 'clause states it governs other agreements/orders'], 'human_check': '是否有意讓此約管轄其他合約'}),
    ('X-PRECEDENCE', 'master_child', '優先順序條款互相矛盾', [], 'deterministic', 'high', {'compare': 'order_of_precedence', 'flag_if': 'inconsistent'}),
    ('X-ENTIRE', 'master_child', '完整協議條款排除其他文件', [], 'ai_with_quote', 'high', {'look_for': ['entire agreement', 'supersedes']}),
    ('X-AMEND-CHAIN', 'amendment', '有效條文版本', [], 'deterministic', 'high', {'compare': 'amendment_chain', 'flag_if': 'conflicting_or_missing_reference'}),
    ('X-CAP-GAP', 'upstream_downstream', '責任上限／保固對下游承諾不足', ['Cap On Liability', 'Warranty Duration', 'Uncapped Liability'], 'deterministic', 'high',
     {'compare': 'numeric', 'flag_if': 'downstream_commitment_gt_upstream_protection'}),
    ('X-TERM-OVERLAP', 'renewal', '期間交錯、自動續約與終止通知', ['Expiration Date', 'Renewal Term', 'Notice Period To Terminate Renewal'], 'deterministic', 'medium',
     {'compare': 'dates', 'flag_if': 'overlap_or_gap'}),
    ('X-AFFILIATE', 'group', '關係企業定義範圍不一致', [], 'deterministic', 'medium', {'compare': 'defined_terms', 'term': 'Affiliate'}),
    ('X-ASSIGN', 'same_party_multi_territory', '轉讓／控制權變更規定不一致', ['Anti-Assignment', 'Change Of Control'], 'ai_with_quote', 'medium', {}),
    ('X-NONCOMPETE', 'same_party_multi_territory', '競業禁止與他約義務衝突', ['Non-Compete', 'Exclusivity'], 'ai_with_quote', 'high', {}),
    ('X-NOTICE', 'same_party_multi_territory', '通知地址與方式不一致', [], 'deterministic', 'low', {'compare': 'notice_blocks'}),
]

# CUAD 類別 ↔ SALI 條款（只放名稱可明確對應者；其餘留空待人工）
CUAD_SALI = {
    'Governing Law': ('Governing Law Clause', 'exact'),
    'Exclusivity': ('Exclusivity Clause', 'exact'),
    'Anti-Assignment': ('No Assignment Clause', 'related'),
    'Most Favored Nation': ('Most Favored Nation Clause', 'exact'),
    'Renewal Term': ('Renewal Term Clause', 'exact'),
    'Termination For Convenience': ('Termination Clause', 'narrower'),
    'Non-Compete': ('Covenant Not to Compete Clause', 'exact'),
    'Audit Rights': ('Audit Clause', 'related'),
    # 'Insurance'：SALI LMSS（commit 3f9ac0c9）無保險條款類型，不硬對
}

CUAD_FOLDER_SALI = {  # CUAD 合約分類資料夾 → SALI 契約類型（名稱一致者）
    'Distributor': 'Distributor Agreement', 'Reseller': 'Reseller Agreement', 'Agency Agreements': 'Agency Agreement',
    'Franchise': 'Franchise Agreement', 'Supply': 'Supply Agreement', 'Joint Venture': 'Joint Venture Agreement',
    'Service': 'Service Agreement', 'Outsourcing': 'Outsourcing Agreement', 'Sponsorship': 'Sponsorship Agreement',
    'Manufacturing': 'Manufacturing Agreement', 'Hosting': 'Hosting Agreement', 'Maintenance': 'Maintenance Agreement',
    'Development': 'Development Agreement', 'Endorsement': 'Endorsement Agreement', 'Marketing': 'Marketing Agreement',
    'Consulting Agreements': 'Consulting Agreement', 'License_Agreements': 'License (Agreement)', 'Collaboration': 'Collaboration Agreement',
    'Affiliate_Agreements': 'Affiliate Agreement', 'Affiliate Agreement': 'Affiliate Agreement', 'Co_Branding': 'Co-Branding Agreement',
    'Endorsement Agreement': 'Endorsement Agreement', 'IP': 'Intellectual Property Agreement', 'Non_Compete_Non_Solicit': 'Noncompete Agreement',
    'Promotion': 'Promotion Agreement', 'Strategic Alliance': 'Strategic Alliance Agreement', 'Transportation': 'Transportation Agreement',
    # 'Joint Venture _ Filing'（14 份）CUAD 將合資與共同申報混放同一資料夾，改由下方 CUAD_MIXED_FOLDER 逐份判斷
}

# 混放資料夾逐份判斷：依合約本文開頭的標題（2026-12-23 逐份讀過開頭段落確認：12 份為 Rule 13d-1(k) 共同申報、2 份為合資）
CUAD_MIXED_FOLDER = {'Joint Venture _ Filing': [('JOINT FILING', 'Joint Filing Agreement'), ('JOINT VENTURE AGREEMENT', 'Joint Venture Agreement')]}


SEC_OFFER = '證券發行之銷售代理（EX-1.x 承銷附件或 IPO 銷售代理），非商業銷售代理'
EXCLUDE = {  # 人工逐份檢視開頭段落後排除於「條款出現率」統計（2026-12-22）
    'cuad:14a9449b4e8152a3': SEC_OFFER, 'cuad:0ceb15a4c01bcdc7': SEC_OFFER + '；且與 AGREEMENT1 為同一份',
    'cuad:b2e45a281d3c4da8': SEC_OFFER, 'cuad:f2641a93a6aa66a4': SEC_OFFER, 'cuad:5561fa0782b0141f': SEC_OFFER,
    'cuad:7786602a2f8ad113': SEC_OFFER, 'cuad:68cddebdb4818c56': SEC_OFFER, 'cuad:6226053fc767e29f': SEC_OFFER,
    'cuad:75bb5c0a7ad7618a': SEC_OFFER,
    'cuad:052975b81f9779a6': '破產程序中之清算代理（Bon-Ton chapter 11），非商業銷售代理',
    'cuad:44f2d91d2f85cc34': '設備租賃之代理約定（GE Capital 出租人），非商業銷售代理',
    'cuad:43f1872596fe57d5': '修正協議，非完整合約，不計入條款出現率',
    'cuad:eb2ba6f9bdc15445': '修正協議，非完整合約，不計入條款出現率',
    'cuad:83708d8bd4531de8': '附約（Addendum），非完整合約，不計入條款出現率',
}



# 2026-12-22 清理稽核：ADURO 顧問合約兩份全文完全相同（cleaning.md E15）
DUP_REASON = '與另一份收錄文件全文相同（重複收錄），不計入條款出現率'

# 行政院文件名稱正規化
DROP = re.compile(r'定型化契約條款|定型化契約書?|定型化約款|契約書|書面契約|範本|參考範例|應記載事項及不得記載事項|應記載[及或]不得記載事項|不得記載事項')
NOTE = re.compile(r'[（(]本(條款|範例|事項)係主管機關自行公告.*?[)）]')
ALIAS = {'產後護理機構及坐月中心': '產後護理機構及坐月子中心', '巿區汽車客運業旅客運送': '市區汽車客運業旅客運送'}
# 範本子類型 → 應記載事項所屬上位類型（上位規則以 include_descendants 明示適用）
PARENT = {'一般護理之家(委託型)': '一般護理之家', '一般護理之家(自用型)': '一般護理之家'}

# Common Paper 文件 → 契約類型
CP_TYPE = {
    'BAA': ('sali', 'Business Associate Agreement'), 'SLA': ('sali', 'Service Level Agreement'),
    'Mutual-NDA': ('sali', 'Nondisclosure Agreement'),
    'CSA': ('kb', 'Cloud Service Agreement', '雲端服務契約', 'Service Agreement'),
    'PSA': ('kb', 'Professional Services Agreement', '專業服務契約', 'Service Agreement'),
    'Software-License-Agreement': ('kb', 'Software License Agreement', '軟體授權契約', 'License (Agreement)'),
    'DPA': ('kb', 'Data Processing Agreement', '個人資料委託處理契約', 'Data Protection Agreement'),
    'Pilot-Agreement': ('kb', 'Pilot Agreement', '試用（概念驗證）契約', 'Agreements'),
    'Design-Partner-Agreement': ('kb', 'Design Partner Agreement', '設計夥伴（早期使用者）契約', 'Agreements'),
    'Partnership-Agreement': ('kb', 'Business Partnership Agreement', '商業合作夥伴契約（非合夥）', 'Cooperation Agreement'),
    'AI-Addendum': ('kb', 'AI Addendum', 'AI 服務附約', 'Amendment Agreement'),
}
# 條款標題同義對照（只列意義確定相同者；其餘標題不硬套）
SYN = {
    'governing law and chosen courts': 'Governing Law', 'governing law and venue': 'Governing Law',
    'assignment': 'Assignment', 'notices': 'Notice', 'entire agreement': 'Entire Agreement',
    'force majeure': 'Force Majeure', 'severability': 'Severability', 'counterparts': 'Counterpart Signatures',
    'independent contractors': 'Independent Contractor', 'no third-party beneficiary': 'No Third Party Beneficiaries',
    'audit': 'Right to Audit', 'indemnification': 'Indemnification', 'warranties': 'Warranty',
    'disclaimer': 'Disclaimer', 'insurance': 'Insurance', 'survival': 'Survivability',
    'definitions': 'Defined Terms', 'term & termination': 'Term of Agreement and Termination',
    'disclaimer of warranties': 'Warranty Disclaimer', 'disclaimers': 'Disclaimer', 'non-use and non-disclosure': 'Confidentiality',
    'exclusive remedy': 'Sole Remedy', 'force majeure event': 'Force Majeure', 'representations & warranties': 'Representations and Warranties',
    'liability caps': 'Liability Cap', 'export controls': 'Export Compliance', 'damages waiver': 'Waiver of Damages',
    'indirect damages waiver': 'Waiver of Damages', 'logo rights': 'Publicity', 'subcontractors': 'Subcontractors',
    'non-exhaustive remedies': 'Remedies', 'titles and interpretation': 'Headings', 'change orders': 'Change Order',
}

LAW17 = 'TW:消費者保護法:17'
Q_VOID = '違反第一項公告之定型化契約，其定型化契約條款無效。'
Q_IMPLIED = '中央主管機關公告應記載之事項，雖未記載於定型化契約，仍構成契約之內容。'
