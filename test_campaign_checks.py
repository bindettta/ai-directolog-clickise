import os
import json
import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
from io import BytesIO
from urllib.parse import urlencode
import app
import direct_review as direct
from campaign_checks import RISKS
from network_transfer import prepare
from integrations.yandex_direct.search_plan import rehearse


class Rehearsal(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, CLICKISE_DATA=tmp.name, CLICKISE_LOGINS="one,two,three",
                         CLICKISE_EMPTY_DRAFT_LOGIN="one", YANDEX_DIRECT_OAUTH_TOKEN="sample")
        env.start()
        self.addCleanup(env.stop)

    def post(self, path, data):
        h = object.__new__(app.Handler)
        body = urlencode(data).encode()
        h.path, h.rfile, h.headers = path, BytesIO(body), {"Content-Length":len(body)}
        h.valid_origin = lambda **kwargs: True
        h.wfile = BytesIO()
        h.send_response = lambda status: setattr(h, "status", status)
        h.send_header = lambda *a: None
        h.end_headers = lambda: None
        h.reply = lambda body,status=200: (h.send_response(status),h.wfile.write(body))
        h.do_POST()
        self.assertEqual(h.status,200)
        return h.wfile.getvalue().decode()

    def test_clients(self):
        niches = ["ремонт велосипедов","доставка цветов","химчистка мебели"]
        accounts = ["one","two","three"]
        for i,(login,niche) in enumerate(zip(accounts,niches)):
            data = dict(app.jury_sample(), account=login, project="same", niche=niche,
                        phrases=niche+"\n"+niche+" цена",rsya_terms=niche,price="1500")
            store = app.projects.Project(login,"same")
            old = json.loads(self.post("/export",data))
            store.put("current","empty_ticket",["old"])
            data["price"] = "2300"
            self.assertIn("прежняя цена",self.post("/",dict(data,callouts="Всего 1 500 руб.")))
            new = json.loads(self.post("/export",data))
            self.assertIsNone(store.get("current","empty_ticket"))
            self.assertNotEqual(old["Перед запуском"]["Версия материалов"],new["Перед запуском"]["Версия материалов"])
            self.assertNotIn("1500 ₽",json.dumps(new,ensure_ascii=False))
            self.assertIn("2300 ₽",new["Сегменты по намерению · гипотезы"][0]["Предложение"])
            search,network = new["Структура кампаний"]["Кампании"]
            groups = search["Пакет Поиска для проверки"]
            for group in groups:
                for ad in group["TextAds"]:
                    self.assertIn("2300 ₽",ad["Text"])
            packet = network["Пакет РСЯ для проверки"][0]
            self.assertIn("2300 ₽",app.creative_form(packet,new))
            ads = prepare(new,niche,groups[0]["TextAds"][0]["Text"],"mock-image")
            for batch in (groups,ads):
                self.assertEqual(batch[0]["AdGroup"]["RegionIds"],[970])
                rehearse(batch,100+i,lambda service,rows:[{"Id":j+1} for j in range(len(rows))])
        for login,niche in zip(accounts,niches):
            self.assertEqual(app.projects.Project(login,"same").get("current","brief")["niche"],niche)

    def test_risks(self):
        base = dict(spend=800,cpa=100,leads=10,clicks=100,mature=1,verified=1,stable=1)
        for key,(_,tip) in RISKS.items():
            result = self.post("/check",{**base,"risk_"+key:1})
            self.assertIn(tip,result)
            self.assertNotIn("роста бюджета",result)
        self.assertIn("остановка",self.post("/check",dict(base,leads=0,approved=1,risk_site=1)))

    def test_timeout(self):
        store = app.projects.Project("one","same")
        args = dict(account="one",project="same",ticket="t",confirm="name")
        with patch.object(direct,"create_empty",side_effect=TimeoutError) as create:
            for i in range(2):
                store.put("current","empty_ticket",["t","name","date","v",[]])
                if not i:
                    with self.assertRaises(TimeoutError):
                        direct.submit(args)
                else:
                    self.assertIn("сверьте",direct.submit(args))
            create.assert_called_once()

    def test_external_failures(self):
        data = dict(app.jury_sample(),account="two",project="same")
        for fn,path,exc in [("propose","/suggest",ValueError()),("demand","/demand",TimeoutError()),
                            ("propose","/suggest",RuntimeError()),("demand","/demand",PermissionError())]:
            with patch.object(app,fn,side_effect=exc):
                self.assertIn("Запрос не выполнен",self.post(path,data))
                self.assertEqual(app.projects.Project("two","same").get("current","brief")["niche"],data["niche"])

    def test_optimization_rehearsal(self):
        from datetime import date
        from owner_history import assess
        plan = dict(start="2026-01-01",days="7",lag="2",ceiling="200",budget="1500",cost="1000",leads="10")
        result = dict(end="2026-01-07",cost="1200",leads="3")
        for login in ("one","two","three"):
            store = app.projects.Project(login,"same")
            initial = {"bid":12}
            proposal = {"bid":10}
            note = app.diagnose(1200,100,10,True,False,stable=True,verified=True,clicks=100,manual=True)
            self.assertIn("10.00 ₽",note)
            store.put("current","trial",proposal)
            store.claim("trial",proposal)
            with self.assertRaises(ValueError):
                store.claim("trial",proposal)
            store.put("demo","settings",proposal)
            self.assertIn("Предварительно",assess(plan,result,date(2026,1,9)))
            self.assertIn("откат",assess(plan,result,date(2026,1,10)))
            store.put("demo","settings",initial)
            self.assertEqual(store.get("demo","settings"),initial)
