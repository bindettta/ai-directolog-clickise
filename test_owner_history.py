from datetime import date
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch
from urllib.parse import urlencode
import owner_history as h
import jury


class History(TestCase):
    def setUp(self):
        self.p = dict(project='<test>',campaign='123',change='test',reason='reason',undo='restore',
                      start='2025-01-01',days='7',lag='2',ceiling='200',budget='900',cost='500',leads='5')
        self.r = dict(end='2025-01-07',cost='600',leads='3',lesson='<done>')
        self.today = date(2025,1,10)

    def test_limit(self):
        self.assertIn('+100.0%',h.assess(self.p,self.r,self.today))
        self.assertIn('CPL вырос',h.assess(self.p,self.r,self.today))
        self.assertIn('откат',h.assess(self.p,dict(self.r,leads='0'),self.today))

    def test_wait(self):
        self.assertIn('Предварительно',h.assess(self.p,self.r,date(2025,1,9)))
        self.assertIn('Превышен',h.assess(self.p,dict(self.r,cost='901'),date(2025,1,9)))
        with self.assertRaises(ValueError):
            h.assess(self.p,dict(self.r,end='2025-01-08'),self.today)

    def test_storage(self):
        def request(data=None):
            raw = urlencode(data or {}).encode()
            handler = Mock(command='POST' if data else 'GET',headers={'Content-Length':len(raw)},rfile=BytesIO(raw))
            h.handle(handler)
            if data:
                handler.send_response.assert_called_once_with(303)
            else:
                return handler.reply.call_args.args[0].decode()
        with TemporaryDirectory() as folder, patch.object(Path,'home',return_value=Path(folder)):
            for _ in range(2):
                request(self.p)
                request(dict(self.r,id='1',cost='901'))
            page = request()
            self.assertEqual(page.count('Превышен'),1)
            self.assertEqual(page.count('&lt;test&gt;'),1)
            self.assertIn('вручную — restore',page)
            self.assertNotIn('<done>',page)

    def test_owner_only(self):
        handler = Mock(path='/owner/history')
        self.assertTrue(jury.JuryHandler.is_owner_page(handler))
        handler.valid_origin.return_value = True
        with TemporaryDirectory() as folder, patch.object(Path,'home',return_value=Path(folder)):
            key = Path(folder)/'.secrets/aidirectolog-owner'
            key.parent.mkdir()
            key.write_text('a'*32)
            key.chmod(0o600)
            handler.headers = {}
            jury.JuryHandler.owner(handler)
            handler.send_response.assert_called_once_with(401)

    @patch('performance.campaign_stats')
    def test_import_and_memory(self, stats):
        import sqlite3
        from decimal import Decimal
        from contextlib import closing
        import owner_dashboard
        stats.return_value = {123:(500,35,Decimal('700'))}
        with TemporaryDirectory() as folder, patch.object(Path,'home',return_value=Path(folder)):
            secrets = Path(folder)/'.secrets'
            secrets.mkdir()
            (secrets/'aidirectolog-login').write_text('one')
            (secrets/'yandex-direct-token').write_text('dummy')
            h.handle(Mock(command='GET'))
            with closing(sqlite3.connect(Path(folder)/'.local/share/aidirectolog/history.sqlite3')) as db, db:
                h.save(db,dict(self.p,direct='yes',cost=''),self.today)
                self.assertEqual(stats.call_args.args[1:3],('2024-12-25','2024-12-31'))
                (secrets/'aidirectolog-login').write_text('two')
                with self.assertRaises(h.ReportUnavailable):
                    h.save(db,dict(self.r,id='1',direct='yes',cost=''),self.today)
                stats.assert_called_once()
                (secrets/'aidirectolog-login').write_text('one')
                h.save(db,dict(self.r,id='1',direct='yes',cost=''),self.today)
                self.assertEqual(stats.call_args.args[1:3],('2025-01-01','2025-01-07'))
                self.assertIn('показы 500',h.page(db).decode())
            self.assertEqual(h.signals('two'),{})
            self.assertIn('отката',h.signals('one')[123])
            with patch('owner_dashboard.secret',return_value='configured'), patch('audit_model.complete',return_value='ok') as model:
                owner_dashboard.render('one','dummy',[],7,True)
                payload = str(model.call_args.args[1])
                self.assertIn('отката',payload)
                for text in ('<done>', '123', 'restore', 'dummy', 'one', '<test>'):
                    self.assertNotIn(text,payload)

    @patch('performance.campaign_stats')
    def test_no_invented_cost(self, stats):
        with TemporaryDirectory() as folder, patch.object(Path,'home',return_value=Path(folder)):
            secrets = Path(folder)/'.secrets'
            secrets.mkdir()
            (secrets/'aidirectolog-login').write_text('one')
            (secrets/'yandex-direct-token').write_text('dummy')
            for stats.return_value in (None, {}):
                with self.assertRaises(h.ReportUnavailable):
                    h.save(Mock(),dict(self.p,direct='yes',cost=''),self.today)
            with self.assertRaises(ValueError):
                h.save(Mock(),dict(self.p,direct='yes'),self.today)
