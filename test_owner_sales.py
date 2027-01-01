from unittest import TestCase
from pathlib import Path
from tempfile import TemporaryDirectory
from owner_sales import EXAMPLE,analyse,page,save

class Sales(TestCase):
    def setUp(self):
        d=TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root=Path(d.name)
        self.f=dict({k:str(v) for k,v in EXAMPLE.items()},project='P',campaign='A',start='2025-01-01',end='2025-01-31')

    def test_demo(self):
        self.assertIn('6000 ₽',page({'action':'demo'},self.root).decode())
        self.assertFalse(list(self.root.iterdir()))

    def test_funnel(self):
        for v in [dict(quality=36),dict(paid=21),dict(refund=20000),dict(leads=-1)]:
            with self.assertRaises(ValueError):
                analyse(dict(EXAMPLE,**v),True)
        self.assertIn('предварительный',' '.join(analyse(EXAMPLE,True)[1]))

    def test_versions(self):
        save(self.root,self.f)
        changed=dict(self.f,refund='2000')
        with self.assertRaises(ValueError):
            save(self.root,changed)
        save(self.root,dict(changed,revise='yes'))
        self.assertEqual(save(self.root,dict(self.f,campaign='B'))[2],{'A':(5000,False),'B':(6000,False)})
        self.assertEqual(len(save(self.root,dict(self.f,project='Other'))[2]),1)

    def test_open_old(self):
        save(self.root,self.f)
        save(self.root,dict(self.f,revise='yes',refund='2000'))
        self.assertIn('6000 ₽',page({'open':'1'},self.root).decode())
        self.assertIn('5000 ₽',page({'open':'2'},self.root).decode())
        self.assertNotIn('№3',page({},self.root).decode())
