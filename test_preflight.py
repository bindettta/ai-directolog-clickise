import unittest
from unittest.mock import patch
from preflight import download, inspect_site


class LandingTests(unittest.TestCase):
    @patch("preflight.download", return_value="""
    <title>Скидка</title><script>Скидка</script><h1>Цветы</h1>
    <p>Казань 1500 ₽</p><form></form><a href="/price">Цены</a>
    <a href="https://other.example/">Внешняя</a>""")
    def test_extract(self, fetch):
        report = inspect_site(dict(website="https://example.org/", niche="Цветы",
                              geography="Казань", benefit="Скидка"), "v")
        self.assertEqual(len(report["Замечания"]), 1)
        self.assertFalse(report["Совпадения"]["Преимущество"])
        self.assertEqual(report["Цены для сверки"], ["1500 ₽"])
        self.assertEqual(report["Разделы для быстрых ссылок"], {"https://example.org/price": "Цены"})

    @patch("socket.gethostbyname", return_value="127.0.0.1")
    def test_restricted(self, dns):
        for url in ["https://example.org", "https://example.org/?token=test", "http://example.org"]:
            with self.assertRaises(ValueError):
                download(url)
