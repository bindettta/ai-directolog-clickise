from email.message import Message
from unittest import TestCase
from unittest.mock import patch
import os
import xlsx_audit as audit
import test_xlsx_audit


def reply(text):
    return {"choices": [{"finish_reason": "stop", "message": {"content": text}}]}


@patch.dict(os.environ, DRAFT_CHAT_URL="https://example.test/chat", AUDIT_CHAT_MODEL="gpt-6.3-astra", DRAFT_CHAT_KEY="demo")
class Review(TestCase):
    def upload(self, review=True, ai=True):
        headers = Message()
        headers["Content-Type"] = "multipart/form-data; boundary=example"
        fields = dict(product="private", checked="yes", ticket="10000", margin="40",
                      sale="10", cpl="500", cpql="900", crm="987654 2 1", events="private")
        if review:
            fields["review"] = "yes"
        body = b"".join(f'--example\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k,v in fields.items())
        data = test_xlsx_audit.Audit().book([["Название площадки","№ Кампании","Расход, ₽","Клики","Конверсии",
                      "Тип площадки","Тип условия показа"],["private.site","987654","850","30","3","Сети","private"]])
        status, page = audit.upload(headers, body + b'--example\r\nContent-Disposition: form-data; name="report"; filename="export.xlsx"\r\n\r\n' + data + b'\r\n--example--\r\n', ai=ai)
        self.assertEqual(status, 200, page)
        return page.decode()

    @patch("audit_model.JsonHttpClient.post")
    def test_review(self, post):
        post.side_effect = [reply("Повысить бюджет"), reply("<риск>")]
        page = self.upload()
        for text in ("&lt;риск&gt;", "425.00 ₽", "выше предела", "400.00 ₽", "Не увеличивайте"):
            self.assertIn(text, page)
        self.assertEqual([c.args[2]["model"] for c in post.call_args_list], ["gpt-6.3-astra", "claude-opus-5.6"])
        for value in ("private", "987654", "10000"):
            self.assertNotIn(value, str(post.call_args_list))

    @patch("audit_model.JsonHttpClient.post")
    def test_failure(self, post):
        post.side_effect = [reply("Отключить"), RuntimeError()]
        page = self.upload()
        self.assertIn("Отключить", page)
        self.assertIn("не завершена", page)
        self.assertEqual(post.call_count, 2)

    @patch("audit_model.JsonHttpClient.post")
    def test_consent(self, post):
        self.upload(ai=False)
        post.assert_not_called()
        post.return_value = reply("Отключить")
        self.upload(review=False)
        post.assert_called_once()
        post.return_value = reply("Сверить цели")
        self.assertIn("пропущена", self.upload())
        self.assertEqual(post.call_count, 2)

    def test_cap(self):
        for margin, expected in [(b"0", "0.00"), (b"40", "200")]:
            limits, _ = audit.economics(dict(ticket=b"10000", margin=margin, sale=b"10", cpl=b"200"))
            page = audit.lead_report([{"Расход, ₽":"210","Клики":"2"}], limits, [1])
            self.assertIn("предел " + expected + " ₽", page)
            self.assertIn("выше предела", page)
        for fields in [dict(ticket=b"10"), dict(ticket=b"10", margin=b"101", sale=b"1")]:
            with self.assertRaises(audit.InputError):
                audit.economics(fields)
