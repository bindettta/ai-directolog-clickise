import unittest
from unittest.mock import Mock, patch
from io import BytesIO
from urllib.parse import urlencode
import owner_creatives as studio
from app import creative_form


class CreativeFlow(unittest.TestCase):
    def test_group(self):
        packet = {"Название":"Сайты конкурентов", "Условия":["secret.test"],
                  "Задание":{"Продукт":"велосипеды", "Призыв":"заказ", "Сюжет":"Мастер в работе"}}
        result = creative_form(packet, {"Настройки для согласования":{"Регион":"Казань"},
            "Выбранное объявление":{"Заголовок":"Ремонт", "Текст":"Настройка тормозов"}})
        self.assertIn("Настройка тормозов", result)
        self.assertIn("Казань", result)
        self.assertNotIn("secret.test", result)

    @patch.object(studio, "Thread")
    def test_free_preview(self, worker):
        body = urlencode(dict(prepare="Группа",prompt="</textarea>")).encode()
        h = Mock(command="POST", headers={"Content-Length":len(body)}, rfile=BytesIO(body))
        before = studio.remaining
        studio.handle(h)
        self.assertIn(b"&lt;/textarea&gt;", h.reply.call_args.args[0])
        self.assertEqual(before, studio.remaining)
        worker.assert_not_called()

    def test_sizes(self):
        from creative_specs import SIZES, GUIDE
        from rsya_frames import PAGE
        self.assertIn(GUIDE, PAGE)
        self.assertEqual(set(SIZES), {"4:3","3:4","1:1","16:9"})
        for ratio,(w,h) in SIZES.items():
            a,b = map(int,ratio.split(":"))
            self.assertEqual(w*b,h*a)
            self.assertTrue(1080 <= min(w,h) <= max(w,h) <= 5000)
            self.assertIn(f'[{w}, {h}]', PAGE)
