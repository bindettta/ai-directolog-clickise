from unittest import TestCase
from tempfile import TemporaryDirectory
from pathlib import Path
from owner_sales import EXAMPLE,save,page
from sales_budget import plan

class Budget(TestCase):
    def setUp(self):
        self.a=dict(EXAMPLE,handled=40,margin=3000)
        self.b=dict(EXAMPLE,handled=40)
        self.p={'A':(self.a,True),'B':(self.b,True)}

    def test_caps(self):
        for floor,room,amount in [(0,5000,1200),(11500,900,500),(0,100,100)]:
            text=plan(self.p,self.p,floor,room)
            self.assertIn(f'перенос {amount} ₽',text)
            self.assertIn('24000 ₽',text)

    def test_hold(self):
        for p in [{},dict(self.p,A=(self.a,False)),dict(self.p,B=(EXAMPLE,True)),
                  dict(self.p,B=(dict(self.b,paid=1),True)),dict(self.p,B=(dict(self.b,refund=4000),True))]:
            self.assertNotIn('Пробный перенос',plan(self.p,p,0,500))
        for args in [(),(12000,500),(0,0)]:
            self.assertNotIn('Пробный перенос',plan(self.p,self.p,*args))

    def test_history(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            for start,end in [('2025-01-01','2025-01-07'),('2025-01-08','2025-01-14')]:
                for name,(v,_) in self.p.items():
                    f=dict({k:str(x) for k,x in v.items()},project='P',campaign=name,start=start,end=end,closed='yes')
                    save(root,f)
            args=dict(project='P',start=start,end=end,action='budget',source='A',target='B',floor='11000',room='500')
            self.assertIn('перенос 500 ₽',page(args,root).decode())
            self.assertIn('Пара кампаний изменилась',page(dict(args,target='C'),root).decode())
            save(root,dict(f,revise='yes',closed=''))
            self.assertNotIn('перенос 500 ₽',page(args,root).decode())

    def test_decision_loop(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            def period(start,end,delta=0):
                for name,(v,_) in self.p.items():
                    f=dict({k:str(x) for k,x in v.items()},project='P',campaign=name,start=start,end=end,closed='yes')
                    if delta:
                        f['margin']=str(v['margin']+(-1000 if name=='A' else 1000))
                    f['spent']=str(v['spent']+(-delta if name=='A' else delta))
                    save(root,f)
                return dict(project='P',start=start,end=end,action='budget',source='A',target='B',floor='0',room='500')
            period('2025-01-01','2025-01-07')
            args=period('2025-01-08','2025-01-14')
            self.assertIn('не подтверждено',page(args,root).decode())
            self.assertNotIn('№2',page(args,root).decode())
            decision=dict(args,action='decision',id='1',state='applied')
            self.assertIn('Ждём',page(decision,root).decode())
            self.assertIn('не изменён',page(dict(decision,state='skipped'),root).decode())
            args=period('2025-01-15','2025-01-21',500)
            self.assertIn('изменение +0',page(args,root).decode())
            self.assertNotIn('Пробный перенос',page(args,root).decode())
            self.assertIn('не улучшил',page(args,root).decode())
            def revise(start,end,amount,margin):
                save(root,dict({k:str(x) for k,x in self.b.items()},project='P',campaign='B',
                               start=start,end=end,spent=str(amount),margin=str(margin),closed='yes',revise='yes'))
            revise(args['start'],args['end'],12501,17000)
            self.assertIn('отличаются от плана',page(args,root).decode())
            revise(args['start'],args['end'],12500,17000)
            text=page(args,root).decode()
            self.assertIn('изменение +1000',text)
            self.assertIn('Пробный перенос',text)
            revise('2025-01-08','2025-01-14',12000,15100)
            self.assertIn('Исходный отчёт изменился',page(args,root).decode())
