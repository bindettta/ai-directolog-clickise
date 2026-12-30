from contextlib import ExitStack
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch,Mock
from datetime import date
import owner_client as c
import owner_center
import jury


class Workflow(TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(Path,'home',return_value=self.root))
        self.clients,self.weeks,self.tests=c.connect(self.enterContext(ExitStack()),self.root)
        self.today=date(2026,1,20)
        self.client=('Demo · one','one','123','goal')
        self.other=('Demo · two','two','123','goal')
        self.info=dict(name='Demo',login='one',campaign='123',goal='goal')
        self.testdata=dict(action='test',change='test',reason='private',undo='privateundo',start='2026-01-01',days='7',lag='2',ceiling='100',budget='900',cost='500',leads='5')

    def record(self,client,**d):
        c.save(self.weeks,self.tests,client,d,self.today)

    def test_journey(self):
        self.assertEqual(c.create(self.clients,self.info),c.create(self.clients,self.info))
        self.assertEqual(c.create(self.clients,self.info|dict(login='two')),2)
        self.record(self.client,action='week',monday='2026-01-05')
        self.record(self.client,action='task',week='1',task='1',state='Готово',result='ok')
        self.record(self.client,**self.testdata)
        self.record(self.client,action='result',id='1',end='2026-01-07',cost='800',leads='4',lesson='internal')
        page=c.card(self.weeks,self.tests,self.client,self.today)
        self.assertIn('готово 1 из 5',page)
        report=page.split('<textarea rows=8>')[1].split('</textarea>')[0]
        self.assertIn('200.00',report)
        for word in ('internal','private','one'):
            self.assertNotIn(word,report)
        self.assertIn('/owner/client?id=1',owner_center.page(self.root,self.today).decode())

    def test_scope(self):
        self.record(self.client,**self.testdata)
        self.record(self.client,action='week',monday='2026-01-05')
        with self.assertRaises(ValueError):
            self.record(self.other,action='task',week='1',task='1',state='В работе')
        with self.assertRaises(ValueError):
            self.record(self.other,action='result',id='1')
        self.assertNotIn('privateundo',c.card(self.weeks,self.tests,self.other,self.today))

    def test_login(self):
        (self.root/'.secrets').mkdir()
        (self.root/'.secrets/aidirectolog-login').write_text('two')
        with patch('owner_history.import_stats') as api,self.assertRaises(ValueError):
            self.record(self.client,**(self.testdata|dict(direct='yes',cost='')))
        api.assert_not_called()

    def test_route(self):
        for path in ['/owner/client','/owner/client?id=2']:
            h=Mock(path=path,command='GET')
            self.assertTrue(jury.JuryHandler.is_owner_page(h))
            jury.JuryHandler.owner(h)
            h.send_error.assert_called_once_with(404)
