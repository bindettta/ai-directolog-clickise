from unittest import TestCase
from unittest.mock import patch
from datetime import date
from decimal import Decimal
import daily_monitor as m
import periodic_report as p
import insights


class Periods(TestCase):
    @patch.dict('os.environ',REPORT_PERIODS='day,week,month')
    def test_schedule(self):
        self.assertEqual(m.scheduled(date(2024,1,1)),['day','week','month'])
        self.assertEqual(m.scheduled(date(2024,1,2)),['day'])

    @patch('audit_model.complete')
    def test_month(self,model):
        def fetch(a,b):
            n=(b-a).days+1
            return {946789:(n*10,n,Decimal(n*20))}
        text=p.build('Brand', 'month',date(2024,3,1),fetch)
        self.assertIn('29.02.2024',text)
        self.assertIn('+0.0%',text)
        self.assertIn('▰',text)
        model.assert_not_called()

    @patch('audit_model.complete',return_value='Проверить спрос')
    def test_week(self,model):
        text=p.build('Brand','week',date(2024,1,1),lambda a,b:{946789:(100,5,Decimal(50))},True)
        self.assertIn('25.12.2023',text)
        self.assertIn('Проверить спрос',text)
        for word in ('946789','Brand'):
            self.assertNotIn(word,str(model.call_args))

    def test_help(self):
        for owner in (False,True):
            page=insights.page(owner).decode()
            self.assertIn('Как подключить Telegram',page)
            self.assertIn('/start',page)
            self.assertIn('BotFather',page)

    def test_missing(self):
        with self.assertRaises(RuntimeError):
            p.build('x','month',date.today(),lambda a,b:None)
        self.assertIn('Нет данных',p.build('x','week',date.today(),lambda a,b:{}))
