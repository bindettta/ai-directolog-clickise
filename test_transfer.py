from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch, Mock
import direct_review as d
from integrations.yandex_direct.search_plan import populate

class Transfer(TestCase):
    groups = [{"AdGroup":{"Name":"test","RegionIds":[1]}, "Keywords":["x"], "TextAds":[{"Title":"x"}]}]

    def test_partial(self):
        api = Mock(base_url="https://example.test")
        api.http.post.side_effect = [{"result":{"AddResults":[{"Id":4}]}},
                                     {"result":{"AddResults":[{"Errors":[{}]}]}}]
        with self.assertRaises(ValueError):
            populate(api, 1, self.groups, Mock())
        self.assertEqual(api.http.post.call_count, 2)

    def test_same_project_different_accounts(self):
        with TemporaryDirectory() as folder, patch.dict("os.environ", CLICKISE_DATA=folder, CLICKISE_LOGINS="one,two,three"):
            stores = [d.Project(login, "same") for login in ("one","two","three")]
            for index, store in enumerate(stores):
                store.put("current","brief",dict(niche=index))
                store.reserve("network-1")
            self.assertEqual([s.get("current","brief")["niche"] for s in stores],[0,1,2])

    def test_private_flow(self):
        with TemporaryDirectory() as folder, patch.dict("os.environ", CLICKISE_DATA=folder,
                CLICKISE_LOGINS="trial", CLICKISE_EMPTY_DRAFT_LOGIN="trial",
                CLICKISE_SEARCH_DRAFT_LOGIN="trial", YANDEX_DIRECT_OAUTH_TOKEN="sample"):
            store = d.Project("trial", "demo")
            d.form(store, {"Структура кампаний":{"Кампании":[{"Канал":"Поиск","Пакет Поиска для проверки":self.groups}]},
                           "Перед запуском":{"Версия материалов":"v1"}})
            ticket, name, *_ = store.get("current","empty_ticket")
            data = dict(account="trial", project="demo", ticket=ticket, confirm=name, mode="search")
            with patch.object(d, "create_empty", return_value={"verified":[{"State":"OFF","Status":"DRAFT"}],
                                                              "created":{"Id":5}}), patch.object(d,"YandexDirectClient") as client:
                api = client.return_value
                api.base_url = "https://example.test"
                api.http.post.side_effect = [{"result":{"AddResults":[{"Id":i}]}} for i in [6,7,8]]
                self.assertIn("DRAFT/OFF", d.submit(data))
                self.assertEqual(store.get("v1","transfer_Ads_0"), [8])
                self.assertEqual(api.http.post.call_args.args[2]["params"]["Ads"][0]["AdGroupId"],6)
                with self.assertRaises(ValueError):
                    d.submit(data)


class Network(TestCase):
    def setUp(self):
        import network_transfer as n
        self.n = n
        self.packet = {"Название":"Широкие ключи", "Условия":["ремонт"], "Регион":970,
                       "Ссылка":"https://example.test"}
        self.export = {"Структура кампаний":{"Кампании":[{"Канал":"РСЯ","Пакет РСЯ для проверки":[self.packet]}]}}
        self.groups = n.prepare(self.export,"A","B","hash")
        self.api = Mock(base_url="https://example.test")
        self.row = {"Id":1,"Name":"test","Status":"DRAFT","State":"OFF",
                    "UnifiedCampaign":{"BiddingStrategy":{"Search":{"BiddingStrategyType":"SERVING_OFF"},
                    "Network":{"BiddingStrategyType":"WB_MAXIMUM_CONVERSION_RATE"}}}}
        self.read = [{"result":{"Campaigns":[self.row]}},{"result":{"AdGroups":[]}}]

    def test_transfer(self):
        self.api.http.post.side_effect = self.read + [{"result":{"AddResults":[{"Id":i}]}} for i in (2,3,4)]
        self.n.transfer(self.api,1,"test",self.groups,Mock())
        ad = self.api.http.post.call_args.args[2]["params"]["Ads"][0]
        self.assertEqual(ad["TextAd"]["AdImageHash"],"hash")
        self.assertEqual(ad["AdGroupId"],2)

    def test_reject(self):
        self.packet["Название"]="Интересы"
        with self.assertRaises(ValueError):
            self.n.prepare(self.export,"A","B","hash")
        self.row["State"]="ON"
        self.api.http.post.side_effect=self.read
        with self.assertRaises(ValueError):
            self.n.transfer(self.api,1,"test",self.groups,Mock())
        self.assertEqual(self.api.http.post.call_count,1)

    def test_reservation(self):
        with TemporaryDirectory() as folder, patch.dict("os.environ", CLICKISE_DATA=folder):
            store = d.Project("demo","network")
            store.reserve("network-1")
            with self.assertRaises(ValueError):
                store.reserve("network-1")
