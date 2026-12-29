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
