from io import BytesIO
from unittest import TestCase
from zipfile import ZipFile
from email.message import Message
import xlsx_audit


class Audit(TestCase):
    def upload(self, data):
        headers = Message()
        headers["Content-Type"] = "multipart/form-data; boundary=example"
        return xlsx_audit.upload(headers, (
            b'--example\r\nContent-Disposition: form-data; name="product"\r\n\r\nNOVA RP\r\n'
            b'--example\r\nContent-Disposition: form-data; name="report"; filename="export.xlsx"\r\n\r\n'
            + data + b'\r\n--example--\r\n'))

    def book(self, rows):
        buf = BytesIO()
        with ZipFile(buf, "w") as z:
            xml = "<worksheet>"
            for i, row in enumerate(rows, 1):
                xml += "<row>" + "".join(f'<c r="{k}{i}"><v>{v}</v></c>'
                                         for k, v in zip("ABCDEFG", row)) + "</row>"
            z.writestr("xl/worksheets/sheet1.xml", xml + "</worksheet>")
        return buf.getvalue()

    def test_group_breakdown(self):
        rows = [["Поисковый запрос","№ Кампании","Расход, ₽","Клики","Конверсии","Название группы","№ Группы"],
                ["a","12","15","3","1","&lt;b&gt;","1"], ["b","12","10","2","0","&lt;b&gt;","1"],
                ["c","12","5","1","0","&lt;b&gt;","2"]]
        status, page = self.upload(self.book(rows))
        self.assertEqual(status, 200)
        self.assertIn("&lt;b&gt; · № 1</td><td>25.00</td><td>5</td><td>1</td><td>20.00</td><td>25.00", page.decode())
        self.assertIn("№ 2</td><td>5.00</td><td>1</td><td>0</td><td>0.00</td><td>—", page.decode())

    def test_search(self):
        rows = [["Поисковый запрос","№ Кампании","Расход, ₽","Клики","Конверсии"],
                ["Итого","","15","3","1"], ["&lt;script&gt;","12","15","3","1"]]
        status, page = self.upload(self.book(rows))
        self.assertEqual(status, 200)
        self.assertIn("CPA 15.00 ₽", page.decode())
        self.assertIn(b"&lt;script&gt;", page)

    def test_network(self):
        rows = [["Название площадки","№ Кампании","Расход, ₽","Клики","Конверсии",
                 "Тип площадки","Тип условия показа"],["site","4","5","1","0","Сети","Фраза"]]
        self.assertIn("РСЯ", self.upload(self.book(rows))[1].decode())
        rows[1][2] = "-1"
        self.assertEqual(self.upload(self.book(rows))[0], 400)

    def test_invalid(self):
        for data in (b"bad", self.book([["other"]])):
            self.assertEqual(self.upload(data)[0], 400)

    def test_priorities_by_campaign(self):
        rows = [["Поисковый запрос","№ Кампании","Расход, ₽","Клики","Конверсии"],
                ["NOVA RP","1","30","3","0"], ["nova rp","1","20","1","2"],
                ["&lt;b&gt;","1","50","3","0"], ["","2","25","1","0"]]
        status, page = self.upload(self.book(rows))
        self.assertEqual(status, 200)
        first, second = page.decode().split('id="priorities-2"')
        self.assertIn("50.0%", first)
        self.assertIn("кликов — 1", first)
        self.assertIn("&lt;b&gt;", first)
        self.assertIn("Нет конверсий", second)
        self.assertIn("без названия запроса", second)
        self.assertNotIn("50.0%", second)

    def test_network_priority(self):
        rows = [["Название площадки","№ Кампании","Расход, ₽","Клики","Конверсии",
                 "Тип площадки","Тип условия показа"],["site","4","5","1","0","Сети","Фраза"],
                ["site","4","5","1","1","Сети","Аудитория"]]
        page = self.upload(self.book(rows))[1].decode()
        self.assertNotIn("Проверить расход без конверсий", page)
        self.assertIn("«Аудитория»", page)

class TrendTests(TestCase):
    book = Audit.book
    def test_weekly(self):
        rows = [["День","Поисковый запрос","№ Кампании","Расход, ₽","Клики","Конверсии","Тип условия показа"],
                ["15.10.2026","x","1","1","1","0","Фраза"],
                ["01.10.2026","x","1","100","10","2","Фраза"],
                ["08.10.2026","x","1","200","10","1","Автотаргетинг"]]
        page = xlsx_audit.render('a',self.book(rows),'<script>').decode()
        self.assertIn('CPA вырос в 4.00',page)
        self.assertIn('часть недели',page)
        self.assertIn('&lt;script&gt;',page)
        self.assertIn('Автотаргетинг',page)

    def test_multiple_campaigns(self):
        rows = [["Поисковый запрос","№ Кампании","Расход, ₽","Клики","Конверсии"],
                ["q","1","10","2","1"],["q","2","50","3","1"]]
        page = xlsx_audit.render('a',self.book(rows)).decode()
        self.assertIn('несколько кампаний',page)
        self.assertIn('CPA 10.00',page)
        self.assertIn('CPA 50.00',page)

class EconomicsTest(TestCase):
    def test_limits(self):
        limits, crm = xlsx_audit.economics(dict(cpl=b"100", cpql=b"150", crm=b"1 2 1\n2 0"))
        rows = [{"Расход, ₽":"200","Клики":"10"}]
        page = xlsx_audit.lead_report(rows, limits, crm["1"])
        self.assertIn("100.00 ₽ · предел 100 ₽ · в пределах", page)
        self.assertIn("200.00 ₽ · предел 150 ₽ · выше", page)
        self.assertIn("нет данных CRM", xlsx_audit.lead_report(rows, limits, crm["2"]))

    def test_invalid(self):
        for text in (b"1 2 3", b"2 1\n2 2", b"1 -1"):
            with self.assertRaises(xlsx_audit.InputError):
                xlsx_audit.economics(dict(crm=text))

    def test_unverified(self):
        from unittest.mock import patch
        book = Audit().book([["Поисковый запрос","№ Кампании","Расход, ₽","Клики","Конверсии"],
                             ["x","1","12","2","1"]])
        with patch("audit_model.analyze") as model:
            page = xlsx_audit.render("x", book, ai=True)
            model.assert_not_called()
            self.assertIn("Цели не подтверждены", page.decode())

class CampaignComparison(TestCase):
    def test_device_split(self):
        data = Audit().book([["Поисковый запрос","№ Кампании","Расход, ₽","Клики","Конверсии","Тип устройства","Категория запроса"],
                             ["x","1","120","3","2","PC","Целевые"],
                             ["y","2","500","1","0","PC","Широкие"]])
        page = xlsx_audit.render("product", data).decode()
        self.assertEqual(page.count("Сравнение внутри кампании"), 2)
        self.assertIn("PC</td><td>120.00</td><td>3</td><td>40.00</td><td>2</td><td>60.00", page)
        self.assertIn("PC</td><td>500.00</td><td>1</td><td>500.00</td><td>0</td><td>—", page)

    def test_large_without_network_type(self):
        data = Audit().book([["Название площадки","№ Кампании","Расход, ₽","Клики","Конверсии","Тип условия показа","Можно запретить площадку"]]
                            + [["site","2","1","1","0","Фраза","Нет"]] * 10001)
        page = xlsx_audit.render("product", data).decode()
        self.assertIn("Площадки · № 2", page)
        self.assertIn("Нет</td><td>10001.00", page)


class Sensitivity(TestCase):
    def test_campaign_four(self):
        from decimal import Decimal
        text = xlsx_audit.cpa_sensitivity(Decimal("5741.08"), 5, 0)
        for value in ("1435.27 ₽", "+25.0%", "956.85 ₽"):
            self.assertIn(value, text)

    def test_boundaries(self):
        for cost, goals, anomalies, expected in [(10, 0, 0, "не определён"),
                (10, 1, 0, "определить нельзя"), (0, 2, 0, "нулевой"),
                (10, 3, 1, "отложено")]:
            self.assertIn(expected, xlsx_audit.cpa_sensitivity(cost, goals, anomalies))
