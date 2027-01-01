from datetime import date
from pathlib import Path
import tempfile
from unittest import TestCase
from owner_center import page
from owner_sales import EXAMPLE,save
from ab_round import track,review,HEADER
from ab_csv import ImportIssue


class Actions(TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.today=date(2026,12,20)
        self.f=dict(project='Бани',campaign='Поиск',closed='yes',**{k:str(v) for k,v in EXAMPLE.items()})
        self.f['handled']='40'

    def html(self):
        return page(self.root,self.today).decode()

    def test_compare(self):
        save(self.root,dict(self.f,start='2026-12-01',end='2026-12-07'))
        f=dict(self.f,start='2026-12-08',end='2026-12-14',margin='3000')
        save(self.root,f)
        self.assertIn('снизился с 6000 до -6000',self.html())
        save(self.root,dict(f,revise='yes',handled='35'))
        self.assertIn('Без обработки 5',self.html())
        self.assertNotIn('снизился',self.html())
        self.assertNotIn('Кампании в минусе<b>1',self.html())

    def test_ab(self):
        t=dict(project='Бани',name='Форма',round='2',started='2026-12-01',days=14,lag=5,startedConfirmed=True)
        with self.assertRaises(ImportIssue):
            track(dict(t,startedConfirmed=False),self.root,self.today)
        track(t,self.root,self.today)
        self.assertNotIn('Проверить завершение показов',page(self.root,date(2026,12,14)).decode())
        self.assertIn('Проверить завершение показов',page(self.root,date(2026,12,15)).decode())
        self.assertIn('Срок оценки 2026-12-20',self.html())
        p=dict(t,A=[['Целевые']],B=[['Узкие']],niche='Отдых',confirmed='B',note='Тест',save=True,
               csv=HEADER+'\nA;Целевые;500;10;5;1;900;100\nB;Узкие;600;9;6;2;1300;0')
        with self.assertRaises(ImportIssue):
            review(dict(p,ready=False),self.root)
        review(dict(p,ready=True),self.root)
        self.assertNotIn('Срок оценки',self.html())
