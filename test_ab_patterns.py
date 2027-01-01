from unittest import TestCase
from pathlib import Path
from tempfile import TemporaryDirectory
from ab_patterns import summaries,FACTORS
from ab_csv import ImportIssue
from ab_round import review,HEADER

class Patterns(TestCase):
    def setUp(self):
        d=TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root=Path(d.name)
        self.p=dict(A=[['A']],B=[['B']],name='test',kind='Объявление',labelA='Цена',labelB='Срок',
                    niche='Бани',project='p1',single=True,round='1',note='test',ready=True,confirmed='B',save=True,
                    csv=HEADER+'\nA;A;100;5;3;1;200;0\nB;B;100;6;4;2;500;0')

    def test_types(self):
        for i,k in enumerate(FACTORS[1:]):
            rows=review(dict(self.p,kind=k,round=str(i)),self.root)
        self.assertEqual(len(summaries(rows)),4)
        self.assertTrue(all(r['wins1']==1 for r in summaries(rows)))

    def test_reverse(self):
        for i in range(5):
            review(dict(self.p,round=str(i),project='p'+str(i%2)),self.root)
        rows=review(dict(self.p,round='6',labelA='Срок',labelB='Цена'),self.root)
        rows=review(dict(self.p,round='7',ready=False),self.root)
        rows=review(dict(self.p,round='8',niche='Отели'),self.root)
        stats=summaries(rows)
        self.assertEqual(len(stats),2)
        r=next(r for r in stats if r['niche']=='бани')
        self.assertEqual((r['wins1'],r['wins2'],r['unknown']),(5,1,1))
        self.assertIn('Срок',r['advice'])

    def test_validation(self):
        for edit in [dict(single=False),dict(labelB=' Цена '),dict(niche=''),dict(kind='x'),dict(A=[['Целевые']])]:
            with self.assertRaises(ImportIssue):
                review(dict(self.p,**edit),self.root)
        self.assertEqual(summaries([{'name':'legacy'}]),[])
