import unittest
from ad_fields import count, decorate, extensions, shorten, valid
from review import fits


class FieldTests(unittest.TestCase):
    def ext(self, **kw):
        return extensions(dict(website="https://example.org", niche="Доставка цветов",
                               geography="Казань", **kw))

    def test_text(self):
        body = "а " * 40 + "б"
        self.assertEqual(count(body + "!."), (81, 2))
        self.assertTrue(fits("Пример", body + "." * 15))
        self.assertFalse(fits("Пример", body + "." * 16))
        self.assertFalse(fits("Пример", body + "в"))

    def test_heading(self):
        self.assertTrue(valid("а " * 14 + "бб!", 30, 22))
        self.assertFalse(valid("а " * 14 + "ббб!", 30, 22))
        self.assertFalse(valid("а"*23, 30, 22))
        ad = decorate({"Заголовок":"Цветы", "Текст":"Подберите букет."}, "Казань")
        self.assertEqual(ad["Счётчики"]["Заголовок"], "5/56")

    def test_links(self):
        rows = [f"Раздел {n}|Описание|https://example.org/{n}" for n in range(10)]
        self.assertEqual(len(self.ext(links="\n".join(rows))["Быстрые ссылки"]), 8)
        for key in ["а"*31, "Акция!", "Куда?", "[Тест]", "🔥"]:
            self.assertFalse(self.ext(links=key+"|a|https://example.org")["Быстрые ссылки"])

    def test_urls(self):
        self.assertFalse(self.ext(links="Тест|Описание|javascript:alert(1)")["Быстрые ссылки"])
        self.assertTrue(all(not link["URL"] for link in self.ext()["Быстрые ссылки"]))

    def test_callouts(self):
        out = self.ext(callouts="\n".join(str(i)*25 for i in range(7)))
        self.assertEqual(out["Компьютеры"], "125/132")
        self.assertEqual(out["Мобильные"], "75/76")

    def test_qualifier(self):
        self.assertIsNone(shorten("Закажите букет. Только при заказе от 3000 рублей."))
