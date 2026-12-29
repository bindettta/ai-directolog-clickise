import unittest
from responsive_review import check


class ReviewPairs(unittest.TestCase):
    def test_limitations(self):
        titles = [f"Дом {n}" for n in range(7)]
        texts = ["Вход отдельно", "Уточните даты. Вход отдельно", "Выберите дату"]
        result = check("Дом", ["дом посуточно"], ["посуточно"], titles, texts, ["вход отдельно"])
        self.assertEqual(result["pairs"], 21)
        self.assertEqual(len(result["errors"]), 7)
        self.assertEqual(result["rows"][0]["Статус"], "Конфликт")
