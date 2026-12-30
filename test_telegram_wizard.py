from unittest import TestCase
from unittest.mock import patch, Mock
from pathlib import Path
from tempfile import TemporaryDirectory
import telegram_wizard as w
import daily_monitor as m
import jury
import insights


class Pair(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home=Path(tmp.name)
        self.enterContext(patch.object(Path,'home',return_value=home))
        self.db=w.database()
        self.addCleanup(self.db.close)
        self.assertIn('Нет подготовленных',w.page(self.db).decode())
        folder=home/'.secrets'
        folder.mkdir()
        self.path=folder/'report-bot-client'
        self.path.write_text('123:secret')
        self.path.chmod(0o600)
        self.api=self.enterContext(patch('telegram_wizard.api'))
        self.api.side_effect=[dict(is_bot=True,id=123,username='sample_bot'),dict(url='')]
        self.do('start',week='yes')
        self.api.side_effect=None
        self.nonce=self.row()['nonce']

    def row(self):
        return self.db.execute('SELECT * FROM pairing').fetchone()

    def do(self,action,**kw):
        with self.db:
            w.step(self.db,'client',action,dict(nonce=getattr(self,'nonce',''),**kw))

    def find(self):
        self.api.return_value=[dict(message=dict(chat=dict(id=-10,type='group',title='<test>'),text='/start@sample_bot '+self.nonce))]
        self.do('find')
        self.assertIn('&lt;test&gt;',w.page(self.db).decode())

    @patch('daily_monitor.telegram')
    def test_pair(self,send):
        self.find()
        self.do('test')
        with self.assertRaises(w.Notice):
            self.do('test')
        send.assert_called_once()
        with self.assertRaises(w.Notice):
            self.do('confirm',pin='bad')
        with self.assertRaises(ValueError):
            w.destination('client')
        pin=self.row()['pin']
        self.assertNotIn(pin,w.page(self.db).decode())
        self.do('confirm',pin=pin)
        self.assertEqual(w.destination('client'),('123:secret','-10','week'))
        with patch.dict('os.environ',REPORT_LOGIN='client',REPORT_WIZARD='yes'):
            self.assertEqual(m.scheduled(m.datetime(2024,1,1)),['week'])
        self.do('reset')
        with self.assertRaises(ValueError):
            w.destination('client')

    @patch('daily_monitor.telegram',side_effect=TimeoutError)
    def test_timeout(self,send):
        self.find()
        with self.assertRaises(TimeoutError):
            self.do('test')
        self.assertEqual(self.row()['phase'],'uncertain')
        with self.assertRaises(w.Notice):
            self.do('test')
        send.assert_called_once()

    def test_owner(self):
        self.assertTrue(jury.JuryHandler.is_owner_page(Mock(path='/owner/telegram')))
        self.assertNotIn(b'/owner/telegram',insights.page())
        self.assertIn(b'/owner/telegram',insights.page(True))
        self.assertNotIn(b'123:secret',w.page(self.db))

    def test_stale(self):
        self.db.execute('UPDATE pairing SET expires=0')
        self.db.commit()
        with self.assertRaises(w.Notice):
            self.do('find')

    def test_private(self):
        self.api.return_value=[dict(message=dict(chat=dict(id=10,type='private'),text='/start '+self.nonce))]
        self.do('find')
        self.assertEqual(self.row()['chat'],'10')

    def test_delivery_scope(self):
        path = Path.home()/'.local/share/aidirectolog/deliveries.sqlite3'
        with w.closing(w.sqlite3.connect(path)) as db, db:
            db.execute('CREATE TABLE deliveries(login,day,chat,status)')
            db.executemany('INSERT INTO deliveries VALUES(?,?,?,?)',[
                ('client','week:2026-12-27','10','sent 12'),
                ('client','2026-12-29','10','uncertain'),
                ('other','2026-12-25','10','sent 13'),
                ('client','2026-12-24','20','sent 14')])
        html = w.deliveries('client','10')
        self.assertIn('Telegram принял',html)
        self.assertIn('Сверьте переписку',html)
        self.assertNotIn('2026-12-25',html)
        self.assertNotIn('2026-12-24',html)
