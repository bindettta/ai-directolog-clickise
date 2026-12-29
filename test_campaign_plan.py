import unittest
from campaign_plan import assemble


class LayoutTest(unittest.TestCase):
    def plan(self, budgets):
        return assemble({"Настройки для согласования":{"Бюджет на неделю, ₽":budgets},
                         "Сегменты по намерению · гипотезы":[{"Сегмент":"Цена","Фразы":["цена"]}],
                         "Варианты объявлений":[], "РСЯ":{}, "ТЗ на креативы":[]})

    def test_channels(self):
        plan = self.plan({"Поиск":6000,"РСЯ":4000})
        self.assertEqual(len(plan["Проверить"]), 2)
        self.assertNotIn("Группы", plan["Кампании"][1])
        self.assertFalse(plan["Отправлено"])

    def test_no_budget(self):
        self.assertFalse(self.plan({"Не распределено":10})["Кампании"])
        self.assertEqual(len(self.plan({"Поиск":10,"РСЯ":0})["Кампании"]),1)

    def test_strategy(self):
        from campaign_plan import search_strategy
        data = dict(cpa="2 000", counter="1", objective="2", confirmed="да")
        self.assertIn("Максимум кликов", search_strategy(10000, data))
        self.assertIn("Максимум конверсий", search_strategy(20000, data))
        self.assertIn("Максимум кликов", search_strategy(20000, dict(data, confirmed="")))
        self.assertIn("Уточнить", search_strategy(20000, dict(data, cpa="0")))
