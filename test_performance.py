from unittest import TestCase
from unittest.mock import patch
import monthly
import performance


@patch.dict("os.environ", CLICKISE_LOGINS="trial", YANDEX_DIRECT_OAUTH_TOKEN="sample",
            CLICKISE_COUNTERS='{"trial":123}', YANDEX_METRIKA_TOKEN="other")
class Reports(TestCase):
    def run_report(self, source="direct", account="trial"):
        return performance.page(dict(account=account, days=30, source=source)).decode()

    @patch("performance.read", return_value="CampaignId\tImpressions\tClicks\tCost\n11\t80\t2\t150.50")
    def test_direct(self, read):
        self.assertIn("75.25", self.run_report())
        req = read.call_args.args[0]
        self.assertEqual(req.get_header("Client-login"), "trial")
        self.assertNotIn("sample", req.full_url)

    @patch("performance.read", return_value=None)
    def test_pending(self, read):
        self.assertIn("формируется", self.run_report())
        for name in ("demo", "missing"):
            with self.assertRaises(ValueError):
                self.run_report(account=name)
        read.assert_called_once()

    @patch("performance.read", return_value='{"totals":[200,100],"sampled":true}')
    def test_counter(self, read):
        self.assertIn("Выборочные", self.run_report("metrika"))
        self.assertIn("ids=123", read.call_args.args[0].full_url)

    def test_history(self):
        rows = monthly.FORM.split('required>')[-1].split('</textarea>')[0]
        a,b,c = monthly.analyze(rows, 5000, 150000)
        self.assertIn("масштабирование", a)
        self.assertIn("паузу", b)
        self.assertIn("паузу", c)
        self.assertIn("10833.33", c)
        self.assertIn("CPC 35.00 → 75.00", c)
        with self.assertRaises(ValueError):
            monthly.analyze(rows+'\n'+rows, 5000, 150000)


class Approval(TestCase):
    def test_once(self):
        import direct_review as d
        import tempfile
        with tempfile.TemporaryDirectory() as folder, patch.dict("os.environ", CLICKISE_DATA=folder,
                CLICKISE_LOGINS="trial", CLICKISE_EMPTY_DRAFT_LOGIN="trial", YANDEX_DIRECT_OAUTH_TOKEN="sample"):
            store = d.Project("trial", "demo")
            d.form(store, {"Структура кампаний":{"Кампании":[{"Канал":"Поиск"}]},
                           "Перед запуском":{"Версия материалов":"1"}})
            ticket, name, *_ = store.get("current","empty_ticket")
            data = dict(account="trial", project="demo", ticket=ticket, confirm=name)
            with patch.object(d, "create_empty", return_value={"verified":[{"State":"OFF","Status":"DRAFT"}],
                                                              "created":{"Id":5}}) as create:
                with self.assertRaises(ValueError):
                    d.submit(dict(data, confirm="нет"))
                self.assertIn("DRAFT/OFF", d.submit(data))
                with self.assertRaises(ValueError):
                    d.submit(data)
                create.assert_called_once()


class BudgetGuard(TestCase):
    def test_incomplete_followup(self):
        row, = monthly.analyze("X|2026-01|7500|400|15\nX|2026-02|12500|-|10",1000,10000)
        for text in ('нет данных','Остановить дальнейшее','минимум 13','Лимит превышен'):
            self.assertIn(text,row)
        self.assertNotIn('CPC',row)
        self.assertNotIn('масштабирование',row)

    def test_full_account(self):
        rows = monthly.analyze("A|2026-01|5000|100|10\nA|2026-02|5000|120|10\nB|2026-02|5000|200|8",1000,10000)
        self.assertIn('Остановить дальнейшее',rows[0])
        self.assertNotIn('Лимит превышен',rows[0])

    def test_old_period_is_historical(self):
        old, current = monthly.analyze("A|2026-02|5000|100|10\nA|2026-01|5000|100|10\nB|2026-03|5000|100|10",1000,20000)
        self.assertIn("За 2026-03 нет данных", old)
        self.assertNotIn("Предложить поэтапное", old)
        self.assertNotIn("историческим", current)

    def test_gap_does_not_trigger_two_month_decisions(self):
        for spend in (5000, 17000):
            row, = monthly.analyze(f"A|2026-01|{spend}|100|10\nA|2026-03|{spend}|100|10",1000,20000)
            self.assertIn("пропущены", row)
            for phrase in ("Предложить", "Два периода", "CPC"):
                self.assertNotIn(phrase, row)

    def test_year_boundary(self):
        row, = monthly.analyze("A|2025-12|5000|100|10\nA|2026-01|5000|100|10",1000,20000)
        self.assertIn("Предложить поэтапное", row)


class CostDiagnosis(TestCase):
    def report(self, second):
        return monthly.analyze("A|2026-01|10000|200|20\nA|2026-02|" + second, 3000, 100000)[0]

    def test_price(self):
        row = self.report("15000|200|20")
        self.assertIn("цены клика +250.00", row)
        self.assertIn("Сначала сравнить цену", row)
        self.assertNotIn("масштабирование", row)

    def test_conversion(self):
        row = self.report("10000|200|10")
        self.assertIn("конверсии +500.00", row)
        self.assertIn("Сначала сверить цели", row)

    def test_offset(self):
        self.assertIn("цены клика -150.00 ₽, конверсии +450.00", self.report("8000|200|10"))

    def test_equal(self):
        self.assertIn("Вклад одинаковый", self.report("20000|200|10"))

    def test_no_basis(self):
        self.assertIn("нужны клики", self.report("15000|-|20"))
        self.assertIn("CPA не определён", self.report("15000|200|0"))
        self.assertIn("Мало заявок для", self.report("15000|200|1"))
        self.assertNotIn("Рост CPA", self.report("8000|200|20"))


class IncompleteReports(TestCase):
    @patch("performance.build_opener")
    def test_short_response_with_valid_header(self, opener):
        response = opener.return_value.open.return_value.__enter__.return_value
        response.status = 200
        response.headers = {"Content-Length": "90"}
        response.read.return_value = b"CampaignId\tImpressions\tClicks\tCost\n"
        with self.assertRaisesRegex(ValueError, "Неполный"):
            performance.campaign_stats("trial", "2027-01-01", "2027-01-02", "mock")

    @patch("performance.read")
    def test_bad_row_invalidates_whole_report(self, read):
        for suffix in ("0\t500", "0_0", "", "1e-1000", "NaN"):
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                read.return_value = ("CampaignId\tImpressions\tClicks\tCost\n"
                                     "8\t10\t1\t150.50\n7\t10\t1\t" + suffix)
                performance.campaign_stats("trial", "2027-01-01", "2027-01-02", "mock")
