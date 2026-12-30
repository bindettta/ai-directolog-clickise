import json
from datetime import date
from decimal import Decimal
from unittest import TestCase
from unittest.mock import patch
import owner_insights as oi
import insights


class OwnerTest(TestCase):
    def test_calendar(self):
        periods = oi.periods("month", date(2024, 3, 5))
        self.assertEqual(periods[0], (date(2024, 2, 1), date(2024, 2, 29)))
        self.assertEqual(periods[1][1], date(2024, 1, 31))

    @patch('performance.site_totals', side_effect=RuntimeError())
    @patch('performance.campaign_stats', side_effect=[{1:(30,5,Decimal('50')),2:(50,0,Decimal('10'))},{}])
    def test_stats(self, direct, site):
        row, = oi.stats('test','token','week')
        self.assertEqual(row['cpc'],'12.00')
        self.assertEqual(row['site'],'Метрика недоступна')

    @patch('audit_model.complete')
    def test_evidence(self, model):
        data = dict(product='ремонт',brief='окна',rows=['2 · долго'],secret='hidden')
        item = dict(theme='срок', ids=[1], reason='ждать', search='поиск', network='рся', visual='фото', verify='даты')
        model.return_value = json.dumps([item])
        self.assertIn('№1 · 2 · долго',oi.reviews(data)[0][-1])
        self.assertNotIn('secret',model.call_args.args[1])
        model.return_value = json.dumps([dict(item,ids=[2])])
        with self.assertRaises(ValueError):
            oi.reviews(data)
        with self.assertRaises(ValueError):
            oi.reviews(dict(data, rows=['+7 999 111 22 33']))
        self.assertEqual(model.call_count,2)

    def test_private(self):
        self.assertNotIn(b'fetchStats',insights.page())
        self.assertIn(b'fetchStats',insights.page(owner=True))

    @patch('audit_model.complete', return_value='План')
    def test_plan(self, model):
        data = dict(period='month', target=100, rows=[[[200,10,None,None],None],
                    [[150,20,19,2],[110,15,12,1]]], name='private')
        self.assertEqual(oi.plan(data), 'План')
        payload = model.call_args.args[1]
        self.assertNotIn('private', str(payload))
        self.assertIsNone(payload['кампании']['К1']['текущий']['визиты'])
        self.assertEqual(payload['кампании']['К2']['предыдущий']['достижения'], 1)
        for rows in ([], data['rows']*11, [[['secret',1,2,3],None]], [[[1,2,-1,0],None]]):
            with self.assertRaises(ValueError):
                oi.plan(dict(data, rows=rows))
        model.assert_called_once()

    @patch('audit_model.complete', return_value='План')
    def test_site_plan(self, model):
        values = [120,100,10,2,45,5,3]
        data = dict(mode='site',period='week',rows=[values,values],counter='private')
        self.assertEqual(oi.plan(data),'План')
        self.assertNotIn('private',str(model.call_args.args[1]))
        for bad in ([0]*7, ['private']*7, values[:5]):
            with self.assertRaises(ValueError):
                oi.plan(dict(data, rows=[bad,values]))
        model.assert_called_once()
