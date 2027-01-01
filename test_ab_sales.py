from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from owner_sales import EXAMPLE,save
from ab_csv import ImportIssue
from ab_sales import reports,from_report

class SalesLink(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.form=dict({k:str(v) for k,v in EXAMPLE.items()},project='P',campaign='А',niche='Бани',
                       start='2025-01-01',end='2025-01-31',channel='Поиск',closed='yes',handled='40',clicks='100')
        self.p=dict(report=1,project='P',niche='бани',limit=5000,cpl=500,lag=5,verified=True)

    def test_latest(self):
        self.assertEqual(reports(self.root),[])
        save(self.root,self.form)
        save(self.root,dict(self.form,campaign='Б',channel='РСЯ'))
        self.assertEqual(len(reports(self.root)),1)
        p=from_report(self.root,dict(self.p,clicks=0,handled=0),[])
        self.assertEqual(p['budget'],5000)
        self.assertIn('6000 ₽',p['why'])
        save(self.root,dict(self.form,revise='yes',closed=''))
        with self.assertRaises(ImportIssue):
            from_report(self.root,self.p,[])
        self.assertEqual(from_report(self.root,dict(self.p,report=3,mature=True),[])['budget'],0)

    def test_old(self):
        save(self.root,dict(self.form,clicks=''))
        self.assertNotIn('clicks',reports(self.root)[0]['metrics'])
        self.assertEqual(from_report(self.root,dict(self.p,clicks=99),[])['budget'],5000)
        with self.assertRaises(ImportIssue):
            from_report(self.root,dict(self.p,project='Other'),[])
