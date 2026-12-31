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
                self.assertEqual(request("/demo", auth="")[0],401)
                self.assertEqual(request("/rsya-frames?sample=0",auth="")[0],401)
                self.assertEqual(request("/demo?case=5")[0],400)
                self.assertEqual(request("/demo?price=-1")[0],400)
                for i in range(3):
                    code, example = request(f"/demo?case={i}&price=3170&risk=site")
                    self.assertEqual(code,200)
                    self.assertEqual(example.count(b"<img "),2)
                    for line in ("3170 ₽","превышен","тестовую заявку","Имитация"):
                        self.assertIn(line.encode(),example)
                    self.assertNotIn(b"/owner/",example)
                for j in range(2):
                    self.assertIn(b"sample.onload",request(f"/rsya-frames?sample={j}")[1])
                status, insights = request("/insights")
                self.assertEqual(status, 200)
                self.assertIn("Менделеев".encode(), insights)
                self.assertNotIn(b"__DATA__", insights)
                self.assertEqual(request("/export", "", auth="wrong")[0], 401)
                status, page = request("/")
                self.assertEqual(status, 200)
                sample = re.search(r'<form [^>]+action="/#preview".*?</form>',page.decode(),re.S)[0]
                fields = dict(re.findall(r'name="(\w+)" value="([^"]*)"',sample))
                status,demo = request("/",urlencode(fields))
                self.assertEqual(status,200)
                self.assertIn(b'name="prepare"', demo)
                self.assertIn("Квадратная реклама РСЯ".encode(), demo)
                self.assertIn("Локальные пакеты для проверки · Поиск, РСЯ".encode(),demo)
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
                self.assertEqual(request("/export","project=bad")[0],422)
                base = body + "&region=970&share=60&rsya_terms=service&counter=100&objective=200&cpa=300&confirmed=" + urlencode({"x":"да"})[2:]
                first = json.loads(request("/export",base+"&project=A")[1])
                second = json.loads(request("/export",base.replace("objective=200","objective=300")+"&project=A")[1])
                self.assertNotEqual(first["Версия брифа"],second["Версия брифа"])
                self.assertIn("Максимум конверсий", first["Настройки для согласования"]["Стратегия для обсуждения"])
                self.assertIn("Подтвердить цель", second["Настройки для согласования"]["Стратегия для обсуждения"])
                self.assertIn("Подтверждение цели",str(second["После изменения брифа"]))
                self.assertNotIn("После изменения брифа",json.loads(request("/export",base+"&project=B")[1]))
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
                    changed = json.loads(request("/export",selected+"&benefit=New",**headers)[1])
                    self.assertNotIn("Выбранное объявление",changed)
                    self.assertIn("креативы",str(changed["После изменения брифа"]))
            finally:
                server.shutdown()
                thread.join(3)
