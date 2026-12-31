from io import BytesIO
from unittest import TestCase
from zipfile import ZipFile
from email.message import Message
import xlsx_audit


class Audit(TestCase):
    def upload(self, data, **fields):
        headers = Message()
        headers["Content-Type"] = "multipart/form-data; boundary=example"
        extra = b"".join(f'--example\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode()
                         for key, value in fields.items())
        return xlsx_audit.upload(headers, (extra +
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

    def funnel(self, **fields):
        data = self.book([["Поисковый запрос","№ Кампании","Расход, ₽","Клики","Конверсии"],
                          ["q","1","1000","100","9"]])
        status, page = self.upload(data, **fields)
        self.assertEqual(status, 200)
        return page.decode()

    def test_budget_forecast(self):
        page = self.funnel(orders="1 2 3000", ticket="2000", margin="40", cpo="600")
        for value in ("текущего расхода нужно заказов · 2", "ограничений · 1200.00",
                      "для окупаемости нужно заказов 4", "цели по цене заказа · 5",
                      "минимум дополнительных заказов · 4", "расчётный объём · 6.00"):
            self.assertIn(value, page)

    def test_price_risk(self):
        text = self.funnel(orders="1 2 3000", ticket="1000", margin="50", cpo="500")
        self.assertIn("Пессимистичный · цена заказа 600.00 ₽ (+20%)", text)
        self.assertIn("-500.00 ₽ · ROMI -16.67% · убыток, цена выше цели", text)
        self.assertIn("ROMI 0.00% · окупаемость без запаса, цель соблюдена", text)
        self.assertIn("Оптимистичный · цена заказа 400.00 ₽ (-20%)", text)
        self.assertIn("750.00 ₽ · ROMI 25.00% · расход покрыт", text)

    def test_no_scenario_without_basis(self):
        for orders in ("1 2", "1 0 3000"):
            self.assertNotIn("Пессимистичный", self.funnel(orders=orders, ticket="1000", margin="50"))
        self.assertNotIn("Пессимистичный", self.funnel(orders="1 2 3000", crm="1 5 4 3", ticket="1000", margin="50"))

    def test_forecast_gates(self):
        inputs = dict(ticket="2000", orders="1 2 3000")
        self.assertIn("нулевой марже", self.funnel(**inputs, margin="0"))
        self.assertIn("Запаса до предела нет", self.funnel(**inputs, margin="25"))
        blocked = self.funnel(**inputs, margin="40", crm="1 10 5 4")
        self.assertIn("До роста сверить", blocked)
        self.assertNotIn("расчётный объём", blocked)
        zero = self.funnel(ticket="2000", margin="40", orders="1 0 3000")
        self.assertNotIn("расчётный объём", zero)
        self.assertIn("для окупаемости нужно заказов 4", zero)
        with self.assertRaises(xlsx_audit.InputError):
            xlsx_audit.order_input(dict(orders=b"1 2 3000"))

    def test_sales_funnel(self):
        text = self.funnel(crm="1 20 10 8", orders="1 2", ticket="2000", margin="40")
        for part in ("Заявки · 20 · 20.00%", "Без отметки об обработке · 2",
                     "Заказы · 2 · 25.00%", "10.00% от всех", "последнем этапе · 6",
                     "выручка 4000.00", "маржа после рекламы 600.00", "ROMI 60.00%"):
            self.assertIn(part, text)
        self.assertNotIn("Порог CPL", text)

    def test_unknown_and_zero(self):
        self.assertIn("Число заказов неизвестно", self.funnel(crm="1 20"))
        text = self.funnel(crm="1 0", orders="1 0", ticket="2000", margin="40")
        self.assertIn("ROMI -100.00%", text)
        self.assertIn("Конверсия из заявок недоступна", text)
        self.assertIn("повторные покупки", self.funnel(crm="1 2 1", orders="1 3"))
        with self.assertRaises(xlsx_audit.InputError):
            xlsx_audit.economics(dict(crm=b"1 5 2 3"))

    def test_plan_ranking_and_missing_orders(self):
        rows = [["Поисковый запрос","№ Кампании","Расход, ₽","Клики","Конверсии"],
                ["q","1","1000","10","1"],["q","2","600","20","2"],
                ["q","3","3000","30","3"],["q","4","50","1","2"]]
        status, body = self.upload(self.book(rows), orders="1 2\n2 0", cpo="500",
                                   ticket="1000", margin="40")
        self.assertEqual(status, 200)
        page = body.decode()
        plan = page.split('id="action-plan">')[1].split('</section>')[0]
        self.assertEqual([x.split('"')[0] for x in plan.split('href="#campaign-')[1:]], ["4","2","1","3"])
        self.assertIn("Сверх предела 200.00", plan)
        self.assertIn("Сопоставить клики", plan)
        self.assertIn("не хватает заказов · 2", plan)
        for number in "1234":
            self.assertEqual(page.count(f'id="campaign-{number}"'), 1)

    def test_paid_sales_gate(self):
        def plan(crm, orders):
            return self.funnel(crm=crm, orders=orders, checked="yes", cpo="300", cpl="60").split('id="action-plan">')[1].split('</section>')[0]
        text = plan("1 20", "1 1")
        self.assertIn("заявка 50.00 ₽, оплаченный заказ · 1000.00 ₽", text)
        self.assertIn("4 из 20", text)
        self.assertIn("не увеличивать расход", text)
        self.assertIn("Даже оплата всех", plan("1 3", "1 0"))
        self.assertNotIn("Даже оплата всех", plan("1 4", "1 0"))
        self.assertNotIn("По CRM заявка", plan("1 2", "1 3"))

    def test_pending_contacts_keep_spending_warning(self):
        for orders, expected in ((1, True), (2, False), (4, False)):
            page = self.funnel(crm="1 10 5 3", orders=f"1 {orders}", cpo="600")
            plan = page.split('id="action-plan">')[1].split('</section>')[0]
            self.assertIn("Исправить данные", plan)
            self.assertEqual("По текущим оплатам сверх предела 400.00 ₽" in plan, expected)

    def test_growth_requires_checks(self):
        fields = dict(orders="1 2", ticket="2000", margin="40")
        self.assertNotIn("Перед тестом роста", self.funnel(**fields))
        self.assertIn("Перед тестом роста", self.funnel(**fields, checked="yes"))
        self.assertNotIn("Перед тестом роста", self.funnel(**fields, checked="yes", crm="1 5 4 3"))
        self.assertIn("При удорожании", self.funnel(**fields, checked="yes", cpo="550"))

    def test_plan_groups_query_and_escapes(self):
        rows = [["Поисковый запрос","№ Кампании","Расход, ₽","Клики","Конверсии"],
                ["X","1","200","20","0"],["x","1","10","1","1"],
                ["&lt;b&gt;","1","60","3","0"],["&lt;b&gt;","1","70","2","0"]]
        _, body = self.upload(self.book(rows))
        plan = body.decode().split('id="action-plan">')[1].split('</section>')[0]
        self.assertIn("«&lt;b&gt;»", plan)
        self.assertIn("Расход 130.00 ₽, кликов 5", plan)
        self.assertNotIn("«X»", plan)

    def test_orders_full_form(self):
        rows = [["Поисковый запрос","№ Кампании","Расход, ₽","Клики","Конверсии"],
                ["q","1","100","2","1"],["q","1","200","3","1"],
                ["q","2","250","3","2"],["q","3","800","3","2"]]
        status, page = self.upload(self.book(rows), orders="1 2\r\n2 0", cpo="100",
            events="", checked="yes", ticket="", margin="", sale="", cpl="", cpql="",
            crm="1 3 2", review="yes")
        self.assertEqual(status, 200)
        text = page.decode()
        self.assertLess(text.index("Кампания № 2"), text.index("Кампания № 1"))
        self.assertIn("цена заказа 150.00 ₽", text)
        self.assertIn("сверх цели 100.00 ₽", text)
        self.assertIn("Кампания № 3 · расход 800.00 ₽ · нет данных CRM", text)
        self.assertIn("CPQL по CRM", text)
        self.assertNotIn("Заказы из CRM по кампаниям", self.upload(self.book(rows))[1].decode())

    def test_order_input_errors(self):
        data = self.book([["Поисковый запрос","№ Кампании","Расход, ₽","Клики","Конверсии"],
                          ["q","1","100","2","1"]])
        for fields in [dict(orders="1 1\n1 2"), dict(orders="2 0"), dict(orders="1 -1"),
                       dict(cpo="100"), dict(cpo="0", orders="1 1")]:
            self.assertEqual(self.upload(data, **fields)[0], 400)
        status, page = self.upload(data, orders="1 0")
        self.assertEqual(status, 200)
        self.assertIn("Без целевой", page.decode())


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
