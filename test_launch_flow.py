import os
import json
from unittest import TestCase
from unittest.mock import Mock, patch
from tempfile import TemporaryDirectory
from datetime import date
import app
import moderation as m
from projects import Project
import test_campaign_checks
from integrations.yandex_direct.search_plan import populate


class Flow(TestCase):
    def setUp(self):
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env=patch.dict(os.environ,CLICKISE_DATA=folder.name,CLICKISE_LOGINS="one",CLICKISE_MODERATION_LOGIN="one")
        env.start()
        self.addCleanup(env.stop)
        self.store=Project("one","audit")
        self.data=dict(app.jury_sample(),project="audit",account="one",price="1500",brand="#123456",custom="Срок 3 дня",benefit="Выезд за час")
    def export(self,**params):
        return json.loads(test_campaign_checks.Rehearsal.post(self,"/export",dict(self.data,**params)))
    def test_demo_limits(self):
        page=app.render(app.Brief(),jury=True).decode()
        self.assertIn("Заполнить учебный пример",page)
        self.assertIn("Собрать ролик",page)
        self.assertNotIn('action="/moderation"',page)
        with self.assertRaises(ValueError):
            m.submit(dict(account="demo"))

    def test_geo(self):
        d=self.export(geography="г. Казань")
        self.assertIn("ожидается 43",str(d))
        self.assertNotIn("Пакет Поиска для проверки",str(d))
        self.assertNotIn("Пакет РСЯ для проверки",str(d))
        self.assertIn("Пакет Поиска для проверки",str(self.export(geography="Казань",region="43")))
    def test_brand(self):
        a=self.export()
        b=self.export(benefit="Проверка за час",brand="#decade")
        self.assertNotEqual(a["Варианты объявлений"],b["Варианты объявлений"])
        self.assertIn("Проверка за час",str(b["ТЗ на креативы"]))
        self.assertIn("#decade",str(b["ТЗ на креативы"]))
        self.assertIn("Срок 3 дня",str(b["Материалы брифа"]))
        for old in ("1500 р.","1 500 руб.","1500,00 ₽","1500 RUB"):
            page=test_campaign_checks.Rehearsal.post(self,"/",dict(self.data,price="2300",callouts=old))
            self.assertIn("прежняя цена",page)
    def test_state(self):
        d=self.export(work_seconds="15",work_note="цена")
        v=d["Контроль передачи"]["version"]
        state=lambda **kw:self.export(control_version=v,**kw)["Контроль передачи"]
        self.assertEqual(state(control="approve")["status"],"Согласовано")
        self.assertEqual(state(control="auto")["mode"],"auto")
        self.assertEqual(state(control="check",actual_spend="10000")["status"],"Стоп")
        self.assertNotEqual(state(control="approve",price="2300")["status"],"Согласовано")
        self.assertEqual(self.export()["Журнал ручной работы"]["manual"],15)
    def test_resources(self):
        d=self.export(links="Цены|Смотреть цены|https://example.test/price",callouts="Без очереди")
        groups=d["Структура кампаний"]["Кампании"][0]["Пакет Поиска для проверки"]
        api=Mock(base_url="https://example.test")
        def post(url,headers,body):
            items=next(iter(body["params"].values()))
            return {"result":{"AddResults":[{"Id":i+1} for i in range(len(items))]}}
        api.http.post.side_effect=post
        populate(api,5,groups,Mock())
        ad=api.http.post.call_args.args[2]["params"]["Ads"][0]["TextAd"]
        for key in ("Title2","DisplayUrlPath","SitelinkSetId","AdExtensionIds"):
            self.assertIn(key,ad)
    def fixture(self):
        self.store.put("current","control",dict(version="v",status="Согласовано",split={"Поиск":6000}))
        self.store.put("v","transfer_Ads_0",[3])
        m.register(self.store,"v",7,"sample",[dict(TextAds=[{}])],"transfer_Ads_")
        self.item=self.store.get("current","direct_7")
        self.row=dict(Id=7,Name="sample",State="SUSPENDED",Status="DRAFT",StartDate="2099-01-01")
        self.api=Mock(client_login="one",base_url="https://example.test")
    def inspection(self):
        self.fixture()
        self.item["groups"]=[dict(AdGroup=dict(Name="g",RegionIds=[43]),Keywords=["ремонт"],TextAds=[dict(Title="Сервис",Text="Цена",Href="https://example.org")])]
        self.store.put("current","direct_7",self.item)
        self.row["UnifiedCampaign"]={"BiddingStrategy":{"Search":{"BiddingStrategyType":"HIGHEST_POSITION"}}}
        self.reads=[dict(Campaigns=[self.row]),dict(Campaigns=[self.row]),
            dict(AdGroups=[dict(Id=1,CampaignId=7,Name="g",RegionIds=[43])]),
            dict(Keywords=[dict(Id=2,CampaignId=7,AdGroupId=1,Keyword="ремонт")]),
            dict(Ads=[dict(Id=3,CampaignId=7,AdGroupId=1,Status="DRAFT",TextAd=dict(Title="Сервис",Text="Цена",Href="https://example.org"))])]
        self.api.http.post.side_effect=[{"result":r} for r in self.reads]
        m.execute(self.store,self.api,self.item,"inspect")
        return self.store.get("current","inspection_7")[0]

    def test_moderation(self):
        token=self.inspection()
        self.api.http.post.side_effect=[{"result":r} for r in self.reads+[dict(ModerateResults=[dict(Id=3)]),dict(Campaigns=[self.row])]]
        self.assertIn("принял",m.execute(self.store,self.api,self.item,"moderate",token))
        self.assertIn("moderation_seconds",self.store.get("current","worklog"))
        with self.assertRaises(ValueError):self.store.reserve("moderation-7")

    def test_live_changes(self):
        token=self.inspection()
        for change in ("budget","text"):
            if change=="budget":
                self.row["DailyBudget"]={"Amount":999}
            else:
                self.row.pop("DailyBudget")
                self.reads[-1]["Ads"][0]["TextAd"]["Text"]="Подмена"
            self.api.http.post.side_effect=[{"result":r} for r in self.reads]
            with self.assertRaises(ValueError):m.execute(self.store,self.api,self.item,"moderate",token)
        self.assertTrue(all(c.args[2]["method"]=="get" for c in self.api.http.post.call_args_list))

    def test_stale(self):
        v=self.export()["Контроль передачи"]["version"]
        self.export(price="2300",budget="12000")
        with self.assertRaisesRegex(AssertionError,"409"):
            self.export(control_version=v,control="approve")
        self.assertEqual(self.store.get("current","brief")["price"],"2300")
        self.assertEqual(self.store.get("current","control")["limit"],12000)

    def test_inline_spend(self):
        v=self.export()["Контроль передачи"]["version"]
        for raw in ("10000","10500","abc"):
            state=self.export(control_version=v,control="approve",actual_spend=raw)["Контроль передачи"]
            self.assertNotEqual(state["status"],"Согласовано")

    def test_repeat_price(self):
        self.export()
        self.export(price="2300")
        page=test_campaign_checks.Rehearsal.post(self,"/",dict(self.data,price="2300",callouts="Всего 1 500 р."))
        self.assertIn("прежняя цена",page)

    def test_manual_region(self):
        geo=dict(geography="Тестовый город",region="24")
        v=self.export(**geo,geo_checked="yes")["Контроль передачи"]["version"]
        self.assertEqual(self.export(**geo,control="approve",control_version=v)["Контроль передачи"]["status"],"Согласовано")
        self.assertNotIn("Пакет Поиска для проверки",str(self.export(geography="Другой",region="abc",geo_checked="yes")))

    def test_image_binding(self):
        import network_transfer as n
        v=self.export()["Контроль передачи"]["version"]
        d=self.export(control="approve",control_version=v)
        ad=d["Варианты объявлений"][0]
        def make(image,title=ad["Заголовок"]):
            return n.reviewed_package(self.store,d,n.prepare(d,title,ad["Текст"],image),"test",7)
        self.store.put("current","approved_rsya_7",make("first"))
        with self.assertRaises(ValueError):self.store.claim("approved_rsya_7",make("second"))
        with self.assertRaises(ValueError):make("first","Другой")
        self.store.claim("approved_rsya_7",make("first"))
    def test_reject(self):
        self.fixture()
        self.api.http.post.return_value={"result":{"Campaigns":[dict(self.row,State="ON")]}}
        with self.assertRaises(ValueError):m.execute(self.store,self.api,self.item,"moderate")
        self.assertEqual(self.api.http.post.call_count,1)
        self.api.client_login="other"
        with self.assertRaises(ValueError):m.execute(self.store,self.api,self.item,"stop")
    @patch("performance.campaign_stats")
    def test_guard(self,stats):
        self.fixture()
        m.submit(dict(account="one",project="audit",campaign_id="7",confirm="sample",version="v",operation="arm",cap="900"))
        self.export(price="2500")
        stats.return_value={7:(200,12,920)}
        self.api.http.post.side_effect=[{"result":r} for r in [dict(Campaigns=[dict(self.row,State="ON")]),dict(SuspendResults=[dict(Id=7)]),dict(Campaigns=[self.row])]]
        self.assertIn("подтверждена",m.guard(self.store,self.api,self.item,"test",date.today()))
        self.assertIn("не разрешён",m.guard(self.store,self.api,self.item,"test",date.today()))
