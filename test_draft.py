import json
import tempfile
from unittest.mock import patch
import threading
import unittest
from http.client import HTTPConnection
from http.server import HTTPServer
from urllib.parse import urlencode

from app import Handler
from draft import diagnose


class DraftTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        env = patch.dict("os.environ", CLICKISE_DATA=temp.name, CLICKISE_LOGINS="client-a,client-b,client-c")
        env.start()
        cls.addClassCleanup(env.stop)
        cls.server = HTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join()
        cls.server.server_close()

    def post(self, url, trusted=False, **data):
        conn = HTTPConnection(*self.server.server_address, timeout=3)
        try:
            headers = {"Origin": f"http://127.0.0.1:{self.server.server_port}"} if trusted or url in ("/", "/export") else {}
            conn.request("POST", url, urlencode(data), headers)
            res = conn.getresponse()
            return res.status, res.read().decode()
        finally:
            conn.close()

    def setUp(self):
        self.data = dict(niche="ремонт", geography="Казань", goal="заявки",
                         budget="10 000 ₽", website="https://example.org", lead_definition="звонок")

    def test_complete_form(self):
        fields = dict(self.data, account="demo", project="Тест", share="60", counter="1",
                      cpa="1200", confirmed="да", hours="24/7", objective="2", region="1",
                      phrases="ремонт", exclusions="работа", benefit="Опыт", links="Сайт",
                      callouts="Помощь", rsya_sites="example.org", rsya_terms="ремонт",
                      rsya_interests="Дом", segment_history="нет", approved_limits="А | Б",
                      candidate_limits="В | Г", choice_id="v", choice="1")
        self.assertGreater(len(fields), 24)
        status, body = self.post("/export", **fields)
        self.assertEqual(status, 200)
        self.assertEqual(len(json.loads(body)["Структура кампаний"]["Кампании"]), 2)

    def test_three_examples(self):
        for niche in ("ремонт квартир", "доставка цветов", "курсы английского"):
            self.data["niche"] = niche
            status, body = self.post("/export", **self.data)
            self.assertEqual(status, 200)
            result = json.loads(body)
            self.assertIn(niche, result["Поиск"]["Общий спрос"])
            self.assertIn(niche, result["Варианты объявлений"][0]["Заголовок"])
            self.assertIn(niche, result["РСЯ"]["Гипотеза аудитории"])

    def test_booking_export(self):
        status, body = self.post("/export", **dict(self.data, niche="стоматология"))
        self.assertEqual(status, 200)
        result = json.loads(body)
        self.assertNotIn("заказать стоматология", str(result))
        self.assertIn("запись к стоматологу", result["Поиск"]["Запись"])
        self.assertTrue(any("запись к стоматологу" in ad["Запросы"]
                            for ad in result["Варианты объявлений"]))
        self.assertEqual(["Широкие ключи", "Сайты конкурентов", "Интересы"],
                         [x["Сегмент"] for x in result["ТЗ на креативы"]])

    def test_start_limits(self):
        def export(**fields):
            data = dict(self.data, niche="Наркология", **fields)
            return json.loads(self.post("/export", **data)[1])["Настройки для согласования"]["Корректировки"]
        self.assertNotIn("−100%", export())
        self.assertIn("уточнить", export())
        row = "Младше 18 лет | Только взрослые"
        self.assertIn("Согласовано в брифе — Младше 18 лет −100%", export(approved_limits=row))
        self.assertIn("Предложение", export(candidate_limits=row))
        self.assertNotIn("−100%", export(approved_limits="дети"))
        self.assertIn("±20%", export())

    def test_rsya_separate(self):
        data = dict(self.data, share="0", rsya_terms="база отдыха", rsya_sites="example.org",
                    rsya_interests="Отдых и путешествия")
        card = json.loads(self.post("/export", **data)[1])["Структура кампаний"]["Кампании"][0]
        self.assertEqual(("Максимум конверсий", "За клики"), (card["Стратегия"], card["Оплата"]))
        self.assertEqual([x["Условия"] for x in card["Группы РСЯ"]],
                         [["база отдыха"], ["example.org"], ["Отдых и путешествия"]])
        self.assertTrue(all("rsya_{campaign_id}" in x["Параметры URL"] for x in card["Группы РСЯ"]))

    def test_intent_boundaries(self):
        from draft import detect_intent
        for phrase in ("сцена для концерта", "оценка квартиры", "перезаказать"):
            self.assertEqual(detect_intent(phrase), "Общий спрос")
        self.assertEqual(detect_intent("СКОЛЬКО стоит запись к врачу"), "Стоимость")
        self.assertEqual(detect_intent("онлайн-запись к врачу"), "Запись")

    def test_seeds(self):
        from draft import seed_terms
        self.assertIn("заказать цветы с доставкой", seed_terms("доставка цветов", "Казань"))
        self.assertIn("заказать ремонт велосипедов", seed_terms("ремонт велосипедов", "Казань"))
        self.assertEqual(seed_terms("купить дом Казань", "Казань"), ["купить дом Казань"])
        self.assertFalse(any("заказать" in x for x in seed_terms("юрист", "Москва")))

    def test_urgent_export(self):
        for niche in ("наркология", "эвакуатор", "аварийный сантехник", "вскрытие замков"):
            status, body = self.post("/export", **dict(self.data, niche=niche, share="60"))
            self.assertEqual(status, 200)
            result = json.loads(body)
            self.assertEqual(result["Настройки для согласования"]["Бюджет на неделю, ₽"],
                             {"Поиск": 10000, "РСЯ": 0})
            self.assertEqual(result["ТЗ на креативы"], [])
            self.assertIn("Введено 60%", str(result["Перед запуском"]))

    def test_mixed_demand(self):
        _, body = self.post("/export", **dict(self.data, niche="стоматология", share="60",
                            phrases="стоматология срочно\nстоматология плановый осмотр"))
        result = json.loads(body)
        self.assertEqual(result["Срочность спроса"]["Категория"], "Смешанный")
        self.assertEqual(result["Настройки для согласования"]["Бюджет на неделю, ₽"],
                         {"Не распределено": 10000})

    def test_urgency_exceptions(self):
        from urgency import classify
        for term in ("не срочно", "купить эвакуатор", "наркология реабилитация",
                     "срочно работа", "стоматология рядом", "круглосуточно"):
            self.assertNotEqual(classify(term)[0], "Срочный")
        for term in ("прорвало трубу", "прикурить машину", "адвокат при задержании",
                     "острая зубная боль", "упал сервер", "разбили окно", "срочная доставка"):
            self.assertEqual(classify(term)[0], "Срочный")

    def test_overlap(self):
        _, body = self.post("/export", **self.data, phrases="купить дом\nкупить дом", exclusions="дом")
        result = json.loads(body)
        self.assertEqual(result["Пересечения по точным словам"], ["дом"])
        self.assertEqual(result["Поиск"]["Заказ"], ["купить дом"])

    def test_html(self):
        _, body = self.post("/", **self.data, benefit="<script>test</script>")
        self.assertNotIn("<script>test</script>", body)
        self.assertIn("&lt;script&gt;", body)

    def test_invalid_export(self):
        for key, value in (("website", "javascript:test"), ("budget", "-1"), ("budget", "0")):
            _, body = self.post("/export", **{**self.data, key: value})
            self.assertIn("Проверьте бриф", body)

    def test_thresholds(self):
        self.assertIn("недостаточно", diagnose(299, 100, 0, True, False))
        self.assertIn("CRM", diagnose(300, 100, 0, True, False))
        self.assertIn("Дождаться", diagnose(300, 100, 0, False, False))
        self.assertIn("решение", diagnose(500, 100, 0, True, False))
        self.assertIn("остановка", diagnose(500, 100, 0, True, True))
        self.assertIn("250.00", diagnose(500, 100, 2, True, True))

    def test_check_form(self):
        self.assertEqual(self.post("/check", spend=3, cpa=0, leads=0)[0], 400)
        self.assertIn("CRM", self.post("/check", spend=300, cpa=100, leads=0, mature="on")[1])

    def test_external_requests_require_local_origin(self):
        from unittest.mock import patch
        with patch("app.demand", side_effect=RuntimeError("secret detail")) as client:
            self.assertEqual(self.post("/demand", **self.data)[0], 403)
            client.assert_not_called()
            conn = HTTPConnection(*self.server.server_address, timeout=3)
            try:
                conn.request("POST", "/demand", urlencode(dict(self.data, region="43")),
                             {"Origin": f"http://127.0.0.1:{self.server.server_port}"})
                body = conn.getresponse().read().decode()
                self.assertIn("Ошибка сервиса", body)
                self.assertIn("Казань", body)
                self.assertNotIn("secret detail", body)
                client.assert_called_once_with("ремонт", region="43")
            finally:
                conn.close()

    def test_questions(self):
        self.assertIn("Что именно продаём?", self.post("/", goal="Продажи")[1])

    def test_region_revision(self):
        versions = [json.loads(self.post("/export", **self.data, region=r)[1])["Версия брифа"]
                    for r in ("43", "213")]
        self.assertNotEqual(*versions)

    def test_extensions_export(self):
        url = "https://example.org/order"
        info = dict(links="Заказ|Как заказать|"+url, callouts="Подбор по бюджету")
        draft = json.loads(self.post("/export", **self.data, **info)[1])
        self.assertIn("Счётчики", draft["Варианты объявлений"][0])
        self.assertIn(url, str(draft["Расширения для всех вариантов · на проверку"]))
        self.assertIn("Мобильные", self.post("/", **self.data, **info)[1])

    def test_coverage(self):
        for links, expected in [("", "0/8"), ("Цены||https://example.org/p", "0/8"),
                                ("Цены|Расчёт|https://example.org/p", "1/8")]:
            report = json.loads(self.post("/export", **self.data, links=links)[1])["Полнота объявления"]
            self.assertEqual(report["Быстрые ссылки с URL и описанием"], expected)
            self.assertTrue(report["Что дополнить"])

    def test_psi_version(self):
        from unittest.mock import patch
        self.assertEqual(self.post("/pagespeed", **self.data)[0], 403)
        with patch("app.pagespeed.check", side_effect=lambda url,v: {"Версия": v, "mobile": 78}):
            conn = HTTPConnection(*self.server.server_address, timeout=3)
            conn.request("POST", "/pagespeed", urlencode(self.data),
                         {"Origin": f"http://127.0.0.1:{self.server.server_port}"})
            self.assertEqual(conn.getresponse().status, 200)
            conn.close()
        self.assertIn("mobile", self.post("/export", **self.data)[1])
        self.assertNotIn("mobile", self.post("/export", **dict(self.data, niche="Цветы"))[1])

    def test_campaign_review(self):
        data = dict(self.data, share="67", hours="понедельник МСК", counter="12", objective="34",
                    website="https://example.org/?q=a&q=b#go", budget="10001")
        result = json.loads(self.post("/export", **data)[1])
        settings = result["Настройки для согласования"]
        self.assertEqual(sum(settings["Бюджет на неделю, ₽"].values()), 10001)
        self.assertIn("q=a&q=b&utm_source=yandex", settings["URL для проверки"])
        self.assertTrue(settings["URL для проверки"].endswith("#go"))
        self.assertEqual(len(result["ТЗ на креативы"]), 3)
        self.assertIn("PageSpeed", str(result["Перед запуском"]))
        data["share"] = "101"
        updated = json.loads(self.post("/export", **data)[1])
        self.assertIn("долю Поиска", str(updated["Перед запуском"]))
        self.assertNotEqual(updated["Версия брифа"], result["Версия брифа"])

    def test_landing_origin(self):
        self.assertEqual(self.post("/landing", **self.data)[0], 403)

    def test_project_pipeline(self):
        from assistants import revision, regional_report
        info = dict(self.data, account="client-a", project="Тест", region="43")
        demand = regional_report([{"phrase": "ремонт цена", "count": 73}])
        model = {"Гипотезы модели": [{"Варианты": [{"Заголовок":"Ремонт", "Текст":"Маркер модели"}]}]}
        with patch("app.demand", return_value=demand) as d, patch("app.propose", return_value=model) as m:
            self.assertIn("ремонт цена", self.post("/demand", True, **info)[1])
            info["phrases"] = "ремонт цена"
            self.assertIn("Маркер модели", self.post("/suggest", True, **info)[1])
            self.assertEqual(m.call_args.args[0]["phrases"], info["phrases"])
            def export(**updates):
                return json.loads(self.post("/export", **dict(info, **updates))[1])
            draft = export()
            cid = revision([draft["Версия брифа"], model])
            export(choice_id=cid, choice="1")
            saved = export()
            self.assertEqual(saved["Выбранное объявление"]["Текст"], "Маркер модели")
            self.assertEqual(saved["Фразы из текущего Wordstat в плане"], ["ремонт цена"])
            for other in (export(account="client-b"), export(account="client-c"), export(region="213"), export(project="Другой")):
                self.assertNotIn("Маркер модели", str(other))
                self.assertNotIn("Wordstat •", str(other))
                self.assertNotEqual(other["Версия брифа"], draft["Версия брифа"])
            self.assertNotIn("Выбранное объявление", export(budget="20000"))
            d.assert_called_once()
            m.assert_called_once()

    def test_three_accounts_same_project(self):
        accounts = {"client-a": "Ремонт", "client-b": "Цветы", "client-c": "Мебель"}
        versions = set()
        for account, niche in accounts.items():
            data = dict(self.data, account=account, project="Trial", niche=niche)
            draft = json.loads(self.post("/export", **data)[1])
            self.assertEqual(draft["Кабинет Директа"], account)
            self.assertEqual(draft["Продукт"], niche)
            versions.add(draft["Версия брифа"])
        self.assertEqual(len(versions), 3)
        for account, niche in accounts.items():
            conn = HTTPConnection(*self.server.server_address, timeout=3)
            conn.request("GET", f"/?project=Trial&account={account}")
            page = conn.getresponse().read().decode()
            conn.close()
            self.assertIn(f'name="niche" value="{niche}"', page)
            for other in set(accounts.values()) - {niche}:
                self.assertNotIn(other, page)

    def test_no_unknown_login(self):
        self.assertEqual(self.post("/export", account="unknown", **self.data)[0], 400)

    def test_demo_cannot_read_direct(self):
        with patch("projects.YandexDirectClient") as client:
            self.assertIn("не подтверждено", self.post("/verify", True, account="demo")[1])
            client.assert_not_called()
