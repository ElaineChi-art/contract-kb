"""清理層（clean / silver）測試：python3 -m unittest tests.test_clean  或  python3 tests/test_clean.py

fixture 皆為自 data/build/kb.sqlite 或 data/raw 抽取文字複製的真實片段（註明來源文件 id）。
需要整份文件的少數案例（73b42d9476f0 重複第二十五條等）讀 data/raw + data/cache/extract，
資料不在時自動 skip。
"""
import pathlib
import sqlite3
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline.clean import zh  # noqa: E402
from pipeline.clean.dates import to_iso  # noqa: E402
from pipeline.clean.en import clean_commonpaper, clean_cuad, parse_commonpaper  # noqa: E402
from pipeline.clean.quality import check_batch, evaluate  # noqa: E402
from pipeline.clean.segment_zh import cn2int, rule_units, segment_zh  # noqa: E402
from pipeline.clean.zh import (clean_law, clean_zh, is_deleted, join_decision,  # noqa: E402
                               r3_page_numbers, r4_join_hard_wraps, r5_cjk_spaces,
                               r6a_charset, r6b_zh_punct, r12_law_strip)

DB = ROOT / 'data/build/kb.sqlite'


# ---------------------------------------------------------------- 真實片段
# ey-mandatory:0179f6169b75 第2頁頁首裸頁碼（\f 後的「2」）＋接行「（含停靠站）」
EY0179 = ('（二）站牌、候車亭應揭示事項： \n１、業者名稱、票價、路線名稱、路線編號、本站站名、行駛路線圖\f2 \n'
          '（含停靠站）、行車時刻表 或尖離峰班距（含始末班車發車時\n間）、消費爭議處理申訴（客服）專線。 \n'
          '２、站牌已無多餘空間時，票價揭示方式得以網路、電話等電子資訊\n代替前目之方式，以供查詢。 ')
# ey-mandatory:fa681e9ac9f2「第 2 頁，共 2 頁」接在句中
EYFA68 = ('七、應記載護理之家定型化契約終止時，長期照護費之退還，其記載方\n式參考護理之家定型化契約範本第十九條規定。 \n'
          '八、應記載消費者遷出護理之家所遺留之物品，護理之家應妥為保管，\n'
          '並應定期催告消費者取回，所定期限不得少於 30 日，其記載方式\f第 2 頁，共 2 頁 \n'
          '參考護理之家定型化契約範本第二十條規定。 \n')
# ey-templates:1f96999f8b8f「 - 2 -」
EY1F96 = ('第三條 \n  搬運費： \f - 2 - \n□ 採包價方式收費，總金額新台幣○元。 \n'
          '□ 採車次方式收費，每車次新台幣○元，預估車次○次，視實際\n運送車次數計算費用，但總金額不得超過新台幣○元。 \n')
# ey-templates:56f4fa5dc670 頁首右對齊頁碼
EY56F4 = ('                                         1 \n  活期（儲蓄）存款契約附屬金融卡定型化約款範本 \n'
          '金融監督管理委員會 98 年11 月6日金管銀合字第  \n09800351080 號公告訂定，並自 99年2月28日生效 \n')
# ey-templates:9c7186fe6457 表格「項次」欄的 1、2（不是頁碼）
EY9C71 = ('     填表日期  年  月  日 \n項次 內容 備註說明 \n1 \n□有□無包括未登記之改建、增建、\n加建、違建部分： \n'
          '□壹樓  平方公尺□  樓  平方公尺。 \n□頂樓  平方公尺。 \n□其他處所：    平方公尺。 \n'
          '若為違建（未依法申請增、加建之建\n物） ，出租人應確實加以說明，使承\n租人得以充分認知此範圍之建物隨時\n'
          '有被拆除之虞或其他危險。 \n2 \n建物型態：_________。 \n')
# ey-mandatory:6657b2cb6ea1 不得記載事項（N011 斷行在「第四十七條或」、□ 勾選欄）
EY6657_N = ('中古汽車買賣定型化契約不得記載事項 \n'
            '一、不得以定型化契約條款概括約定買受人已完成定型化契約條款之審閱，轉\n換舉證責任。 \n'
            '二、不得約定買受人應繳回買賣契約書及其附件。 \n'
            '三、不得約定出賣人收取之定金逾契約總價金之百分之十。 \n'
            '四、以分期付款方式之買賣契約，不得約定買受人一期未繳其餘各期視為全部\n到期，或得立即收回車輛。 \n'
            '出賣人除能證明其所受損害超過買賣標的物現金交易總價百分之十者 ， 不得\n'
            '約定沒收已付價金逾買賣標的物現金交易總價之百分之十。 \n'
            '五、不得約定以營業稅或其他名義，要求買受人給付買賣價金以外之金額。 但\n辦理過戶手續費及規費不在此限。 \n'
            '六、不得約定拒絕買受人為期前清償。 \n不得約定買受人為期前清償者，應支付手續費、違約金及其他費用。 \n'
            '七、不得約定廣告、傳單或其他宣傳品僅供參考。 \n'
            '八、不得約定變更民法上有關瑕疵擔保之期間。但有利於買受人者，不在此限。 \n'
            '九、不得對買受人約定懲罰性違約金。 \n'
            '十、不得以保證書、使用說明書或車主手冊，約定與契約相反或牴觸之事項。 \n'
            '十一、出賣人與買受人合意定第一審管轄法院者，不得約定排除消費者保護法\n'
            '第四十七條或民事訴訟法第四百三十六條之九有關小額訴訟管轄法院規\n定之適用。 ')
EY6657_FORM = ('（九）車身號碼：          \n如有引擎號碼，其引擎號碼為______________。 \n'
               '出賣人說明本汽車之引擎係  □原裝 □已換過原廠新引擎  □已換過原\n廠中古引擎 \n□不知。 \n'
               '（十）領牌日：  年  月  日。 \n（十一）領照日：  年  月  日。 \n（十二）排氣量：        立方公分。 \n'
               '1.由雙方確認下列現有配備： \n')
# ey-templates:07e9b442aa2d 第五點 標題行
EY07E9 = ('業者於簽約後提供之附件、行程表或說明會之說明內容與第二\n項、前項、廣告、宣傳文件等書面文件記載不符者，以最有利於\n'
          '消費者之內容為準。 \n第五點 海外旅遊學習活動之費用及給付方式 \n'
          '海外旅遊學習活動費用總額共計新臺幣____元（下稱海外旅遊\n學習活動費用總額） 。除雙方另有約定外，不得要求增減費用。 \n'
          '消費者應依下列約定繳付費用。但雙方另有書面約定者，不在\n此限： \n一、收費方式： \n□簽訂契約時全部繳清。 \n')
# ey-templates:46804ecebd27 字距拉開
EY46804 = ('第十八條（郵輪船票服務交易消費爭議處理） \n本契約履約過程中發生爭議時，乙方應即主動與甲方協商解決之。 \n'
           '乙 方 消 費 爭 議 處 理 申 訴 （ 客 服 ） 專 線 或 電 子 信 箱 ：\n_____________________。 \n')
# ey-templates:75fa08a31977「第 十 一 條  （約束準則）」
EY75FA = '護理之家應提供之服務。 \n \n第 十 一 條  （約束準則） \n  丙方有下列行為之一，甲方經勸\n阻、疏導無法制止'
# ey-templates:43c7a198c977 條文內引用「第七條…」「第八條…」位於行首
EY43C7 = ('本條第一項各款代為聯繫事項與第七條第一項各款辦理事項不得\n重覆勾選。 \n'
          '第  九   條 「跨國（境）婚姻媒合相關費用」 \n第七條辦理費用為新臺幣              元整。 （如附件四） \n'
          '第八條代為聯繫事項之行政管銷費用為新臺幣               \n元整（如附件五） \n')
# ey-mandatory:fa681e9ac9f2 一般護理之家 十、十一、
EYFA68_10 = ('九、應記載護理之家應提供之服務項目。 \n十、應記載收費項目及金額。 \n十一、應記載保證金之退還。 \n')


def _doc_text(doc_suffix):
    """讀整份 EY 文件的抽取文字（走 data/cache/extract 快取）。資料不在就 skip。"""
    if not DB.exists():
        raise unittest.SkipTest('沒有 kb.sqlite')
    from pipeline.extract import extract
    con = sqlite3.connect(f'file:{DB}?mode=ro', uri=True)
    try:
        row = con.execute('select url from document where id like ?', ('%' + doc_suffix,)).fetchone()
    finally:
        con.close()
    if not row:
        raise unittest.SkipTest(doc_suffix)
    p = ROOT / 'data/raw/ey/files' / (row[0].rsplit('/', 1)[-1] + '.bin')
    if not p.exists():
        raise unittest.SkipTest(str(p))
    return extract(p).text


def _digits_cjk(s):
    return ''.join(c for c in s if c.isdigit() or '\u4e00' <= c <= '\u9fff')


# ---------------------------------------------------------------- R3 頁碼
class TestR3(unittest.TestCase):
    def test_pos_bare_number_after_formfeed(self):
        t, n = r3_page_numbers(EY0179)
        self.assertEqual(n, 1)
        self.assertNotIn('\f2', t)
        self.assertIn('行駛路線圖', t)
        self.assertIn('（含停靠站）', t)

    def test_pos_page_of_total(self):
        t, n = r3_page_numbers(EYFA68)
        self.assertEqual(n, 1)
        self.assertNotIn('第 2 頁', t)
        self.assertIn('不得少於 30 日', t)  # 數字不能掉

    def test_pos_dash_number(self):
        t, n = r3_page_numbers(EY1F96)
        self.assertEqual(n, 1)
        self.assertNotIn('- 2 -', t)

    def test_pos_right_aligned_header(self):
        t, n = r3_page_numbers('\f' + EY56F4)
        self.assertEqual(n, 1)
        self.assertTrue(t.lstrip().startswith('活期'))
        self.assertIn('98 年11 月6日', t)

    def test_neg_table_item_numbers(self):
        t, n = r3_page_numbers(EY9C71)
        self.assertEqual(n, 0)
        self.assertEqual(t, EY9C71)

    def test_neg_list_and_date_blanks(self):
        t, n = r3_page_numbers(EY6657_FORM)
        self.assertEqual(n, 0)
        self.assertIn('1.由雙方確認', t)
        self.assertIn('（十一）領照日：  年  月  日。', t)

    def test_neg_numbers_in_sentence(self):
        s = '金融監督管理委員會 100年10月 \n本契約第 2 條規定。\n'
        self.assertEqual(r3_page_numbers(s), (s, 0))


# ---------------------------------------------------------------- R4 硬換行
class TestR4(unittest.TestCase):
    def test_pos_n011_reference_wrap(self):
        t = clean_zh(EY6657_N).text
        self.assertIn('不得約定排除消費者保護法第四十七條或民事訴訟法第四百三十六條之九有關小額訴訟管轄法院規定之適用。', t)

    def test_pos_mid_word_wrap(self):
        t = clean_zh(EY0179).text
        self.assertIn('行駛路線圖（含停靠站）、行車時刻表或尖離峰班距（含始末班車發車時間）', t)

    def test_pos_item_wrap(self):
        t = clean_zh(EY6657_N).text
        self.assertIn('一、不得以定型化契約條款概括約定買受人已完成定型化契約條款之審閱，轉換舉證責任。', t)

    def test_neg_form_line(self):
        t = clean_zh(EY6657_FORM).text
        self.assertIn('\n□不知。', t)  # 勾選欄不併入上一行

    def test_neg_title_line(self):
        t = clean_zh(EY07E9).text
        self.assertIn('\n第五點 海外旅遊學習活動之費用及給付方式\n海外旅遊學習活動費用總額', t)

    def test_neg_next_heading(self):
        t = clean_zh(EYFA68_10).text
        self.assertEqual(t.count('\n'), 2)
        self.assertIn('\n十一、應記載保證金之退還。', t)

    def test_join_decision_reasons(self):
        W = 34
        self.assertEqual(join_decision('四、以分期付款方式之買賣契約，不得約定買受人一期未繳其餘各期視為全部', '到期，或得立即收回車輛。', W), 'join')
        self.assertEqual(join_decision('九、應記載護理之家應提供之服務項目。', '十、應記載收費項目及金額。', W), 'not_cjk_wrap')
        self.assertEqual(join_decision('出賣人說明本汽車之引擎係  □原裝 □已換過原廠新引擎  □已換過原', '廠中古引擎', W), 'form_line')

    def test_idempotent(self):
        once = clean_zh(EY6657_N).text
        self.assertEqual(clean_zh(once).text, once)


# ---------------------------------------------------------------- R5 中文間空白
class TestR5(unittest.TestCase):
    def test_pos_single_space_between_cjk(self):
        t, n = r5_cjk_spaces('行車時刻表 或尖離峰班距')
        self.assertEqual((t, n), ('行車時刻表或尖離峰班距', 1))

    def test_pos_spaced_out_chars(self):
        t, n = r5_cjk_spaces(EY46804)
        self.assertIn('乙方消費爭議處理申訴（客服）專線或電子信箱：', t)
        self.assertGreater(n, 10)

    def test_pos_spaced_article_number(self):
        t, _ = r5_cjk_spaces(EY75FA)
        self.assertIn('第十一條  （約束準則）', t)  # 編號內空白去掉，標題前的版面空白保留

    def test_neg_digits_and_ascii(self):
        s = '經濟部 100 年 8 月 18 日經商字第 10002420870 號公告'
        self.assertEqual(r5_cjk_spaces(s), (s, 0))

    def test_neg_layout_gap(self):
        s = '（三）型式：     型。 '
        self.assertEqual(r5_cjk_spaces(s)[0], s)

    def test_neg_heading_gap(self):
        s = '第八條 保固責任'
        self.assertEqual(r5_cjk_spaces(s), (s, 0))


# ---------------------------------------------------------------- R6 字元
class TestR6(unittest.TestCase):
    def test_pos_fullwidth_digits(self):
        t, n = r6a_charset('１、業者名稱、票價')
        self.assertEqual(t, '1、業者名稱、票價')
        self.assertEqual(n, 1)

    def test_pos_compat_ideographs(self):
        # ey-templates:7210547fde1e「法\uf9a8」、b182e887cfdf「○○\uf98e」、8af2a35212c3「急難\uf997絡人」
        self.assertEqual(r6a_charset('政府法\uf9a8等不可抗力')[0], '政府法令等不可抗力')
        self.assertEqual(r6a_charset('中華民國○○\uf98e○○月')[0], '中華民國○○年○○月')
        self.assertEqual(r6a_charset('海外急難\uf997絡人姓名')[0], '海外急難聯絡人姓名')
        self.assertEqual(r6a_charset('定型化\uf909約範本')[0], '定型化契約範本')

    def test_pos_pua_checkbox(self):
        # ey-templates:873c03d515de / e890a695bc07 / 78b1ebe19638 的 \uf0a3 勾選框
        self.assertEqual(r6a_charset('\uf0a3(一)單純郵輪國外旅')[0], '□(一)單純郵輪國外旅')
        self.assertEqual(r6a_charset('\uf0a3日間托育：每週')[0], '□日間托育：每週')
        self.assertEqual(r6a_charset('\uf0a3（一）一次撥付型')[0], '□（一）一次撥付型')

    def test_neg_keep_fullwidth_punct_and_symbols(self):
        s = '（含停靠站）、行車時刻表；○年○月○日：「甲方」！'
        self.assertEqual(r6a_charset(s), (s, 0))

    def test_pua_f098_verified_bullet(self):
        # 2026-12-22 渲染原 PDF 確認 \uf098 顯示為「●」（國內固定航線載客船舶乘客運送範本附件）
        self.assertEqual(r6a_charset('\uf098上開物品共計')[0], '●上開物品共計')

    def test_neg_unknown_pua_kept(self):
        # 沒對照過原檔的私用區字：保留不猜，交給品質關卡擋下、人工確認
        s = '\ue123上開物品共計'
        self.assertEqual(r6a_charset(s)[0], s)

    def test_neg_no_whole_text_nfkc(self):
        s = '①第一項 ㈠ ½ ㎡'
        self.assertEqual(r6a_charset(s)[0], s)

    def test_r6b_pos(self):
        self.assertEqual(r6b_zh_punct('辦理(以下簡稱甲方)')[0], '辦理（以下簡稱甲方）')
        self.assertEqual(r6b_zh_punct('甲方,乙方')[0], '甲方，乙方')
        self.assertEqual(r6b_zh_punct('如下:一')[0], '如下：一')

    def test_r6b_neg(self):
        for s in ['(VCD/DVD)', '1,000 元', '12:30', 'Section (a), (b)']:
            self.assertEqual(r6b_zh_punct(s), (s, 0))


# ---------------------------------------------------------------- R12 刪除條文
class TestR12(unittest.TestCase):
    def test_pos(self):
        for s in ['（刪除）', '（刪除）。', '（本條刪除）', '刪除', '(刪除)']:
            self.assertTrue(is_deleted(s), s)

    def test_neg(self):
        # law_article 中句內提到「刪除」的真實條文
        for s in ['修正法規廢止少數條文時，得保留所廢條文之條次，並於其下加括弧，註明「刪除」二字。',
                  '當事人得請求刪除之。', '']:
            self.assertFalse(is_deleted(s), s)

    def test_clean_law(self):
        self.assertEqual(clean_law('第一項\r\n第二項 \r\n').text, '第一項\n第二項')
        self.assertEqual(clean_law('政府法\uf9a8').text, '政府法令')
        self.assertEqual(r12_law_strip('  （刪除）\r\n')[0], '（刪除）')


# ---------------------------------------------------------------- 編號 / 日期
class TestNumbers(unittest.TestCase):
    def test_cn2int(self):
        cases = {'十': 10, '十一': 11, '二十一': 21, '一百零三': 103, '一〇三': 103, '壹拾貳': 12,
                 '四百三十六': 436, '47': 47, '十 一': 11}
        for s, v in cases.items():
            self.assertEqual(cn2int(s), v, s)

    def test_to_iso(self):
        cases = {'2024-03-05': '2024-03-05', '20240305': '2024-03-05', '115年11月6日': '2026-11-06',
                 '中華民國103年11月12日': '2014-11-12', '中華民國一百零三年十一月十二日': '2014-11-12',
                 '103.11.12': '2014-11-12', '1031112': '2014-11-12', '2024-03-05T00:00:00': '2024-03-05',
                 '19460000': None, '': None, None: None, '2024-02-30': None}
        for s, v in cases.items():
            self.assertEqual(to_iso(s), v, s)


# ---------------------------------------------------------------- 分段
class TestSegment(unittest.TestCase):
    def _check_positions(self, full, secs):
        for s in secs:
            self.assertEqual(full[s.char_start:s.char_end], s.text)

    def test_n011_n012_reference_not_article(self):
        full = clean_zh(EY6657_N).text
        secs = segment_zh(full)
        self._check_positions(full, secs)
        items = [s for s in secs if s.level == 'item']
        self.assertEqual([s.number_int for s in items], list(range(1, 12)))
        self.assertFalse([s for s in secs if s.level == 'article'])
        self.assertTrue(all(s.section_kind == 'must_not' for s in items))
        self.assertIn('第四百三十六條之九', items[-1].text)

    def test_reference_at_line_start_raw(self):
        # 未清理（硬換行仍在）也不能把「第四十七條或…」切成條
        secs = segment_zh(EY6657_N)
        self.assertFalse([s for s in secs if s.level == 'article'])
        self.assertEqual(len([s for s in secs if s.level == 'item']), 11)

    def test_436_9_variants(self):
        # ey-templates:196497265146 / b3af8b10d668 條文內「第四百三十六條之九」位於行首
        txt = ('第二十條（管轄法院）\n因本契約發生之消費訴訟，雙方同意以□□地方法院為第一審管轄法院。但不得排除消費者保護法第四十七條及民事訴訟法\n'
               '第四百三十六條之九規定小額訴訟管轄法院之適用。\n第二十一條（未盡事宜）\n本契約如有未盡事宜，依相關法令。')
        secs = [s for s in segment_zh(txt) if s.level == 'article']
        self.assertEqual([s.number_int for s in secs], [20, 21])

    def test_absorbed_line_start_refs(self):
        secs = segment_zh(clean_zh(EY43C7).text)
        arts = [s for s in secs if s.level == 'article']
        self.assertEqual([s.number_int for s in arts], [9])
        self.assertTrue(any(f.startswith('absorbed') for f in arts[0].flags))
        self.assertIn('第八條代為聯繫事項', arts[0].text)

    def test_space_inside_item_number(self):
        txt = '十、應記載收費項目及金額。\n十一 、應記載保證金之退還。\n'
        items = [s for s in segment_zh(txt) if s.level == 'item']
        self.assertEqual([(s.number_int, s.number_raw) for s in items], [(10, '十、'), (11, '十一、')])

    def test_ten_eleven_not_merged(self):
        full = clean_zh(EYFA68_10).text
        items = [s for s in segment_zh(full) if s.level == 'item']
        self.assertEqual([s.number_int for s in items], [9, 10, 11])
        self.assertNotIn('十一、', items[1].text)

    def test_must_must_not_headers(self):
        txt = ('護理之家定型化契約應記載事項：\n一、應記載契約審閱期。\n二、應記載服務項目。\n'
               '護理之家定型化契約不得記載事項：\n一、不得約定拋棄契約審閱期。\n二、不得約定免責。\n'
               '附件一 收費明細表\n一、月費\n')
        secs = segment_zh(txt)
        kinds = [(s.number_raw, s.section_kind) for s in secs if s.level == 'item']
        self.assertEqual(kinds, [('一、', 'must'), ('二、', 'must'), ('一、', 'must_not'), ('二、', 'must_not'), ('一、', None)])
        self.assertEqual(len(rule_units(secs)), 4)

    def test_title_and_spaced_article(self):
        full = clean_zh(EY75FA).text
        arts = [s for s in segment_zh(full) if s.level == 'article']
        self.assertEqual((arts[0].number_int, arts[0].number_raw, arts[0].title), (11, '第十一條', '約束準則'))

    def test_duplicate_article_25_in_subcontracts(self):
        full = clean_zh(_doc_text('73b42d9476f0')).text
        secs = segment_zh(full)
        self._check_positions(full, secs)
        self.assertFalse([s for s in secs if s.level == 'article' and ('number_dup' in s.flags or 'number_back' in s.flags)])
        parts = [s for s in secs if s.level == 'part' and s.parent_idx is None and s.title.endswith('範本')]
        self.assertGreaterEqual(len(parts), 2)
        a25 = [s for s in secs if s.level == 'article' and s.number_int == 25]
        self.assertGreaterEqual(len(a25), 2)
        self.assertEqual(len({s.parent_idx for s in a25}), len(a25))  # 每個第二十五條屬不同子契約

    def test_real_doc_6657_counts(self):
        full = clean_zh(_doc_text('6657b2cb6ea1')).text
        secs = segment_zh(full)
        self._check_positions(full, secs)
        nn = [s for s in rule_units(secs) if s.section_kind == 'must_not']
        self.assertEqual(len(nn), 11)


# ---------------------------------------------------------------- 英文
LOHA = ('2. PRICE\n\nThe price is [***] per unit.\n\n1\n\nSource: LOHA CO. LTD., F-1, 12/9/2019\n\n\n\n\n\n3. GOODS\n\n'
        'Supplier shall deliver the Goods.\n')



class TestSegmentAnnexAndInline(unittest.TestCase):
    """2026-12-22 實測發現的切段錯誤（購車貸款同意書、停車場範本、信用卡句中清單）之回歸測試；文字為合成。"""
    T = '測試定型化契約應記載及不得記載事項'

    def units(self, text):
        return [(u.section_kind, u.number_raw) for u in rule_units(segment_zh(text, self.T))]

    def test_form_title_after_rules_is_annex(self):
        t = '壹、應記載事項\n一、甲應通知乙。\n二、乙應付款。\n貳、不得記載事項\n一、不得約定拋棄審閱期間。\n\n同意書\n一、立同意書人同意設定抵押。\n二、本人已瞭解。'
        self.assertEqual(self.units(t), [('must', '一、'), ('must', '二、'), ('must_not', '一、')])

    def test_template_after_rules_is_annex(self):
        t = '壹、應記載事項\n一、甲應通知乙。\n計時計次停車場公告事項範本\n一、本停車場停車種類。\n二、收費方式。'
        self.assertEqual(self.units(t), [('must', '一、')])

    def test_bracket_annex(self):
        t = '壹、應記載事項\n一、甲應通知乙。\n【附件一】\n非適用本契約之情形：\n一、臨時訂席。'
        self.assertEqual(self.units(t), [('must', '一、')])

    def test_inline_list_after_colon_is_child(self):
        t = ('壹、應記載事項\n一、（掛失）\n持卡人有下列情形之一者，仍應負擔損失：\n一、他人冒用為持卡人容許者。\n二、持卡人故意者。\n'
             '二、（溢繳）\n溢繳款項應返還。\n三、（終止）\n應通知。')
        secs = segment_zh(t, self.T)
        self.assertEqual(self.units(t), [('must', '一、'), ('must', '二、'), ('must', '三、')])
        first = rule_units(secs)[0]
        self.assertEqual([x.number_raw for x in secs if x.parent_idx == first.idx], ['一、', '二、'])

    def test_template_contract_title_not_annex(self):
        # 範本（非應記載事項）裡的「○○契約書」標題照舊，不當附件
        t = '房屋租賃契約書\n第一條 租賃標的\n第二條 租期'
        self.assertEqual([x.level for x in segment_zh(t, '房屋租賃契約書範本')], ['article', 'article'])

class TestEnglish(unittest.TestCase):
    def test_cuad_footer_and_offsets(self):
        r = clean_cuad(LOHA)
        self.assertNotIn('Source:', r.text)
        self.assertNotIn('\n1\n', r.text)
        self.assertNotIn('\n\n\n', r.text)
        self.assertIn('[***]', r.text)
        for needle in ['[***]', '3. GOODS', 'Supplier shall deliver']:
            o = LOHA.index(needle)
            cs, ce, exact = r.offsets.map_span(o, o + len(needle))
            self.assertTrue(exact)
            self.assertEqual(r.text[cs:ce], needle)
            self.assertEqual(r.offsets.to_orig(cs), o)

    def test_cuad_neg_numbers_in_body(self):
        s = 'Section 1\n\nThe fee is 2 dollars.\n'
        self.assertEqual(clean_cuad(s).text, s)

    def test_commonpaper_parse(self):
        md = ('## <span class="header_2" id="1">1. Service</span>\n\n'
              '1. <span class="header_3" id="1.1">Access.</span> Provider will make the **Service** available.\n\n'
              '    a. Customer may use it &amp; enjoy.\n\n'
              '2. <span class="header_3" id="1.2">Support.</span> Provider will provide support.\n')
        self.assertNotIn('<span', clean_commonpaper(md).text)
        secs = parse_commonpaper(md)
        levels = [(s.level, s.number_raw) for s in secs]
        self.assertEqual(levels[0][0], 'part')
        self.assertEqual(levels, [('part', ''), ('article', '1'), ('item', '1.a'), ('article', '2')])
        self.assertTrue(all('<' not in s.text and '**' not in s.text for s in secs))
        self.assertEqual(secs[1].title, 'Access')


    def test_commonpaper_real_csa(self):
        # data/raw/commonpaper/CSA__CSA.md 開頭（節錄）
        md = ('# Cloud Service Agreement\n\n'
              '1. <span class="header_2" id="1">Service</span>\n'
              '    1. <span class="header_3" id="1.1">Access and Use.</span>  During the <span class="orderform_link">Subscription Period</span> '
              'and subject to the terms of this Agreement, <span class="coverpage_link">Customer</span> may (a) access and use the Cloud Service.\n'
              '    2. <span class="header_3" id="1.2">Support.</span>  During the <span class="orderform_link">Subscription Period</span>, '
              '<span class="coverpage_link">Provider</span> will provide <span class="orderform_link">Technical Support</span> as described in the Order Form.\n\n'
              '2. <span class="header_2" id="2">Restrictions & Obligations</span>\n'
              '    1. <span class="header_3" id="2.1">Restrictions on Customer.</span>\n'
              '        a. Except as expressly permitted by this Agreement, <span class="coverpage_link">Customer</span> will not (i) reverse engineer the Product.\n')
        secs = parse_commonpaper(md)
        got = [(s.level, s.number_raw, s.title) for s in secs]
        self.assertEqual(got, [('article', '1', 'Service'), ('item', '1.1', 'Access and Use'), ('item', '1.2', 'Support'),
                                   ('article', '2', 'Restrictions & Obligations'), ('item', '2.1', 'Restrictions on Customer'),
                                   ('subitem', '2.1.a', '')])
        self.assertIn('Customer may (a) access and use the Cloud Service.', secs[1].text)
        self.assertTrue(all('<span' not in s.text for s in secs))


# ---------------------------------------------------------------- 品質檢查
class TestQuality(unittest.TestCase):
    def test_before_after(self):
        raw = EYFA68 + '\n' + EY46804
        before = check_batch([('d', raw.replace('\f', '\n'), segment_zh(raw))])  # 現行 ey.py 以 \n 接頁
        c = clean_zh(raw)
        after = check_batch([('d', c.text, segment_zh(c.text), {'R4_decisions': c.stats.get('R4_decisions')})])
        self.assertGreater(before['counts'].get('page_lines', 0), 0)
        self.assertGreater(before['counts'].get('cjk_single_space', 0), 0)
        self.assertEqual(after['counts'].get('page_lines', 0), 0)
        self.assertEqual(after['counts'].get('cjk_single_space', 0), 0)
        self.assertTrue(evaluate(before))
        self.assertEqual(evaluate(after), [])


# ---------------------------------------------------------------- 抽取
class TestExtract(unittest.TestCase):
    def test_no_text_and_html(self):
        from pipeline.extract import extract_bytes
        import io
        from pypdf import PdfWriter
        w = PdfWriter(); w.add_blank_page(width=595, height=842); buf = io.BytesIO(); w.write(buf)
        e = extract_bytes(buf.getvalue(), 'scan.pdf')
        self.assertEqual((e.fmt, e.text, e.pages), ('pdf', '', 1))
        self.assertTrue(any('無法抽取文字' in w for w in e.warnings))
        h = extract_bytes('<html><body><p>第一條 本契約</p><p>第二條 甲方應給付新臺幣一萬元，於期限內繳清全部費用以完成本契約；逾期未繳清者，乙方得定相當期限催告甲方給付。</p></body></html>'.encode(), 'a.html')
        self.assertEqual(h.fmt, 'html')
        self.assertIn('第二條', h.text)

    def test_pick_main(self):
        from pipeline.extract import Extracted, pick_main
        body = '本契約' * 40
        main = Extracted('房屋租賃定型化契約範本\n' + body, 'pdf', 'pypdf', 'x1', 2)
        odt = Extracted('房屋租賃定型化契約範本\n' + body * 2, 'odt', 'odt-xml', 'x1', 1)
        rev = Extracted('房屋租賃定型化契約範本修正總說明\n' + body * 3, 'pdf', 'pypdf', 'x1', 3)
        empty = Extracted('', 'pdf', 'pypdf', 'x1', 1, ['無法抽取文字（可能為掃描檔）'])
        # 同 ingest/ey.py：標題在開頭 > PDF > 較長
        chosen, info = pick_main([('a', main), ('b', odt), ('d', empty)], '房屋租賃定型化契約範本')
        self.assertEqual(chosen[0], 'a')
        self.assertEqual(info['skipped_no_text'], ['d'])
        self.assertIsNone(info['excluded_reason'])
        # 選中的是修正總說明／對照表 → 給 excluded_reason，交主程式標記
        chosen, info = pick_main([('a', main), ('c', rev)], '房屋租賃定型化契約範本')
        self.assertEqual(chosen[0], 'c')
        self.assertTrue(info['excluded_reason'])
        self.assertTrue(info['revision_flags']['c'])
        self.assertEqual(pick_main([('d', empty)], 'x')[0], None)



class TestRuling(unittest.TestCase):
    """行政函釋清理（pipeline/clean/ruling.py）。片段取自銀行局行政函釋資料集（台財融 781246077 等）與金管會 RSS。"""

    BANK = ('\n主    旨：各金融機構辦理銀行法第八條規定之定期存款業務，其期限至少應在一個\n          月以上；同時定期存款中途解約未存滿一個月者，依照「定期存款中途解\n'
            '          約及逾期處理辦法」之規定，不予計息，故仍不得比照活期存款利率計息\n          ，請  查照。\n說    明：依據美商花旗銀行台北分行七十八年七月十四日函辦理。\n\n')

    def test_hard_wrap_joined_and_indent_removed(self):
        from pipeline.clean.ruling import clean
        t, hits = clean(self.BANK)
        self.assertIn('其期限至少應在一個月以上', t)
        self.assertIn('不予計息，故仍不得比照活期存款利率計息，請  查照。', t)
        self.assertIn('\n說    明：依據', t)                    # 「說明」是新段落，不接回
        self.assertGreater(hits['R-RUL-WRAP'], 0)
        self.assertGreater(hits['R-RUL-INDENT'], 0)

    def test_enumerated_items_not_joined(self):
        from pipeline.clean.ruling import clean
        t, _ = clean('說    明：一  依據銀行法\n          二  銀行對於顧客之存款\n           (一) 逾期放款')
        self.assertEqual(t.count('\n'), 2)

    def test_prefix_and_html(self):
        from pipeline.clean.ruling import clean
        t, hits = clean('全文內容：信用合作社之職工退休基金')
        self.assertEqual(t, '信用合作社之職工退休基金')
        self.assertEqual(hits['R-RUL-PREFIX'], 1)
        t, hits = clean('<p>金融監督管理委員會　令</p>\n<p>發文日期：中華民國115年12月21日<br>發文字號：金管證投字第1150385861號<br>&amp;</p>', is_html=True)
        self.assertNotIn('<', t)
        self.assertIn('發文字號：金管證投字第1150385861號', t)
        self.assertTrue(t.endswith('&'))

    def test_doc_digits_cross_source(self):
        from pipeline.clean.ruling import doc_digits
        self.assertEqual(doc_digits('金管銀票 10340004690'), doc_digits('金管銀票字第10340004690號'))
        self.assertEqual(doc_digits('（71）台財融 19764'), '19764')
        self.assertIsNone(doc_digits('無文號'))

    def test_repeal_title(self):
        from pipeline.clean.ruling import repealed_doc_nos
        t = '廢止行政院金融監督管理委員會中華民國96年5月28日金管證二字第09600253141號令。(金管證券字第1150384685號)'
        self.assertEqual(repealed_doc_nos(t, '1150384685'), [('金管證二字第09600253141號', '09600253141')])
        self.assertEqual(repealed_doc_nos('有關修正「公開發行公司出席股東會使用委託書規則」部分條文之令。(金管證交字第1150385135號)', '1150385135'), [])

if __name__ == '__main__':
    unittest.main(verbosity=1)
