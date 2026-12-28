import unittest
from app import Brief
from draft import build
from review import fits, prompt, review_model


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.brief = Brief(niche="Химчистка диванов", geography="Казань")
        self.data = vars(self.brief)
        self.answer = dict.fromkeys("visual needs motives fears objections offers reasons".split(),
                                    ["Уточнить условия", "Сравнить варианты"])
        self.answer.update(audience=["Семьи с детьми", "семьи с детьми!"],
                           phrases=["химчистка диванов цена"] * 2,
                           titles=["Химчистка диванов", "Химчистка диванов — условия"],
                           texts=["Уточните стоимость", "Обсудите сроки"])

    def test_regulation(self):
        self.assertIn("40. Нужна единая таблица", prompt())
        self.assertIn("Полномочия и спорные решения", prompt())

    def test_local(self):
        result = build(self.brief, benefit="Скидка 90%")
        ads = result["Варианты объявлений"]
        self.assertEqual(len(ads), 6)
        self.assertNotIn("90%", str(ads))
        self.assertTrue(all(fits(a["Заголовок"], a["Текст"]) for a in ads))

    def test_filter(self):
        result = build(self.brief, "химчистка бесплатно\nХимчистка\nхимчистка!\nдоставка цветов",
                       exclusions="бесплатно")
        ads = result["Варианты объявлений"]
        self.assertEqual(len(ads), 2)
        self.assertEqual(ads[0]["Запросы"], ["Химчистка"])

    def test_bounds(self):
        self.assertTrue(fits("а"*22, "б"*23))
        self.assertFalse(fits("а"*23, "б"))
        self.assertFalse(fits("а", "б"*24))
        self.assertFalse(fits("а", "б " * 41))
        self.assertFalse(fits("а", "б" + "!"*16))

    def test_fallback(self):
        self.brief.geography = "город " * 20
        self.assertEqual(len(build(self.brief)["Варианты объявлений"]), 6)
        self.brief.niche = "химчистка " * 8
        self.assertFalse(build(self.brief)["Варианты объявлений"])

    def test_merge(self):
        groups = review_model(self.answer, self.data)["Гипотезы модели"]
        self.assertEqual(len(groups), 1)
        self.assertEqual(len(groups[0]["Варианты"]), 2)

    def test_bad_claims(self):
        self.answer["titles"] = ["Химчистка от 500 ₽", "Химчистка диванов бесплатно"]
        self.assertFalse(review_model(self.answer, self.data)["Гипотезы модели"])

    def test_alignment(self):
        self.answer["texts"].pop()
        with self.assertRaises(ValueError):
            review_model(self.answer, self.data)

    def test_duplicates(self):
        self.answer["titles"] = ["Химчистка диванов", "ХИМЧИСТКА диванов!"]
        self.answer["texts"] = ["Уточните цену", "уточните цену!"]
        groups = review_model(self.answer, self.data)["Гипотезы модели"]
        self.assertEqual(len(groups[0]["Варианты"]), 1)

    def test_visit(self):
        self.answer["texts"] = ["Приедем и оценим диван по фото", "Отправьте фото для расчёта"]
        report = review_model(self.answer, self.data)
        self.assertIn("Отделите", str(report["Самопроверка"]))
        self.assertIn("Недостаточно", str(report["Самопроверка"]))
        self.assertEqual(len(report["Гипотезы модели"][0]["Варианты"]), 1)

    def test_same_title_different_text(self):
        self.answer["titles"] = ["Химчистка диванов"] * 2
        report = review_model(self.answer, self.data)
        self.assertIn("повтор", str(report["Самопроверка"]))

    def test_long_text_has_explicit_fallback(self):
        self.answer["audience"] = ["Стоимость", "Заказ"]
        self.answer["texts"] = ["слово " * 20] * 2
        report = review_model(self.answer, self.data)
        self.assertIn("шаблоном", str(report["Самопроверка"]))
        self.assertEqual(len(report["Гипотезы модели"]), 2)

    def test_brief_based_query(self):
        self.data["benefit"] = "Расчёт по фото"
        self.answer["audience"] = ["Стоимость", "Стоимость"]
        self.answer["titles"] = ["Расчёт по фото", "Уточнить стоимость"]
        self.answer["phrases"] = ["расчёт по фото", "чужая услуга"]
        result = review_model(self.answer, self.data)
        ads = result["Гипотезы модели"][0]["Варианты"]
        self.assertEqual(len(ads), 1)
        self.assertIn(self.data["niche"], ads[0]["Заголовок"])
