import unittest
from unittest.mock import Mock
from integrations.yandex_direct.search_plan import prepare, rehearse


class SearchTest(unittest.TestCase):
    def setUp(self):
        self.card = {"Группы": [{"Название": x, "Фразы": [x], "Параметры URL": "utm_source=test",
                                "Варианты": [{"Заголовок": x, "Текст": "Описание"}]}
                               for x in ["Цена", "Заказ"]]}
        self.groups = prepare(self.card, "https://example.test/?a=b#form", "970", "бесплатно")

    def test_partial_match(self):
        self.card["Группы"][0]["Фразы"] = ["монтаж гидрофильтра цена"]
        for negative in ["МОНТАЖ", "цена монтаж", "!монтаж", "[]"]:
            with self.subTest(negative=negative), self.assertRaisesRegex(ValueError, "минус"):
                prepare(self.card, "https://example.test", "1", negative)
        clean = prepare(self.card, "https://example.test", "1", "монтаж своими руками")
        self.assertEqual(clean[0]["AdGroup"]["NegativeKeywords"]["Items"], ["монтаж своими руками"])

    def test_links(self):
        add = Mock(return_value=[{"Id": 10}, {"Id": 20}])
        rehearse(self.groups, 99, add)
        groups, keys, ads = [c.args[1] for c in add.call_args_list]
        self.assertEqual(groups[0]["CampaignId"], 99)
        self.assertEqual(groups[0]["NegativeKeywords"]["Items"], ["бесплатно"])
        self.assertEqual(keys[1], {"AdGroupId": 20, "Keyword": "Заказ"})
        self.assertEqual(ads[0]["AdGroupId"], 10)
        self.assertEqual(ads[0]["TextAd"]["Href"], "https://example.test/?a=b&utm_source=test#form")

    def test_partial(self):
        for result in [[{"Id": 1}], [{"Id": 1}, {"Errors": [1]}], [{"Id": 1}]*2]:
            add = Mock(return_value=result)
            with self.assertRaises(ValueError):
                rehearse(self.groups, 99, add)
            self.assertEqual(add.call_count, 1)

    def test_invalid(self):
        for url, region in [("https://example.test", ""), ("https://example.test?utm_source=x", "1")]:
            with self.assertRaises(ValueError):
                prepare(self.card, url, region, "")

class ReviewTest(unittest.TestCase):
    def test_candidate(self):
        group = {"Название":"A", "Фразы":["дом"], "Параметры URL":"utm_source=test",
                 "Варианты":[{"Заголовок":"A","Текст":"B"}],
                 "Выбранное объявление ИИ на проверку":{"Заголовок":"C","Текст":"D"}}
        card = {"Группы":[group]}
        with self.assertRaisesRegex(ValueError, "минус"):
            prepare(card, "https://example.test", "1", "-ДОМ")
        packet, = prepare(card, "https://example.test", "1", "")
        self.assertEqual(len(packet["TextAds"]), 1)
        self.assertEqual(packet["Кандидат на согласование вне пробной отправки"]["Title"], "C")

