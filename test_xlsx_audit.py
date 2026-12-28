from io import BytesIO
from unittest import TestCase
from zipfile import ZipFile
from email.message import Message
import xlsx_audit


class Audit(TestCase):
    def upload(self, data):
        headers = Message()
        headers["Content-Type"] = "multipart/form-data; boundary=example"
        return xlsx_audit.upload(headers, (
            b'--example\r\nContent-Disposition: form-data; name="product"\r\n\r\nNOVA RP\r\n'
            b'--example\r\nContent-Disposition: form-data; name="report"; filename="export.xlsx"\r\n\r\n'
            + data + b'\r\n--example--\r\n'))

    def book(self, rows):
        buf = BytesIO()
        with ZipFile(buf, "w") as z:
            xml = "<worksheet>"
            for i, row in enumerate(rows, 1):
                xml += "<row>" + "".join(f'<c r="{k}{i}"><v>{v}</v></c>'
                                         for k, v in zip("ABCDEFG", row)) + "</row>"
            z.writestr("xl/worksheets/sheet1.xml", xml + "</worksheet>")
        return buf.getvalue()

    def test_search(self):
        rows = [["Поисковый запрос","№ Кампании","Расход, ₽","Клики","Конверсии"],
                ["Итого","","15","3","1"], ["&lt;script&gt;","12","15","3","1"]]
        status, page = self.upload(self.book(rows))
        self.assertEqual(status, 200)
        self.assertIn("CPA 15.00 ₽", page.decode())
        self.assertIn(b"&lt;script&gt;", page)

    def test_network(self):
        rows = [["Название площадки","№ Кампании","Расход, ₽","Клики","Конверсии",
                 "Тип площадки","Тип условия показа"],["site","4","5","1","0","Сети","Фраза"]]
        self.assertIn("РСЯ", self.upload(self.book(rows))[1].decode())
        rows[1][2] = "-1"
        self.assertEqual(self.upload(self.book(rows))[0], 400)

    def test_invalid(self):
        for data in (b"bad", self.book([["other"]])):
            self.assertEqual(self.upload(data)[0], 400)

    def test_priorities_by_campaign(self):
        rows = [["Поисковый запрос","№ Кампании","Расход, ₽","Клики","Конверсии"],
                ["NOVA RP","1","30","3","0"], ["nova rp","1","20","1","2"],
                ["&lt;b&gt;","1","50","3","0"], ["","2","25","1","0"]]
        status, page = self.upload(self.book(rows))
        self.assertEqual(status, 200)
        first, second = page.decode().split('id="priorities-2"')
        self.assertIn("50.0%", first)
        self.assertIn("кликов — 1", first)
        self.assertIn("&lt;b&gt;", first)
        self.assertIn("Нет конверсий", second)
        self.assertIn("без названия запроса", second)
        self.assertNotIn("50.0%", second)

    def test_network_priority(self):
        rows = [["Название площадки","№ Кампании","Расход, ₽","Клики","Конверсии",
                 "Тип площадки","Тип условия показа"],["site","4","5","1","0","Сети","Фраза"],
                ["site","4","5","1","1","Сети","Аудитория"]]
        page = self.upload(self.book(rows))[1].decode()
        self.assertNotIn("Проверить расход без конверсий", page)
        self.assertIn("«Аудитория»", page)
