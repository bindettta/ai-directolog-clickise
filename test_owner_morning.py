import json
from unittest import TestCase
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
from datetime import date
from owner_morning import brief
from owner_sales import EXAMPLE,save

class Morning(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.day=date(2026,12,30)

    def test_preview(self):
        self.assertIn('Нет отчётов',brief(self.root,self.day))
        self.assertFalse(list(self.root.iterdir()))
        for i in range(40):
            save(self.root,dict({k:str(v) for k,v in EXAMPLE.items()},project='P',campaign=str(i),start='2026-01-01',end='2026-01-31'))
        text=brief(self.root,self.day)
        self.assertIn('без обработки 200',text)
        self.assertIn('6000 ₽',text)
        self.assertIn('Ещё',text)
        self.assertLess(len(text.encode('utf-16-le')),8192)

    def test_html(self):
        from owner_morning import preview
        html=preview(self.root,self.day).decode()
        self.assertIn('Предпросмотр',html)
        self.assertFalse(list(self.root.iterdir()))

