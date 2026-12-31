import unittest
from draft import diagnose
from demand import report


class Decisions(unittest.TestCase):
    def test_scenarios(self):
        opts = dict(verified=True, stable=True, clicks=100)
        self.assertIn("роста", diagnose(900, 100, 10, True, False, **opts))
        self.assertIn("Сохранить", diagnose(900, 100, 10, False, False, **opts))
        self.assertIn("Сохранить", diagnose(1000, 100, 10, True, False, **opts))
        self.assertIn("10.00 ₽ вместо 12.00", diagnose(1200, 100, 10, True, False, manual=True, **opts))
        self.assertNotIn("снижение", diagnose(1200, 100, 10, True, False, **opts))
        self.assertIn("атрибуцию", diagnose(100, 100, 101, True, False, **opts))

    def test_single_lead(self):
        for spend in (50,200):
            note = diagnose(spend,100,1,True,True,stable=True,verified=True,clicks=2,manual=True)
            self.assertIn("Одна заявка",note)
            self.assertNotIn("роста",note)

    def test_conflicts(self):
        r = {"№ Кампании":"1", "Поисковый запрос":"вакансии", "Расход, ₽":"200", "Клики":"5", "Конверсии":"0"}
        self.assertIn("Кандидат", report("ремонт", [r])[0][-1])
        bad = dict(r, Клики="1", Конверсии="2")
        self.assertIn("атрибуцию", report("ремонт", [r, bad])[0][-1])
        bad["Упоминания брендов в запросах"] = "Запросы с упоминанием вашего бренда"
        self.assertIn("Сохранить", report("ремонт", [r, bad])[0][-1])
