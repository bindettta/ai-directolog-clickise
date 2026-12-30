import os
import unittest
from unittest.mock import patch
import test_xlsx_audit
import xlsx_audit


@patch.dict(os.environ, DRAFT_CHAT_URL="https://example.test/chat", DRAFT_CHAT_MODEL="demo", DRAFT_CHAT_KEY="demo")
class ModelTest(unittest.TestCase):
    def setUp(self):
        self.rows = [["Название площадки","№ Кампании","Расход, ₽","Клики","Конверсии",
                      "Тип площадки","Тип условия показа"],
                     ["private.site","987654","25","3","1","Сети","private-label"]]

    @patch("audit_model.JsonHttpClient.post")
    def test_private(self, post):
        book = test_xlsx_audit.Audit().book(self.rows)
        xlsx_audit.render("private-brand", book)
        post.assert_not_called()
        post.return_value = {"choices":[{"finish_reason":"stop","message":{"content":"<script>test</script>"}}]}
        page = xlsx_audit.render("private-brand", book, checked=True, ai=True)
        self.assertIn(b"&lt;script&gt;", page)
        payload = str(post.call_args.args[2])
        for token in ("private", "987654"):
            self.assertNotIn(token, payload)
        self.assertIn("25.00", payload)

    @patch("audit_model.JsonHttpClient.post", side_effect=RuntimeError("secret-error"))
    def test_failure(self, post):
        page = xlsx_audit.render("demo", test_xlsx_audit.Audit().book(self.rows), checked=True, ai=True)
        self.assertIn(b"CPA 25.00", page)
        self.assertNotIn(b"secret-error", page)
        self.rows.append(["site","123","1","1","0","Сети","Фраза"])
        xlsx_audit.render("demo", test_xlsx_audit.Audit().book(self.rows), checked=True, ai=True)
        post.assert_called_once()
        self.assertNotIn("audit-ai", xlsx_audit.form(False))

    @patch.dict(os.environ, AUDIT_CHAT_MODEL="strategy")
    @patch("audit_model.JsonHttpClient.post")
    def test_strategy_route(self, post):
        post.return_value = {"choices":[{"finish_reason":"stop","message":{"content":"OK"}}]}
        xlsx_audit.render("demo", test_xlsx_audit.Audit().book(self.rows), checked=True, ai=True)
        self.assertEqual(post.call_args.args[2]["model"], "strategy")

    def test_initial_e(self):
        from demand import segment
        for product, query in [("Eco RP", "эко рп"), ("Эко РП", "eco rp"), ("Eko RP", "эко рп")]:
            self.assertEqual(segment(product, query), "Свой бренд")


class AdjustmentReview(unittest.TestCase):
    def test_review(self):
        import audit_model
        for note, expected in [("Смартфоны −30 %", True), ("Увеличить бюджет на 15 процентов", True),
                               ("CR 0,7%", False), ("Проверить ставки", False)]:
            with self.subTest(note=note), patch("audit_model.complete", return_value=note):
                result = audit_model.analyze("Поиск", [], 0)
                self.assertEqual(result.startswith("Проверьте проценты"), expected)
                self.assertTrue(result.endswith(note))
