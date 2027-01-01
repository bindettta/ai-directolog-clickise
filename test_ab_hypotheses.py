from unittest import TestCase
from ab_hypotheses import generate
from ab_csv import ImportIssue

class Hypotheses(TestCase):
    def setUp(self):
        self.p=dict(niche='Бани',project='P',cost=5000,clicks=100,leads=10,handled=10,good=3,paid=1,
                    cpl=500,limit=9001,lag=7,verified=True,mature=True)

    def test_limit(self):
        out=generate(self.p,[])
        self.assertEqual(out['budget'],9000)
        self.assertEqual(out['ideas'][0]['kind'],'Ключевые фразы')
        self.assertEqual(generate(dict(self.p,limit=99999),[])['budget'],10000)
        for edit in [dict(mature=False),dict(verified=False),dict(handled=5),dict(limit=4999)]:
            self.assertEqual(generate(dict(self.p,**edit),[])['budget'],0)

    def test_checks(self):
        for i,k in enumerate([2,3,5]):
            out=generate(dict(self.p,leads=0,handled=0,good=0,paid=0,cost=k*500),[])
            self.assertIn(out['checks'][i],out['blocks'][0])
            self.assertEqual(out['budget'],0)
        with self.assertRaises(ImportIssue):
            generate(dict(self.p,good=20),[])

    def test_history(self):
        rows=[dict(niche='бани',project=str(i),kind='Ключевые фразы',single=True,ready=True,
                   labelA='Общие',labelB='С географией',result='B') for i in range(6)]
        self.assertEqual(generate(self.p,rows)['ideas'][0]['b'],'С географией')
        self.assertNotEqual(generate(dict(self.p,project='1'),rows)['ideas'][0]['b'],'С географией')
        self.assertNotEqual(generate(dict(self.p,niche='Окна'),rows)['ideas'][0]['b'],'С географией')
