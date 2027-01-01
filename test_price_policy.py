import unittest
import test_launch_flow
import app
from price_policy import decision, settings


class Pricing(unittest.TestCase):
    def test_decisions(self):
        def choose(text,**data):
            return decision("Общий спрос",[text],settings(dict(price_mode="smart",**data)))[0]
        self.assertEqual(choose("отзывы",price_goal="filter"),"hide")
        self.assertEqual(choose("срочно"),"hide")
        self.assertEqual(choose("недорого",price_market="lower"),"show")
        self.assertEqual(choose("ремонт",price_history="show",price_type="variable"),"hide")
        self.assertEqual(choose("ремонт",price_goal="filter"),"show")

    def test_export(self):
        f=test_launch_flow.Flow()
        f.setUp()
        self.addCleanup(f.doCleanups)
        def ads(mode):
            d=f.export(price_mode=mode,phrases="ремонт велосипедов\nремонт велосипедов цена\nзаказать ремонт велосипедов")
            groups=d["Структура кампаний"]["Кампании"][0]["Пакет Поиска для проверки"]
            if mode=="smart":
                self.assertIn("Покупатель прямо",app.preview(d))
                self.assertFalse(any("Цена" in t for t in d["ТЗ на креативы"]))
            return {g["AdGroup"]["Name"]:[("1500 ₽" in ad["Text"]) for ad in g["TextAds"]] for g in groups}
        self.assertEqual(ads("smart"),{"Стоимость":[True,True],"Общий спрос":[False,False],"Заказ":[True,False]})
        self.assertTrue(all(all(a) for a in ads("all").values()))
        self.assertFalse(any(any(a) for a in ads("off").values()))
        self.assertIn('name="price_mode"',app.render(app.Brief()).decode())
