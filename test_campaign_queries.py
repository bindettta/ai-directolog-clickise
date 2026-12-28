import unittest
from app import Brief
from draft import build


class CampaignQueries(unittest.TestCase):
    def statuses(self, product, terms):
        result = build(Brief(niche=product, geography="Россия"), "\n".join(terms))
        quality = result["Контроль семантики"]
        self.assertFalse(quality["Ошибки"])
        return quality["Разбор"]

    def test_game(self):
        rows = self.statuses("NOVA RP", ["нова рп", "nova roleplay", "другой rp", "скачать нова рп"])
        self.assertEqual([r["Статус"] for r in rows], ["В плане"] * 2 + ["Проверить"] * 2)
        self.assertFalse(rows[-1]["Кандидат в минус-фразы"])

    def test_legal(self):
        rows = self.statuses("банкротство физических лиц", [
            "юрист по банкротству", "налоги физических лиц", "скачать образец банкротства"])
        self.assertEqual([r["Статус"] for r in rows], ["В плане", "Проверить", "Проверить"])
        self.assertEqual(rows[-1]["Кандидат в минус-фразы"], "скачать")
