import unittest
from demand import segment, report


class DemandTest(unittest.TestCase):
    def test_labels(self):
        self.assertEqual(segment("NOVA RP", "нова рп"), "Свой бренд")
        self.assertEqual(segment("NOVA RP", "гта рп", "Запросы с упоминанием брендов конкурентов"), "Конкуренты")
        self.assertEqual(segment("банкротство", "как оформить банкротство"), "Информационный")

    def test_channels(self):
        base = {"№ Кампании":"1", "Расход, ₽":"1,50", "Клики":"1", "Конверсии":"2"}
        search = dict(base, **{"Поисковый запрос":"", "Ключевая фраза":"не подставлять"})
        network = dict(base, **{"Название площадки":"site", "Тип площадки":"Сети", "Тип условия показа":"Фраза"})
        rows = report("тест", [search, search, network])
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0][3:7], ("", 3, 2, 4))
        self.assertIn("атрибуцию", rows[0][-1])
        self.assertEqual(rows[1][1], "РСЯ")

    def test_cost(self):
        row = {"№ Кампании":"1", "Расход, ₽":"500", "Клики":"3", "Конверсии":"0", "Поисковый запрос":"цена"}
        data = report("тест", [row, dict(row, **{"№ Кампании":"2", "Конверсии":"1"})])
        self.assertIsNone(data[0][-2])
        self.assertEqual(data[1][-2], 500)
