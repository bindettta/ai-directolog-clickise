from unittest import TestCase
from datetime import date,timedelta
from tempfile import TemporaryDirectory
from contextlib import ExitStack
from pathlib import Path
import advice_followup as f
import owner_client,owner_center,memory_advice

class Journal(TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(TemporaryDirectory()))
        self.db,*_=owner_client.connect(self.enterContext(ExitStack()),self.root)
        self.day=date(2027,1,1)
        owner_client.create(self.db,dict(name='Demo',login='example',campaign='123',goal='goal'))
        with self.db:
            f.remember(self.db,1,'demo','<script>',self.day)
    def act(self,action,n=0,cid=1,**kw):
        f.update(self.db,cid,dict(action=action,rec='1',**kw),self.day+timedelta(days=n))
    def due(self,n):
        return owner_center.page(self.root,self.day+timedelta(days=n),digest=True)[2]
    def test_journey(self):
        self.act('approve_rec',note='CTR объявлений')
        self.assertFalse(self.due(20))
        self.act('start_rec',2,started='2027-01-03')
        self.assertFalse(self.due(5))
        self.assertIn('3 дн.',str(self.due(6)))
        self.assertNotIn('<script>',f.panel(self.db,1,self.day))
        for day in (3,7,14):
            data=dict(day=day,verdict='no',note='private')
            with self.assertRaises(ValueError):
                self.act('check_rec',day+2,**data)
            self.act('check_rec',day+3,**data)
            with self.assertRaises(ValueError):
                self.act('check_rec',day+3,**data)
        self.assertFalse(self.due(20))
        info=str(memory_advice.evidence(self.db,1))
        self.assertIn('не подтвердилась',info)
        self.assertNotIn('private',info)
        self.assertFalse(memory_advice.evidence(self.db,2))
    def test_scope(self):
        with self.assertRaises(ValueError):
            self.act('approve_rec',cid=2,note='x')
        with self.assertRaises(ValueError):
            self.act('start_rec',started=str(self.day))
        self.assertNotIn('script',f.panel(self.db,2,self.day))
