"""中文條文的共用樣式：條號、項次、款次、章節大標。zh.py（R4 判斷不接行）與 segment_zh.py（R1/R2 切段）共用，
確保「清理時不接的行」與「切段時認得的標題」是同一套定義。"""
import re

CJK = '\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff'           # 擴充 A、基本區、相容區（相容字在 R6 前也算中文）
NUM_ZH = '〇零一二三四五六七八九十百千兩'
NUM_ZH_SP = rf'[{NUM_ZH}](?:[ \t]?[{NUM_ZH}])*'          # 允許 PDF 抽字在數字間夾單一空白：「十 一」
NUM_ANY = rf'(?:{NUM_ZH_SP}|\d{{1,3}})'
NUM_UPPER = '壹貳參叁肆伍陸柒捌玖拾佰'

# 第N條／第N點：後面緊接這些字表示是「引用」不是條次（R2；沿用 ey.py 的否定前瞻並補上或、至、規定、約定）。
# 只看「緊接」的字（R5 已去掉中文字間的單一空白）；「所」只在所定／所列／所稱…時才算引用，避免誤殺「第八條所有權保留」。
REF_AFTER = re.compile(r'(?:[之第及或至與，,。；;]|、第|[ \t][，,。；;、]|規定|約定|所[定列稱載示訂指述生需規]|前段|後段|但書|以外|各款|各項|附件|附表)')
# 「第X條、」後面不是「第」：可能是「第二十條、公設民營托嬰中心不適用條次」這種以頓號分隔的真條次，交給 R2 上下文判定
COMMA_AFTER = re.compile(r'、(?!第)')
ARTICLE = re.compile(rf'^[ \t\u3000]*[★☆※＊*]?[ \t]*(第[ \t]*({NUM_ANY})[ \t]*([條点點]))')
PART = re.compile(rf'^[ \t\u3000]*(([{NUM_UPPER}]+)[ \t]*、)')
ITEM = re.compile(rf'^[ \t\u3000]*(({NUM_ZH_SP})[ \t]*、)')
SUBITEM = re.compile(rf'^[ \t\u3000]*([（(][ \t]*({NUM_ZH_SP})[ \t]*[）)])')
ANNEX = re.compile(r'^[ \t\u3000]*(附件|附表|附錄|附註)[\s\d一二三四五六七八九十（(：:、]')

# 無編號的章節大標（structure.py SEC_N/SEC_M 的變體）：「○○不得記載事項」「○○約款不得記載事項」「○○不得記載事項部分：」
SEC_MUST_NOT = re.compile(r'^([壹貳參叁肆伍陸]、)?(?!.*應記載)[^，。；]{0,50}?不得記載(之)?事項(部分)?[:：]?$')
SEC_MUST = re.compile(r'^([壹貳參叁肆伍陸]、)?(?!.*不得記載)[^，。；]{0,50}?應記載(之)?事項(部分)?[:：]?$')
DOC_TITLE_MIXED = re.compile(r'^[^，。；]{0,60}應記載(事項)?[及或與]不得記載(之)?事項[^，。；]{0,20}$')
DEFINITION = re.compile(r'^[（(]?(名詞|用詞|用語)?(定義|釋義)(及[^，。；]{0,8})?[）)]?$')


def is_reference(after):
    """第N條後面「緊接」的文字是否表示「條文引用」。after＝條／點字之後的原文。
    只看緊接的字：條號標題後的分隔空白由 R5 保留，所以「第五條 第二期以後保險費…」是標題；
    「第五條第二項」「第四十七條或…」「第三條、第四條」是引用。"""
    return bool(REF_AFTER.match(after))


def heading_kind(line):
    """回傳這一行開頭是哪一種編號標題（'part'/'article'/'item'/'subitem'/'section'/'annex'）或 None；
    第N條如果是引用（is_reference）則回傳 None。"""
    m = ARTICLE.match(line)
    if m:
        return None if is_reference(line[m.end():]) else 'article'
    if PART.match(line):
        return 'part'
    if ITEM.match(line):
        return 'item'
    if SUBITEM.match(line):
        return 'subitem'
    k = re.sub(r'\s', '', line)
    if k and (SEC_MUST_NOT.match(k) or SEC_MUST.match(k) or DOC_TITLE_MIXED.match(k)):
        return 'section'
    if ANNEX.match(line):
        return 'annex'
    return None
