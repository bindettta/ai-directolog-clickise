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
