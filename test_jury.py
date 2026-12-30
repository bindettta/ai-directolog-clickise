import json
import re
import base64
import os
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from unittest.mock import patch
from urllib.parse import urlencode

import jury
from app import FIELDS


class JuryTest(unittest.TestCase):
    def test_trial(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {
            "JURY_WORDSTAT_LIMIT": "0", "JURY_MODEL_LIMIT": "0", "CLICKISE_DATA": folder, "CLICKISE_LOGINS": "private",
            "YANDEX_DIRECT_CLIENT_LOGIN": "private", "JURY_PASSWORD": "sample-test-password"
        }), patch.object(jury, "HTTPServer", lambda addr, cls: server):
            from http.server import HTTPServer
            server = HTTPServer(("127.0.0.1", 0), jury.JuryHandler)
            ready = threading.Event()
            run = server.serve_forever
            def start():
                ready.set()
                run(poll_interval=0.05)
            server.serve_forever = start
            thread = threading.Thread(target=jury.serve, daemon=True)
            thread.start()
            self.assertTrue(ready.wait(2))
            try:
                def request(path, body=None, host=None, origin=None, auth="Basic " + base64.b64encode(
                        b"jury:sample-test-password").decode()):
                    conn = HTTPConnection("127.0.0.1", server.server_port, timeout=3)
                    conn.request("GET" if body is None else "POST", path, body,
                                 {"Authorization": auth, "Origin": origin or f"http://127.0.0.1:{server.server_port}", **({"Host": host} if host else {})})
                    response = conn.getresponse()
                    return response.status, response.read()
                self.assertEqual(request("/", auth="")[0], 401)
                self.assertEqual(request("/insights", auth="")[0], 401)
                status, insights = request("/insights")
                self.assertEqual(status, 200)
                self.assertIn("Менделеев".encode(), insights)
                self.assertNotIn(b"__DATA__", insights)
                self.assertEqual(request("/export", "", auth="wrong")[0], 401)
                status, page = request("/")
                self.assertEqual(status, 200)
                self.assertNotIn(b"private", page)
                self.assertNotIn(b"/suggest", page)
                self.assertEqual(request("/?account=private")[0], 400)
                for path in ("/empty", "/performance", "/verify", "/suggest", "/landing", "/pagespeed", "/demand"):
                    self.assertEqual(request(path, "x=y")[0], 403)
                body = urlencode(dict(zip(FIELDS, ("стоматология", "https://example.test",
                    "Новороссийск", "заявки", "100000 ₽", "форма"))))
                status, page = request("/", body + "&share=60")
                self.assertEqual(status, 200)
                for phrase in ("Предпросмотр кампании", "Поиск 60 000 ₽", "РСЯ 40 000 ₽",
                               "<article>", "utm_campaign", "Все данные черновика"):
                    self.assertIn(phrase.encode(), page)
                self.assertIn("стоматология".encode(), request("/")[1])
                self.assertTrue(request("/export", body)[1].startswith(b"{"))
                exported = json.loads(request("/export", body + "&share=60&region=970&rsya_terms=bike%0ABike&rsya_interests=sport")[1])
                search = exported["Структура кампаний"]["Кампании"][0]
                self.assertTrue(search["Пакет Поиска для проверки"][0]["TextAds"])
                network = exported["Структура кампаний"]["Кампании"][1]["Пакет РСЯ для проверки"]
                self.assertEqual([x["Условия"] for x in network], [["bike"], ["sport"]])
                self.assertIn("rsya_", network[0]["Ссылка"])
                self.assertEqual(request("/empty", "mode=search")[0], 403)
                self.assertEqual(os.listdir(folder), [])
                server.public_host = "jury.example.test"
                headers = dict(host=server.public_host, origin="https://jury.example.test")
                self.assertEqual(request("/", **headers)[0], 200)
                self.assertEqual(request("/export", body, **headers)[0], 200)
                self.assertEqual(request("/")[0], 403)
                self.assertEqual(request("/check", body, host=server.public_host)[0], 403)
                self.assertEqual(request("/", body, host=server.public_host, origin="https://other.test")[0], 403)
                path = os.path.join(folder, "quota.sqlite")
                limits = {"/demand": 1, "/suggest": 1}
                server.quota = jury.Quota(path, limits)
                with patch("app.demand", return_value={"Запросы за 30 дней": {"Спрос": {"фраза": 42}}}) as api:
                    request("/demand", body, **headers)
                    api.assert_not_called()
                    for _ in range(2):
                        page = request("/demand", body + "&region=1", **headers)[1]
                        self.assertIn("фраза (42)".encode(), page)
                    server.quota = jury.Quota(path, limits)
                    page = request("/demand", body + "&region=2", **headers)[1]
                    self.assertIn("Лимит запросов".encode(), page)
                    api.assert_called_once()
                with patch("app.propose", side_effect=RuntimeError) as api:
                    request("/suggest", body, **headers)
                    page = request("/suggest", body, **headers)[1]
                    self.assertIn("Лимит запросов".encode(), page)
                    api.assert_called_once()
                server.quota = jury.Quota(path, {"/suggest": 2})
                ad = {"Заголовок": "Стоматология", "Текст": "Запишитесь на приём"}
                model = {"Гипотезы модели": [{"Варианты": [ad]}]}
                with patch("app.propose", return_value=model) as api:
                    page = request("/suggest", body, **headers)[1].decode()
                    choice = re.search('name="choice_id" value="([^"]+)"', page)[1]
                    selected = body + "&choice=1&choice_id=" + choice
                    result = json.loads(request("/export", selected, **headers)[1])
                    self.assertEqual(result["Выбранное объявление"], ad)
                    request("/suggest", selected, **headers)
                    api.assert_called_once()
            finally:
                server.shutdown()
                thread.join(3)
