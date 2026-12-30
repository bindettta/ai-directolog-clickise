from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from tempfile import TemporaryDirectory
import review_log as log
import market_review as m
import preflight


class Quality(TestCase):
    def test_journal(self):
        with TemporaryDirectory() as tmp, patch.object(Path,'home',return_value=Path(tmp)):
            d=dict(project='example',model='test',advice='<unsafe>',grade='Опасно',reason='risk')
            self.assertTrue(log.save(d))
            self.assertFalse(log.save(d))
            log.save(dict(d,advice='2',grade='Верно'))
            log.save(dict(d,project='other'))
            html=log.panel()
            self.assertIn('верно 1/2 (50.0%)',html)
            self.assertIn('верно 0/1',html)
            self.assertNotIn('<unsafe>',html)
            with self.assertRaises(ValueError):
                log.save(dict(d,grade=''))

    @patch('preflight.download',return_value='<h1>Окна</h1><button>Заказать</button>')
    def test_site(self,download):
        url='https://example.org/'
        rows=m.inspect(dict(url=url,ad='Окна 5000 ₽',promise='5000 ₽'))
        self.assertIn('цена',str(rows))
        self.assertIn('Вариант B',str(rows))
        self.assertIn('точного совпадения',str(rows))
        self.assertNotIn('text',preflight.inspect_site(dict(website=url),'test'))

    def test_denied(self):
        with patch('preflight.socket.gethostbyname',return_value='127.0.0.1'),patch('preflight.subprocess.run') as call:
            self.assertIn('публичный',str(m.inspect(dict(url='https://example.org/'))))
            call.assert_not_called()

    def test_control(self):
        rows=m.local(dict(metrics='1000 100 2000 4\n1000 50 1500 5\n1000 100 200 0'))
        self.assertIn('-40.0%',str(rows))
        self.assertIn('невозможно',str(rows))
