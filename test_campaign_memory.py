from unittest import TestCase
from contextlib import ExitStack
from tempfile import TemporaryDirectory
from pathlib import Path
from datetime import date
import campaign_memory as m
import owner_client as c


class Memory(TestCase):
    def setUp(self):
        root=Path(self.enterContext(TemporaryDirectory()))
        self.db,self.w,self.t=c.connect(self.enterContext(ExitStack()),root)
        self.today=date(2026,1,16)
        self.client=('Demo · one','one','1','Снизить CPL')
        for login in ('one','two'):
            c.create(self.db,dict(name='Demo',login=login,campaign='1',goal='Снизить CPL'))

    def test_isolation(self):
        for cid in (1,2):
            m.update(self.db,cid,dict(action='capture',body='Снизить CPL '+str(cid)))
        with self.assertRaises(ValueError):
            m.update(self.db,2,dict(action='archive',item=1,outcome='bad'))
        m.update(self.db,1,dict(action='archive',item=1,outcome='secret <tag>'))
        share=dict(action='share',item=1,tip='0')
        with self.assertRaises(ValueError):
            m.update(self.db,1,share)
        m.update(self.db,1,dict(share,verified='yes'))
        html=m.panel(self.db,'2',self.today)
        self.assertIn(m.TIPS['cost'][0],html)
        self.assertNotIn('secret',html)
        self.assertNotIn('Снизить CPL 1',html)
        m.update(self.db,1,dict(action='unshare',item=1))
        self.assertNotIn('Проверенные подсказки',m.panel(self.db,2,self.today))
        m.update(self.db,1,dict(action='restore',item=1))
        html=m.panel(self.db,1,self.today)
        self.assertIn('Проекты · 1',html)
        self.assertIn('secret &lt;tag&gt;',html)

    def test_sync(self):
        c.save(self.w,self.t,self.client,dict(action='week',monday='2026-01-05'),self.today)
        for _ in range(2):
            m.sync(self.db,self.w,self.t,'1',self.client,self.today)
        html=m.panel(self.db,1,self.today)
        self.assertIn('Входящие · 5',html)
        self.assertIn('Проекты · 1',html)
        self.assertNotIn('Задача на',m.panel(self.db,2,self.today))
        m.update(self.db,1,dict(action='move',item=1,topic='ads',section='area',due='2026-01-10'))
        self.assertIn('просрочено',m.panel(self.db,1,self.today))

    def test_classify(self):
        for text,kind in [('Каждый день сверять CRM','area'),('Шаблон объявлений','resource'),('Новая идея','inbox'),('Запустить тест','project')]:
            self.assertEqual(m.classify(text)[1],kind)

    def test_related(self):
        for body in ('Снизить стоимость заявки','Снизить стоимость заявки в поиске'):
            m.update(self.db,1,dict(action='capture',body=body))
        m.update(self.db,1,dict(action='archive',item=1,outcome='Сверили расходы'))
        self.assertIn('Похожие завершённые',m.panel(self.db,1,self.today))
        self.assertNotIn('Сверили расходы',m.panel(self.db,2,self.today))

    def test_limit_language(self):
        for i,verdict in enumerate(['CPL в пределах лимита.', 'Превышен лимит расходов.','Предварительно.'],1):
            import json
            p=dict(project=self.client[0],campaign='1',start='2026-01-01',change='Проверить бюджет '+str(i))
            self.t.execute('INSERT INTO plans VALUES(?,?)',(i,json.dumps(p)))
            self.t.execute('INSERT INTO observations(plan,body,verdict) VALUES(?,?,?)',(i,json.dumps(dict(end='2026-01-02',lesson='test')),verdict))
        m.sync(self.db,self.w,self.t,1,self.client,self.today)
        self.assertEqual(self.db.execute("SELECT section FROM memory WHERE origin LIKE 'check:%' ORDER BY origin").fetchall(),[('resource',),('inbox',),('inbox',)])
