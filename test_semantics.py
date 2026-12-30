import unittest
from app import Brief
from draft import build
from semantics import audit


class SemanticsTest(unittest.TestCase):
    def setUp(self):
        self.brief = Brief(niche="ремонт велосипедов", geography="Казань")

    def test_quality(self):
        result = build(self.brief, """ремонт велосипедов
Ремонт велосипедов
ремонт холодильников
ремонт велосипедов бесплатно
ремонт велосипедов своими руками
ремонт велосипедов цена
ремонт велосипедов на дому
[ремонт велосипедов]""", exclusions="на дому")
        qa = result["Контроль семантики"]
        self.assertEqual([qa[k] for k in ("Всего", "В плане", "Повтор", "Конфликт", "Проверить")],
                         [8, 2, 1, 1, 4])
        self.assertEqual(qa["Ошибки"], [])
        self.assertEqual(qa["Кандидаты в минус-фразы для проверки"], ["бесплатно", "своими руками"])
        self.assertEqual(result["Минус-фразы на проверку"], ["на дому"])
        self.assertEqual({q for a in result["Варианты объявлений"] for q in a["Запросы"]},
                         {"ремонт велосипедов", "ремонт велосипедов цена"})

    def test_empty(self):
        result = build(self.brief, "ремонт велосипедов", exclusions="велосипедов")
        self.assertTrue(result["Контроль семантики"]["Ошибки"])
        self.assertFalse(result["Поиск · отобранные фразы"])

    def test_independent_check(self):
        result = build(self.brief)
        result["Варианты объявлений"] = []
        self.assertTrue(audit(result["Контроль семантики"]["Разбор"], result)["Ошибки"])

    def test_operators_preserved(self):
        result = build(self.brief, 'ремонт велосипедов\n"ремонт велосипедов"')
        rows = result["Контроль семантики"]["Разбор"]
        self.assertEqual(rows[1]["Статус"], "Проверить")
        self.assertEqual(rows[1]["Фраза"], '"ремонт велосипедов"')

class CollectionTest(unittest.TestCase):
    def test_purchase_intent(self):
        from semantics import readiness
        for term, expected in [
            ("купить гидрофильтр для мангала цена", "Горячий"),
            ("как выбрать гидрофильтр для ресторана", "Тёплый"),
            ("как избавиться от запаха дыма из ресторана", "Холодный"),
            ("гидрофильтр м15", "Проверить выдачу в регионе")]:
            self.assertEqual(readiness(term), expected)

    def test_direction(self):
        from semantics import analyze
        _, rows = analyze("такси", ["такси Анапа Сочи", "такси Сочи Анапа",
                                    "Такси Анапа Сочи"], [], lambda _: "город")
        self.assertEqual([r["Статус"] for r in rows], ["Кандидат", "Проверить", "Повтор"])

    def test_overlap_review(self):
        from app import semantic_review
        data = build(Brief(niche="ремонт велосипедов", geography="Казань"),
                     "ремонт велосипедов\nремонт велосипедов цена\nремонт велосипедов срочно",
                     exclusions="!срочно")
        qa = data["Контроль семантики"]
        self.assertEqual(len(qa["Пересечения групп"]), 1)
        self.assertEqual(qa["Разбор"][-1]["Статус"], "Проверить")
        self.assertIn("!срочно", semantic_review(qa))
        self.assertIn("Пересечения групп", semantic_review(qa))
