import sqlite3
import tempfile
from pathlib import Path
from unittest import TestCase
from ab_round import evaluate,review,HEADER

class Rounds(TestCase):
    def setUp(self):
        self.p=dict(A=[['Целевые']],B=[['Узкие']],ready=True,confirmed='B',name='Test',round='1',note='CRM',save=True,
                    csv=HEADER+'\nA;Целевые;500;10;5;1;900;100\nB;Узкие;600;9;6;2;1300;0')

    def test_profit(self):
        self.assertEqual(evaluate(self.p)['profit'],dict(A=300,B=700))
        self.assertEqual(evaluate(self.p)['result'],'B')

    def test_hold(self):
        for change in [dict(ready=False),dict(confirmed='A'),dict(csv=self.p['csv'].replace('1300','900')),
                       dict(csv=self.p['csv'].replace('500','950').replace('600','1500'))]:
            self.assertEqual(evaluate(dict(self.p,**change))['result'],'Нет вывода')

    def test_bad_rows(self):
        s=self.p['csv']
        for bad in [s.splitlines()[0],s+'\n'+s.splitlines()[1],s.replace('9;6','2;6'),s.replace('900','20'),s.replace('Узкие','Целевые')]:
            with self.assertRaises(ValueError):
                evaluate(dict(self.p,csv=bad))

    def test_journal(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            review(dict(self.p,save=False),root)
            self.assertEqual(review(None,root),[])
            review(self.p,root)
            with self.assertRaises(sqlite3.IntegrityError):
                review(self.p,root)
            self.assertEqual(review(None,root)[0]['result'],'B')

    def test_import(self):
        from ab_import import HEADER as fields
        from unittest.mock import patch
        rows=[f'{i};1;Целевые;10;1;1;1;{20+i%2};0' for i in range(100)]
        rows += [f'b{i};2;Узкие;10;1;1;1;{80+i%2};0' for i in range(100)]
        p=dict(self.p,save=False,ids=['1','2'],start='2025-01-01',end='2025-01-30',sync=True,crm='\n'.join([fields]+rows))
        with patch('ab_import.direct',return_value={'1':1000,'2':1000}):
            self.assertEqual(review(p.copy(),None)['result'],'B')
            with self.assertRaises(ValueError):
                review(dict(p,crm=p['crm']+'\n'+rows[0]),None)
        with patch('ab_import.direct',return_value={}):
            with self.assertRaises(ValueError):
                review(p.copy(),None)
        self.assertEqual(review(dict(p,sync=False,crm='\n'.join([fields,rows[0],rows[-1]])),None)['result'],'Нет вывода')

    def split_data(self):
        from ab_csv import AUDIENCE,OUTCOMES
        return dict(self.p,ids=['1','2'],start='2025-01-01',end='2025-01-30',sync=False,
                    crm=AUDIENCE+'\nunique_a;1;Целевые;10,10\nunique_b;2;Узкие;20.01',
                    outcomes=OUTCOMES+'\nunique_b;0;0;0;0;0\nunique_a;1;1;1;100,50;5.25')

    def test_split(self):
        with tempfile.TemporaryDirectory() as d:
            row=review(self.split_data(),Path(d))[0]
            self.assertEqual(row['profit'],{'A':85.15,'B':-20.01})
            self.assertNotIn('unique_a',str(row))
            self.assertEqual(row['result'],'Нет вывода')

    def test_unmatched(self):
        from ab_csv import ImportIssue
        p=self.split_data()
        for bad in (p['outcomes'].splitlines()[0],p['outcomes']+'\nunique_a;0;0;0;0;0',
                    p['outcomes']+'\nunknown;0;0;0;0;0',p['outcomes'].replace('5.25','5.255')):
            with self.assertRaises(ImportIssue):
                review(dict(p,outcomes=bad),None)
