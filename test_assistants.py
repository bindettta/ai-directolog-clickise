import json
import unittest
from unittest.mock import Mock, patch

from assistants import revision, demand, propose


class AssistantTests(unittest.TestCase):
    def test_revision(self):
        self.assertEqual(revision(dict(a=1,b=2)), revision(dict(b=2,a=1)))
        self.assertNotEqual(revision(dict(geo="Москва")), revision(dict(geo="Сочи")))

    def test_wordstat(self):
        client = Mock()
        client.top_requests.return_value = {"results": [{"phrase":"цветы"}, {"phrase":"цветы"}]}
        self.assertEqual(demand("букет", client), ["цветы"])
        client.top_requests.assert_called_once_with("букет", 10)

    @patch.dict("os.environ", DRAFT_CHAT_URL="https://example.test/chat/completions",
                DRAFT_CHAT_KEY="fake", DRAFT_CHAT_MODEL="test")
    def test_chat(self):
        http = Mock()
        answer = dict.fromkeys("audience phrases titles texts visual needs motives fears objections offers reasons".split(), ["ремонт", "ремонт"])
        answer["titles"] = ["ремонт", "ремонт в Казани"]
        answer["texts"] = ["Сравните условия", "Обсудите сроки"]
        message = {"content": json.dumps(answer)}
        http.post.return_value = {"choices": [{"message": message}]}
        result = propose({"geography":"Казань", "niche":"ремонт"}, http)
        self.assertEqual(len(result["Гипотезы модели"][0]["Варианты"]), 2)
        http.post.assert_called_once()
        self.assertIn("Казань", http.post.call_args.args[2]["messages"][1]["content"])
        message["content"] = "{}"
        with self.assertRaises(KeyError):
            propose({}, http)

    def test_regional(self):
        from integrations.wordstat import WordstatClient
        http = Mock()
        http.post.return_value = {"results": [{"phrase":"цветы цена","count":"321"},
                                              {"phrase":"цветы бесплатно","count":"10"}]}
        client = WordstatClient("fake", "folder", http)
        report = demand("цветы", client, region="43")
        self.assertEqual(http.post.call_args.args[2]["regions"], ["43"])
        self.assertEqual(report["Запросы за 30 дней"]["Стоимость"]["цветы цена"], 321)
        self.assertIn(["бесплатно"], report.values())
        with self.assertRaises(ValueError):
            demand("цветы", client, region="")
        http.post.assert_called_once()
